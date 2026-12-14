/// A/B del camino REQ limit=1000: materializar todos los textos
/// (consultarTextosConMas) vs ids y textos por
/// tandas (consultarIdsConMas + textosPorIds, lo que hace el handler
/// para no retener todo el resultado con un cliente que no lee,
/// banco/bench_req_memoria.py). Mismo resultado, rondas alternadas.
import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/filtro.dart';

void main() {
  final tmp = Directory.systemTemp.createTempSync('bench_req_tandas_');
  final almacen = AlmacenSqlite.abrir('${tmp.path}/relay.db');
  final pubkey = 'ab' * 32;
  // Siembra directa sin triggers FTS: guardar() 60.000 veces
  // indexa trigramas y deja ~139 MB en /tmp; acá no se busca.
  final db = almacen.db;
  for (final f
      in db.select("SELECT name FROM sqlite_master WHERE type = 'trigger'")) {
    db.execute('DROP TRIGGER ${f['name']}');
  }
  db.execute('BEGIN');
  final insert = db.prepare('INSERT INTO events VALUES (?,?,?,?,?,?,?,?)');
  for (var i = 0; i < 60000; i++) {
    insert.execute([
      i.toRadixString(16).padLeft(64, '0'),
      pubkey,
      1700000000 + i,
      1,
      '[["t","tema"],["p","$pubkey"]]',
      'nota sembrada $i con texto de relleno para '
          'parecerse a una nota real de un cliente nostr, '
          'con algo de largo y palabras comunes del idioma',
      'cd' * 64,
      null,
    ]);
  }
  insert.close();
  db.execute('COMMIT');
  final filtro = Filtro({
    'kinds': [1],
    'limit': 1000
  });

  int materializar() => almacen.consultarTextosConMas([filtro]).textos.length;
  int porTandas() {
    final ids = almacen.consultarIdsConMas([filtro]).ids;
    var n = 0;
    for (var desde = 0; desde < ids.length; desde += 500) {
      final hasta = desde + 500 > ids.length ? ids.length : desde + 500;
      n += almacen
          .textosPorIds([for (var i = desde; i < hasta; i++) ids[i]]).length;
    }
    return n;
  }

  for (final (nombre, f) in [
    ('materializar todo', materializar),
    ('ids + tandas adaptativas', porTandas),
  ]) {
    final tiempos = <double>[];
    for (var ronda = 0; ronda < 5; ronda++) {
      f(); // calentar
      final sw = Stopwatch()..start();
      var n = 0;
      for (var i = 0; i < 20; i++) {
        n = f();
      }
      sw.stop();
      tiempos.add(sw.elapsedMicroseconds / 20 / 1000);
      if (n < 1000) throw StateError('$nombre devolvió $n');
    }
    tiempos.sort();
    print('$nombre: mediana ${tiempos[2].toStringAsFixed(2)} ms/op '
        '(rondas ${tiempos.map((t) => t.toStringAsFixed(2)).join('/')})');
  }
  almacen.cerrar();
  tmp.deleteSync(recursive: true);
}
