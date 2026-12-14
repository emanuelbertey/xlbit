/// Bench Schnorr BIP-340: la verificación propia del relay contra
/// librerías Dart de pub.dev, misma firma y mismo mensaje.
///
/// Librerías (SOLO dev_dependencies, no entran al relay):
/// - bip340 0.3.1: la clásica de Nostr, API en hex, pointycastle.
/// - dostr_secp256k1 0.1.0: Dart puro optimizado, API en bytes.
/// Ninguna usa FFI/nativo: las dos son Dart puro, como la nuestra.
///
/// Método: calentamiento de cada una, 5 rondas intercaladas (para
/// que el ruido de la VM pegue parejo), mediana de ms/op.
/// Cada una se llama por su API nativa: la nuestra y bip340 reciben
/// hex y decodifican adentro; dostr recibe bytes ya decodificados.
/// Uso: dart run banco/bench_schnorr_vs.dart [repeticiones_por_ronda]
library;

import 'dart:io';
import 'dart:typed_data';

import 'package:bip340/bip340.dart' as bip340;
import 'package:dostr_secp256k1/dostr_secp256k1.dart' as dostr;
import 'package:relay_nostr/claves.dart';
import 'package:relay_nostr/hex.dart';
import 'package:relay_nostr/verificar.dart';

void main(List<String> args) {
  final rep = args.isNotEmpty ? int.parse(args[0]) : 300;
  const rondas = 5;

  // Misma clave, mismo mensaje, misma firma para las tres.
  final claves = ClavesNostr.desdePrivada('0' * 63 + '1');
  const mensajeHex =
      'aabbccddeeff00112233445566778899aabbccddeeff00112233445566778899';
  final mensaje = hexABytes(mensajeHex);
  final firmaHex = claves.firmar(mensaje);
  final firma = Uint8List.fromList(hexABytes(firmaHex));
  final publica = Uint8List.fromList(hexABytes(claves.publica));

  final impls = <String, bool Function()>{
    'nuestra (lib/verificar.dart)': () =>
        verificarFirma(claves.publica, mensaje, firmaHex),
    'bip340 0.3.1': () => bip340.verify(claves.publica, mensajeHex, firmaHex),
    'dostr_secp256k1 0.1.0': () =>
        dostr.Schnorr.verify(mensaje, firma, publica),
  };

  // Las tres tienen que aceptar la firma y rechazar una tocada.
  final firmaMala = Uint8List.fromList(firma)..[40] ^= 1;
  final malaHex = bytesAHex(firmaMala);
  final chequeos = <String, bool>{
    'nuestra': verificarFirma(claves.publica, mensaje, firmaHex) &&
        !verificarFirma(claves.publica, mensaje, malaHex),
    'bip340': bip340.verify(claves.publica, mensajeHex, firmaHex) &&
        !bip340.verify(claves.publica, mensajeHex, malaHex),
    'dostr': dostr.Schnorr.verify(mensaje, firma, publica) &&
        !dostr.Schnorr.verify(mensaje, firmaMala, publica),
  };
  chequeos.forEach((nombre, ok) {
    if (!ok) {
      stderr.writeln('$nombre no pasa el chequeo firma buena/mala');
      exit(1);
    }
  });
  print('chequeo firma buena aceptada y mala rechazada: las tres OK');
  print('nota: la nuestra cachea el punto de la pubkey (autor repetido);');
  print('bip340 y dostr levantan el punto en cada verificación.');
  print('');

  // Calentamiento JIT de cada una.
  for (final fn in impls.values) {
    var ok = 0;
    for (var i = 0; i < 50; i++) {
      if (fn()) ok++;
    }
    if (ok != 50) {
      stderr.writeln('calentamiento con fallas: $ok/50');
      exit(1);
    }
  }

  final muestras = {for (final nombre in impls.keys) nombre: <double>[]};
  for (var ronda = 0; ronda < rondas; ronda++) {
    for (final entrada in impls.entries) {
      var ok = 0;
      final sw = Stopwatch()..start();
      for (var i = 0; i < rep; i++) {
        if (entrada.value()) ok++;
      }
      sw.stop();
      if (ok != rep) {
        stderr.writeln('${entrada.key}: $ok/$rep verificaron');
        exit(1);
      }
      muestras[entrada.key]!.add(sw.elapsedMicroseconds / 1000 / rep);
    }
  }

  double mediana(List<double> xs) {
    final ordenadas = [...xs]..sort();
    return ordenadas[ordenadas.length ~/ 2];
  }

  print('verificar misma firma, $rondas rondas x $rep, mediana:');
  final resultados = [
    for (final e in muestras.entries) (e.key, mediana(e.value), e.value),
  ]..sort((a, b) => a.$2.compareTo(b.$2));
  for (final (nombre, ms, todas) in resultados) {
    final detalle = todas.map((x) => x.toStringAsFixed(2)).join(' ');
    print('${nombre.padRight(32)} ${ms.toStringAsFixed(2)} ms/op '
        '(${(1000 / ms).toStringAsFixed(0)} ops/s)  rondas: $detalle');
  }
  final ganadora = resultados.first;
  final nuestra = resultados.firstWhere((r) => r.$1.startsWith('nuestra'));
  if (ganadora.$1.startsWith('nuestra')) {
    print('gana la nuestra');
  } else {
    print('gana ${ganadora.$1}: '
        '${(nuestra.$2 / ganadora.$2).toStringAsFixed(1)}x la nuestra');
  }
}
