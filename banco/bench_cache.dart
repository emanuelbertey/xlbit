/// A/B lectura: cache_size / mmap_size / temp_store sobre tabla
/// de 50000 eventos, misma corrida. Uso: dart run banco/bench_cache.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/filtro.dart';
import 'package:sqlite3/sqlite3.dart';

import 'bench_sql.dart' show eventoSintetico, hexDe, medirMs;

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_cache');
  final ruta = '${dir.path}/real.db';
  final almacen = AlmacenSqlite.abrir(ruta);
  for (var i = 0; i < 50000; i++) {
    almacen.guardar(eventoSintetico(i));
  }
  almacen.cerrar();

  void medir(String nombre, List<String> pragmas) {
    final db = sqlite3.open(ruta);
    for (final p in pragmas) {
      db.execute(p);
    }
    final msAutor = medirMs(() {
      db.select('SELECT * FROM events WHERE pubkey = ? '
          'ORDER BY created_at DESC, id ASC LIMIT 100', [hexDe('autor-3')]);
    }, 100);
    final msOrden = medirMs(() {
      db.select('SELECT * FROM events WHERE kind = 1 '
          'ORDER BY content LIMIT 100');
    }, 20);
    print('${nombre.padRight(28)} autor ${msAutor.toStringAsFixed(3)} ms/op'
        '  orden-content ${msOrden.toStringAsFixed(3)} ms/op');
    db.close();
  }

  medir('defecto', []);
  medir('cache -64000', ['PRAGMA cache_size=-64000']);
  medir('mmap 256MiB', ['PRAGMA mmap_size=268435456']);
  medir('temp MEMORY', ['PRAGMA temp_store=MEMORY']);
  medir('cache+mmap+temp', [
    'PRAGMA cache_size=-64000',
    'PRAGMA mmap_size=268435456',
    'PRAGMA temp_store=MEMORY',
  ]);
  // Camino real completo con los pragmas ya aplicados.
  final a2 = AlmacenSqlite.abrir(ruta);
  final ms = medirMs(() {
    a2.consultar([
      Filtro({
        'authors': [hexDe('autor-3')],
        'limit': 100
      })
    ]);
  }, 100);
  print('consultar authors limit100 (real) ${ms.toStringAsFixed(3)} ms/op');
  a2.cerrar();
  await dir.delete(recursive: true);
}
