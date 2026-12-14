/// Costo en el hilo principal de `guardar` para el caso común
/// entre relays: re-publicar un evento ya guardado (duplicado).
/// Ese camino no escribe nada, así que no debería pagar
/// transacción de escritura ni selects sin preparar; también
/// mide `estaBorrado` (lo paga cada EVENT en el handler) y
/// guardar uno nuevo kind 1 como referencia.
/// Uso: dart run banco/bench_guardar.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';

import 'bench_sql.dart' show hexDe, medirMs;

Evento evento(int i, {int kind = 1}) => Evento(
      id: hexDe('evento-$i'),
      pubkey: hexDe('autor-${i % 100}'),
      createdAt: 1700000000 + i,
      kind: kind,
      tags: const [
        ['t', 'nostr'],
        ['p', 'abc'],
      ],
      content: 'contenido de prueba $i',
      sig: hexDe('sig-$i') + hexDe('sig2-$i'),
    );

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_guardar');
  final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');
  for (var i = 0; i < 20000; i++) {
    almacen.guardar(evento(i));
  }
  final duplicado = evento(42);

  for (var i = 0; i < 3000; i++) {
    almacen.guardar(duplicado);
    almacen.estaBorrado(duplicado);
  }
  final msDup = medirMs(() => almacen.guardar(duplicado), 20000);
  print('guardar duplicado: ${msDup.toStringAsFixed(4)} ms '
      '(${(msDup * 1000).toStringAsFixed(1)} µs)');
  final msBorrado = medirMs(() => almacen.estaBorrado(duplicado), 20000);
  print('estaBorrado:       ${msBorrado.toStringAsFixed(4)} ms '
      '(${(msBorrado * 1000).toStringAsFixed(1)} µs)');

  var siguiente = 100000;
  final msNuevo = medirMs(() => almacen.guardar(evento(siguiente++)), 3000);
  print('guardar nuevo:     ${msNuevo.toStringAsFixed(4)} ms '
      '(${(msNuevo * 1000).toStringAsFixed(1)} µs)');

  // Corrección: el duplicado sigue sin guardarse y uno borrado
  // por su autor tampoco entra.
  final okDup = !almacen.guardar(duplicado);
  almacen.aplicarBorrado(Evento(
    id: hexDe('borrado-1'),
    pubkey: duplicado.pubkey,
    createdAt: 1700001000,
    kind: 5,
    tags: [
      ['e', duplicado.id],
    ],
    content: '',
    sig: hexDe('sig-b') + hexDe('sig2-b'),
  ));
  final okBorrado = almacen.estaBorrado(duplicado) &&
      !almacen.guardar(duplicado);
  print('corrección: duplicado rechazado=$okDup borrado rechazado=$okBorrado');
  await dir.delete(recursive: true);
}
