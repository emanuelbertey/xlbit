/// Perfil del NEG-OPEN (NIP-77) sobre el set máximo de 50.000
/// registros: cuánto del costo en el hilo principal es la SELECT
/// de registros, cuánto armar la sesión Negentropy (hex->bytes +
/// preparar) y cuánto el primer reconcile (huellas de cubetas).
/// El rate limit deja pasar 20 mensajes/s por conexión, así que
/// un NEG-OPEN caro repetido satura el relay entero.
///
/// Medido con este banco (misma corrida, A/B): hexABytes x50k
/// 43,7 -> 6,5 ms con tabla de nibbles y bytesAHex x50k
/// 293,8 -> 23,6 ms con char codes directos (lib/hex.dart);
/// unhex(id) en SQLite no convenía una vez abaratado el hex en
/// Dart (el blob ahorra la conversión pero la SELECT sale más
/// cara que el string + tabla).
/// Uso: dart run banco/bench_neg_open.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/filtro.dart';
import 'package:relay_nostr/hex.dart';
import 'package:relay_nostr/negentropy.dart';

import 'bench_sql.dart' show hexDe, medirMs;

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_neg_open');
  final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');
  final db = almacen.db;
  db.execute('BEGIN');
  final stmt = db.prepare('INSERT INTO events VALUES (?,?,?,?,?,?,?,NULL)');
  for (var i = 0; i < 50000; i++) {
    stmt.execute([
      hexDe('id-$i'),
      'a' * 64,
      1700000000 + i,
      1,
      '[]',
      'x',
      'b' * 128,
    ]);
  }
  stmt.close();
  db.execute('COMMIT');

  final filtro = Filtro({
    'kinds': [1]
  });
  List<(int, String)> registros() => almacen.registros(filtro, limite: 50001);
  final regs = registros();
  print('registros: ${regs.length}');

  // Calentar JIT antes de medir.
  for (var i = 0; i < 3; i++) {
    Negentropy([for (final (ts, id) in regs) RegistroNegentropy.hex(ts, id)])
        .reconcile(Negentropy([]).initiate());
  }

  final msSql = medirMs(registros, 30);
  print('registros SQL:     ${msSql.toStringAsFixed(2)} ms');

  final msHex = medirMs(() {
    for (final (_, id) in regs) {
      hexABytes(id);
    }
  }, 30);
  print('hexABytes x50k:    ${msHex.toStringAsFixed(2)} ms');

  final msSesion = medirMs(() {
    Negentropy([for (final (ts, id) in regs) RegistroNegentropy.hex(ts, id)]);
  }, 30);
  print('armar sesión:      ${msSesion.toStringAsFixed(2)} ms');

  final neg =
      Negentropy([for (final (ts, id) in regs) RegistroNegentropy.hex(ts, id)]);
  final inicial = Negentropy([]).initiate();
  final msReconcile = medirMs(() {
    neg.reiniciar();
    neg.reconcile(inicial);
  }, 30);
  print('reconcile inicial: ${msReconcile.toStringAsFixed(2)} ms');
  print('NEG-OPEN total aprox: '
      '${(msSql + msSesion + msReconcile).toStringAsFixed(2)} ms');

  // bytesAHex x50k: un NEG-MSG IdList sobre el rango entero
  // arma el set hex de todos los ids propios (x2 con el contains).
  final idsBytes = [for (final (_, id) in regs) hexABytes(id)];
  final msBytesAHex = medirMs(() {
    for (final id in idsBytes) {
      bytesAHex(id);
    }
  }, 30);
  print('bytesAHex x50k:    ${msBytesAHex.toStringAsFixed(2)} ms');

  await dir.delete(recursive: true);
}
