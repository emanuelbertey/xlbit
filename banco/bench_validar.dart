/// Costo en el hilo principal de `Evento.validarSinFirma`, que
/// corre por cada EVENT antes de mandar la firma al pool:
/// escaneo manual de hex (lib/hex.dart) + serializar + SHA-256
/// para el id. Compara la validación actual contra la anterior,
/// que creaba un `RegExp` nuevo por llamada y lo aplicaba a
/// id/pubkey/sig (64+64+128 caracteres), copiada acá como
/// referencia, con rondas alternadas y mediana porque la VM
/// comparte CPU y una sola pasada miente.
/// Uso: dart run banco/bench_validar.dart
library;

import 'package:relay_nostr/claves.dart';
import 'package:relay_nostr/evento.dart';

/// Misma semántica que validarSinFirma, con el RegExp anterior.
String? validarAntes(Evento e) {
  final hex = RegExp(r'^[0-9a-f]+$');
  if (e.id.length != 64 ||
      e.pubkey.length != 64 ||
      e.sig.length != 128 ||
      !hex.hasMatch(e.id) ||
      !hex.hasMatch(e.pubkey) ||
      !hex.hasMatch(e.sig)) {
    return 'invalid: id/pubkey/sig no son hex minúscula';
  }
  if (e.kind < 0 || e.kind > 65535 || e.createdAt < 0) {
    return 'invalid: kind o created_at fuera de rango';
  }
  if (e.tags.any((t) => t.isEmpty)) {
    return 'invalid: tag vacío, debe tener al menos el nombre';
  }
  final esperado =
      Evento.calcularId(e.pubkey, e.createdAt, e.kind, e.tags, e.content);
  if (esperado != e.id) return 'invalid: id no coincide con el hash';
  return null;
}

double _mediana(List<double> valores) {
  final ordenados = [...valores]..sort();
  return ordenados[ordenados.length ~/ 2];
}

void escenario(String nombre, Evento e) {
  if (e.validarSinFirma() != validarAntes(e)) {
    throw StateError('$nombre: la variante no da lo mismo');
  }
  const n = 2000;
  for (var i = 0; i < 200; i++) {
    e.validarSinFirma();
    validarAntes(e);
  }
  final tiemposActual = <double>[];
  final tiemposAntes = <double>[];
  for (var ronda = 0; ronda < 9; ronda++) {
    for (final (fn, tiempos) in ronda.isEven
        ? [
            (e.validarSinFirma, tiemposActual),
            (() => validarAntes(e), tiemposAntes)
          ]
        : [
            (() => validarAntes(e), tiemposAntes),
            (e.validarSinFirma, tiemposActual)
          ]) {
      final sw = Stopwatch()..start();
      for (var i = 0; i < n; i++) {
        fn();
      }
      tiempos.add(sw.elapsedMicroseconds / n);
    }
  }
  print('$nombre: actual ${_mediana(tiemposActual).toStringAsFixed(2)} us/op, '
      'antes ${_mediana(tiemposAntes).toStringAsFixed(2)} us/op');
}

void main() {
  final claves = ClavesNostr.desdePrivada('11' * 32);
  escenario(
      'nota corta',
      Evento.crear(claves,
          kind: 1,
          content: 'hola mundo, esto es una nota de prueba',
          tags: const [
            ['t', 'nostr']
          ],
          createdAt: 1700000000));
  escenario(
      'articulo 10KB',
      Evento.crear(claves,
          kind: 30023,
          content: 'palabra ' * 1250,
          tags: const [
            ['d', 'articulo']
          ],
          createdAt: 1700000000));
  // Rechazo temprano: sig no-hex (no llega al SHA-256).
  final bueno =
      Evento.crear(claves, kind: 1, content: 'x', createdAt: 1700000000);
  escenario(
      'sig invalida',
      Evento(
          id: bueno.id,
          pubkey: bueno.pubkey,
          createdAt: bueno.createdAt,
          kind: 1,
          tags: const [],
          content: 'x',
          sig: 'Z' * 128));
}
