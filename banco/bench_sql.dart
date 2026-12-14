/// Línea base SQLite sola, sin relay ni red ni firma: para restarla
/// de los tests del relay completo y saber qué lag es de SQL.
///
/// Mide el camino real (AlmacenSqlite.guardar/consultar) a tamaños
/// crecientes y variantes crudas: WAL, sin índices, transacción,
/// memoria. Eventos sintéticos sin firmar (guardar no valida).
///
/// Uso: dart run banco/bench_sql.dart
library;

import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';
import 'package:sqlite3/sqlite3.dart';

String hexDe(String semilla) =>
    sha256.convert(utf8.encode(semilla)).toString();

Evento eventoSintetico(int i) => Evento(
      id: hexDe('evento-$i'),
      pubkey: hexDe('autor-${i % 100}'),
      createdAt: 1700000000 + i,
      kind: [1, 1, 1, 7, 6][i % 5],
      tags: [
        ['t', 'banco'],
        ['t', 'tema${i % 20}'],
      ],
      content: 'contenido sintético número $i ' * 4,
      sig: hexDe('sig-$i') + hexDe('sig2-$i'),
    );

double medirMs(void Function() fn, int repeticiones) {
  final sw = Stopwatch()..start();
  for (var i = 0; i < repeticiones; i++) {
    fn();
  }
  sw.stop();
  return sw.elapsedMicroseconds / 1000 / repeticiones;
}

void linea(String que, int ops, double msTotal) {
  final porOp = msTotal / ops;
  print('${que.padRight(52)} ${(1000 / porOp).toStringAsFixed(0).padLeft(8)} ops/s'
      '  ${porOp.toStringAsFixed(3)} ms/op');
}

void caminoReal(Directory dir) {
  print('== Camino real: AlmacenSqlite (índices, journal por defecto) ==');
  final almacen = AlmacenSqlite.abrir('${dir.path}/real.db');
  var desde = 0;
  for (final tamano in [1000, 10000, 50000]) {
    final lote = [for (var i = desde; i < tamano; i++) eventoSintetico(i)];
    final ms = medirMs(() {
      for (final e in lote) {
        almacen.guardar(e);
      }
    }, 1);
    linea('guardar hasta $tamano filas (lote ${lote.length})', lote.length, ms);
    desde = tamano;
    final consultas = <String, Map<String, dynamic>>{
      'consultar kinds[1] limit100': {'kinds': [1], 'limit': 100},
      'consultar authors[1]': {'authors': [hexDe('autor-3')]},
      'consultar ids[1]': {'ids': [hexDe('evento-42')]},
      'consultar #t=tema7': {'#t': ['tema7']},
      'consultar kinds[1] sin limit': {'kinds': [1]},
    };
    consultas.forEach((nombre, filtro) {
      var filas = 0;
      final rep = tamano >= 50000 ? 5 : 20;
      final msOp = medirMs(() {
        filas = almacen.consultar([Filtro(filtro)]).length;
      }, rep);
      print('  ${'$nombre -> $filas filas'.padRight(50)}'
          ' ${(1000 / msOp).toStringAsFixed(1).padLeft(8)} ops/s'
          '  ${msOp.toStringAsFixed(3)} ms/op  (tabla $tamano)');
    });
  }
  almacen.cerrar();
}

void variante(Directory dir, String nombre, List<String> pragmas,
    {bool indices = true, bool transaccion = false, bool memoria = false}) {
  final db = memoria
      ? sqlite3.openInMemory()
      : sqlite3.open('${dir.path}/$nombre.db');
  for (final p in pragmas) {
    db.execute(p);
  }
  db.execute('''CREATE TABLE events (id TEXT PRIMARY KEY, pubkey TEXT NOT NULL,
    created_at INTEGER NOT NULL, kind INTEGER NOT NULL, tags TEXT NOT NULL,
    content TEXT NOT NULL, sig TEXT NOT NULL)''');
  if (indices) {
    db.execute('CREATE INDEX i1 ON events(pubkey)');
    db.execute('CREATE INDEX i2 ON events(kind)');
    db.execute('CREATE INDEX i3 ON events(created_at)');
  }
  final eventos = [for (var i = 0; i < 10000; i++) eventoSintetico(i)];
  final stmt = db.prepare('INSERT INTO events VALUES (?,?,?,?,?,?,?)');
  final ms = medirMs(() {
    if (transaccion) db.execute('BEGIN');
    for (final e in eventos) {
      stmt.execute(
          [e.id, e.pubkey, e.createdAt, e.kind, jsonEncode(e.tags), e.content, e.sig]);
    }
    if (transaccion) db.execute('COMMIT');
  }, 1);
  linea('insert crudo 10000: $nombre', 10000, ms);
  // Consulta indexada cruda de referencia a 10000 filas.
  final msAutor = medirMs(() {
    db.select('SELECT * FROM events WHERE pubkey = ?', [hexDe('autor-3')]);
  }, 50);
  print('  ${'SELECT pubkey=? (100 filas)'.padRight(50)}'
      ' ${(1000 / msAutor).toStringAsFixed(0).padLeft(8)} ops/s'
      '  ${msAutor.toStringAsFixed(3)} ms/op');
  stmt.close();
  db.close();
}

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_sql');
  caminoReal(dir);
  print('== Variantes insert crudo (10000 eventos) ==');
  variante(dir, 'defecto', []);
  variante(dir, 'wal_normal',
      ['PRAGMA journal_mode=WAL', 'PRAGMA synchronous=NORMAL']);
  variante(dir, 'wal_full',
      ['PRAGMA journal_mode=WAL', 'PRAGMA synchronous=FULL']);
  variante(dir, 'sin_indices', [], indices: false);
  variante(dir, 'transaccion', [], transaccion: true);
  variante(dir, 'wal_normal_transaccion',
      ['PRAGMA journal_mode=WAL', 'PRAGMA synchronous=NORMAL'],
      transaccion: true);
  variante(dir, 'memoria', [], memoria: true);
  variante(dir, 'wal_normal_cache_mmap_temp', [
    'PRAGMA journal_mode=WAL',
    'PRAGMA synchronous=NORMAL',
    'PRAGMA cache_size=-64000',
    'PRAGMA mmap_size=268435456',
    'PRAGMA temp_store=MEMORY',
  ]);
  await dir.delete(recursive: true);
}
