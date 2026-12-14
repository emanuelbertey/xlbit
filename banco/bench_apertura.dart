/// Costo de reabrir una base ya migrada (`AlmacenSqlite.abrir`):
/// las migraciones de esquema corren en cada arranque, así que
/// ninguna debería escanear la tabla `events` entera si la base
/// ya está al día — el arranque de un relay con historia no
/// puede crecer linealmente con la cantidad de eventos.
/// Siembra 100.000 kind 1 (inserción cruda en una transacción,
/// con los triggers FTS vivos) y mide la mediana de reabrir.
/// Al final comprueba que una fila vieja con tag `expiration`
/// y la columna en NULL (base anterior a la columna, marcada
/// con `user_version` viejo) igual se backfillea y se purga.
/// Uso: dart run banco/bench_apertura.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:sqlite3/sqlite3.dart';

import 'bench_sql.dart' show hexDe;

const _n = 100000;

void main() {
  final dir = Directory.current.createTempSync('.bench_apertura_');
  final ruta = '${dir.path}/relay.db';
  try {
    // Crear el esquema con el camino real y sembrar crudo.
    AlmacenSqlite.abrir(ruta).cerrar();
    final db = sqlite3.open(ruta);
    final insert =
        db.prepare('INSERT INTO events (id, pubkey, created_at, kind, tags, '
            'content, sig, expiration) VALUES (?, ?, ?, 1, ?, ?, ?, NULL)');
    db.execute('BEGIN');
    for (var i = 0; i < _n; i++) {
      insert.execute([
        hexDe('evento-$i'),
        hexDe('autor-${i % 1000}'),
        1700000000 + i,
        '[["t","nostr"],["p","${hexDe('p-$i')}"]]',
        'contenido de prueba número $i con algo de texto para '
            'que la fila pese parecido a una nota real',
        hexDe('sig-$i') + hexDe('sig2-$i'),
      ]);
    }
    db.execute('COMMIT');
    insert.close();
    db.close();

    final tiempos = <double>[];
    for (var r = 0; r < 7; r++) {
      final sw = Stopwatch()..start();
      final almacen = AlmacenSqlite.abrir(ruta);
      sw.stop();
      tiempos.add(sw.elapsedMicroseconds / 1000);
      almacen.cerrar();
    }
    tiempos.sort();
    print('reabrir con $_n eventos: mediana '
        '${tiempos[tiempos.length ~/ 2].toStringAsFixed(1)} ms '
        '(min ${tiempos.first.toStringAsFixed(1)}, '
        'max ${tiempos.last.toStringAsFixed(1)})');

    // Corrección: fila vieja con expiration vencida y columna
    // NULL en una base marcada como anterior a la migración:
    // al abrir tiene que backfillearse y purgarse igual.
    final vieja = sqlite3.open(ruta);
    vieja.execute(
        'INSERT INTO events (id, pubkey, created_at, kind, tags, '
        'content, sig, expiration) VALUES (?, ?, 1700000000, 1, ?, '
        "'vencido', ?, NULL)",
        [
          hexDe('vencido'),
          hexDe('autor-vencido'),
          '[["expiration","1700000100"]]',
          hexDe('sig-v') + hexDe('sig2-v'),
        ]);
    vieja.execute('PRAGMA user_version = 1');
    vieja.close();
    final almacen = AlmacenSqlite.abrir(ruta);
    final cantidad = almacen.cantidad;
    almacen.cerrar();
    print('corrección: vencido purgado al abrir=${cantidad == _n} '
        '(cantidad=$cantidad)');
  } finally {
    dir.deleteSync(recursive: true);
  }
}
