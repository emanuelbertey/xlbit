/// A/B: `guardar` abre/cierra la transacción con `_db.execute`
/// (re-parsea el SQL en cada evento) e indexa tags con un INSERT
/// multi-fila armado y parseado por evento. ¿Cuánto cuesta eso
/// contra statements preparados una vez (BEGIN/COMMIT y el INSERT
/// de tags cacheado por cantidad de tags útiles)?
/// Uso: dart run banco/bench_transaccion.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';

import 'bench_sql.dart' show hexDe, medirMs;

Evento evento(int i) => Evento(
      id: hexDe('tx-evento-$i'),
      pubkey: hexDe('tx-autor-${i % 100}'),
      createdAt: 1700000000 + i,
      kind: 1,
      tags: const [
        ['t', 'nostr'],
        ['p', 'abc'],
      ],
      content: 'contenido de prueba $i',
      sig: hexDe('tx-sig-$i') + hexDe('tx-sig2-$i'),
    );

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_tx');
  final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');
  for (var i = 0; i < 20000; i++) {
    almacen.guardar(evento(i));
  }

  // Referencia: guardar nuevo completo (transacción + insert +
  // tags + FTS), rondas alternadas con el A/B crudo de abajo.
  var siguiente = 100000;
  for (var ronda = 0; ronda < 3; ronda++) {
    final ms = medirMs(() => almacen.guardar(evento(siguiente++)), 3000);
    print('guardar nuevo ronda $ronda: ${(ms * 1000).toStringAsFixed(1)} µs');
  }

  // A/B crudo sobre la misma base: BEGIN IMMEDIATE + COMMIT
  // vacíos, execute (parsea) contra preparados.
  final db = almacen.db;
  final begin = db.prepare('BEGIN IMMEDIATE', persistent: true);
  final commit = db.prepare('COMMIT', persistent: true);
  double us(void Function() f, int n) => medirMs(f, n) * 1000;
  for (var ronda = 0; ronda < 3; ronda++) {
    final a = us(() {
      db.execute('BEGIN IMMEDIATE');
      db.execute('COMMIT');
    }, 20000);
    final b = us(() {
      begin.execute();
      commit.execute();
    }, 20000);
    print('BEGIN+COMMIT vacíos ronda $ronda: execute '
        '${a.toStringAsFixed(1)} µs, preparado ${b.toStringAsFixed(1)} µs');
  }

  // INSERT de tags (2 útiles, el caso típico): execute multi-fila
  // armado por evento contra preparado cacheado por cantidad.
  // Ids únicos por iteración para no chocar con la PK.
  var k = 0;
  final tagsPrep = db.prepare(
      'INSERT OR IGNORE INTO event_tags (event_id, name, value) VALUES '
      '(?, ?, ?), (?, ?, ?)',
      persistent: true);
  for (var ronda = 0; ronda < 3; ronda++) {
    final a = us(() {
      final id = 'tx-tags-${k++}';
      db.execute('BEGIN IMMEDIATE');
      db.execute(
          'INSERT OR IGNORE INTO event_tags (event_id, name, value) VALUES '
          '(?, ?, ?), (?, ?, ?)',
          [id, 't', 'nostr', id, 'p', 'abc']);
      db.execute('COMMIT');
    }, 3000);
    final b = us(() {
      final id = 'tx-tags-${k++}';
      begin.execute();
      tagsPrep.execute([id, 't', 'nostr', id, 'p', 'abc']);
      commit.execute();
    }, 3000);
    print('tx+tags(2) ronda $ronda: execute ${a.toStringAsFixed(1)} µs, '
        'preparado ${b.toStringAsFixed(1)} µs');
  }
  begin.close();
  commit.close();
  tagsPrep.close();
  almacen.cerrar();
  await dir.delete(recursive: true);
}
