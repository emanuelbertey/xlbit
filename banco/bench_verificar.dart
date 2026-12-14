/// Bench de verificación Schnorr BIP-340 sola, sin red ni SQL:
/// es el costo dominante de aceptar un EVENT (validar -> verificar).
/// Uso: dart run banco/bench_verificar.dart [repeticiones]
library;

import 'dart:io';

import 'package:relay_nostr/claves.dart';
import 'package:relay_nostr/curva.dart';
import 'package:relay_nostr/hex.dart';
import 'package:relay_nostr/verificar.dart';

void main(List<String> args) {
  final rep = args.isNotEmpty ? int.parse(args[0]) : 50;
  // Clave fija (d=1): firma una vez, verificar es lo que se mide.
  final claves = ClavesNostr.desdePrivada('0' * 63 + '1');
  final mensaje = hexABytes(
      'aabbccddeeff00112233445566778899aabbccddeeff00112233445566778899');
  final firma = claves.firmar(mensaje);
  if (!verificarFirma(claves.publica, mensaje, firma)) {
    stderr.writeln('la firma de prueba no verifica');
    exit(1);
  }
  double medir(void Function() fn) {
    for (var i = 0; i < 10; i++) {
      fn(); // calentar JIT
    }
    final sw = Stopwatch()..start();
    for (var i = 0; i < rep; i++) {
      fn();
    }
    sw.stop();
    return sw.elapsedMicroseconds / 1000 / rep;
  }

  var ok = 0;
  final msVerificar = medir(() {
    if (verificarFirma(claves.publica, mensaje, firma)) ok++;
  });
  final msMultiplicar = medir(() {
    multiplicar(BigInt.parse('123456789abcdef' * 4, radix: 16), generador);
  });
  print('verificarFirma: ${msVerificar.toStringAsFixed(2)} ms/op '
      '(${(1000 / msVerificar).toStringAsFixed(0)} ops/s, ok=$ok/${rep + 10})');
  print('multiplicar:    ${msMultiplicar.toStringAsFixed(2)} ms/op '
      '(${(1000 / msMultiplicar).toStringAsFixed(0)} ops/s)');
}
