/// Costo en el hilo principal de aplicar un kind 5 (NIP-09) con
/// muchos tags `e`: un cliente puede mandar 1.000 ids en un solo
/// mensaje (bajo el tope de 128 KiB) y `aplicarBorrado` corría
/// tres sentencias sin preparar por id (SELECT del dueño, INSERT
/// de la tumba, SELECT de borrable), bloqueando difusión y REQ
/// ajenos durante todo el lote. También mide guardar un kind 1
/// con 1.500 tags `e` (indexar tags) como referencia.
/// Uso: dart run banco/bench_borrado_masivo.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';

import 'bench_sql.dart' show hexDe;

Evento evento(String semilla,
        {int kind = 1, List<List<String>> tags = const []}) =>
    Evento(
      id: hexDe(semilla),
      pubkey: hexDe('autor-borrado'),
      createdAt: 1700000000,
      kind: kind,
      tags: tags,
      content: '',
      sig: hexDe('sig-$semilla') + hexDe('sig2-$semilla'),
    );

double mediana(List<double> xs) {
  final ordenados = [...xs]..sort();
  return ordenados[ordenados.length ~/ 2];
}

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_borrado');
  final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');

  // Calentar JIT/statements con un borrado chico.
  almacen.aplicarBorrado(evento('calentar', kind: 5, tags: [
    ['e', hexDe('nada')],
  ]));

  // kind 5 con 1.000 ids inexistentes, ids nuevos por ronda
  // (tumbas nuevas: el trabajo completo, sin atajo de duplicado).
  final tiemposBorrado = <double>[];
  for (var r = 0; r < 15; r++) {
    final e = evento('borrado-$r', kind: 5, tags: [
      for (var i = 0; i < 1000; i++) ['e', hexDe('objetivo-$r-$i')],
    ]);
    final t0 = Stopwatch()..start();
    final motivo = almacen.aplicarBorrado(e);
    tiemposBorrado.add(t0.elapsedMicroseconds / 1000);
    if (motivo != null) throw StateError('borrado rechazado: $motivo');
  }
  print('aplicarBorrado 1000 ids: mediana '
      '${mediana(tiemposBorrado).toStringAsFixed(2)} ms '
      '(rondas: ${tiemposBorrado.map((t) => t.toStringAsFixed(1)).join(', ')})');

  // Corrección: la tumba bloquea re-publicar lo borrado y un
  // objetivo ajeno rechaza todo sin dejar tumbas.
  final propio = evento('propio');
  almacen.guardar(propio);
  final ajeno = Evento(
    id: hexDe('ajeno'),
    pubkey: hexDe('otro-autor'),
    createdAt: 1700000000,
    kind: 1,
    tags: const [],
    content: '',
    sig: hexDe('sig-ajeno') + hexDe('sig2-ajeno'),
  );
  almacen.guardar(ajeno);
  final motivoAjeno =
      almacen.aplicarBorrado(evento('borrado-ajeno', kind: 5, tags: [
    ['e', propio.id],
    ['e', ajeno.id],
  ]));
  final siguePropio =
      almacen.db.select('SELECT COUNT(*) AS c FROM events').first['c'];
  print('corrección: ajeno rechazado=${motivoAjeno != null}, '
      'eventos en base tras intento=$siguePropio (esperado 2)');
  final motivoPropio =
      almacen.aplicarBorrado(evento('borrado-propio', kind: 5, tags: [
    ['e', propio.id],
  ]));
  print('corrección: propio borrado=${motivoPropio == null}, '
      'estaBorrado=${almacen.estaBorrado(propio)}, '
      're-guardar=${almacen.guardar(propio)} (esperado false)');

  // Referencia: guardar kind 1 nuevo con 1.500 tags e.
  final tiemposGuardar = <double>[];
  for (var r = 0; r < 15; r++) {
    final e = evento('grande-$r', tags: [
      for (var i = 0; i < 1500; i++) ['e', hexDe('tag-$r-$i')],
    ]);
    final t0 = Stopwatch()..start();
    almacen.guardar(e);
    tiemposGuardar.add(t0.elapsedMicroseconds / 1000);
  }
  print('guardar 1500 tags e: mediana '
      '${mediana(tiemposGuardar).toStringAsFixed(2)} ms');
  await dir.delete(recursive: true);
}
