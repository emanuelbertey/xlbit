/// Costo de purgarExpirados() en el camino de cada REQ/COUNT:
/// sin nada expirado igual corre una SELECT. Mide la purga sola
/// y consultarTextosConMas limit=1 (que la incluye) sobre una
/// tabla de 10.000 eventos sin expiración.
import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';

void main() {
  final tmp = Directory.systemTemp.createTempSync('bench_purga_');
  final almacen = AlmacenSqlite.abrir('${tmp.path}/relay.db');
  final pubkey = 'ab' * 32;
  for (var i = 0; i < 10000; i++) {
    almacen.guardar(Evento(
      id: i.toRadixString(16).padLeft(64, '0'),
      pubkey: pubkey,
      createdAt: 1700000000 + i,
      kind: 1,
      tags: const [],
      content: 'evento $i',
      sig: 'cd' * 64,
    ));
  }

  double medir(String nombre, int n, void Function() f) {
    f(); // calentar
    final sw = Stopwatch()..start();
    for (var i = 0; i < n; i++) {
      f();
    }
    sw.stop();
    final us = sw.elapsedMicroseconds / n;
    print('$nombre: ${us.toStringAsFixed(2)} µs/op (n=$n)');
    return us;
  }

  medir('purgarExpirados sin expirados', 20000, almacen.purgarExpirados);
  final filtro = Filtro({
    'kinds': [1],
    'limit': 1
  });
  medir('consultarTextosConMas limit=1', 5000,
      () => almacen.consultarTextosConMas([filtro]));
  almacen.cerrar();
  tmp.deleteSync(recursive: true);
}
