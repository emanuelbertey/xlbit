/// Bench del pool de verificación: mismas firmas, secuencial en
/// este hilo vs pool de 1/2/3 isolates, rondas intercaladas para
/// que el ruido de la VM pegue parejo. Uso:
///   dart run banco/bench_pool.dart [firmasPorRonda]
library;

import 'dart:io';

import 'package:relay_nostr/claves.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/hex.dart';
import 'package:relay_nostr/pool_verificacion.dart';
import 'package:relay_nostr/verificar.dart';

Future<void> main(List<String> args) async {
  final n = args.isNotEmpty ? int.parse(args[0]) : 300;
  // 20 autores como el escenario 20x10: la caché de puntos por
  // isolate se comporta igual que en el relay.
  final autores = [for (var i = 0; i < 20; i++) ClavesNostr.generar()];
  final eventos = [
    for (var i = 0; i < n; i++)
      Evento.crear(autores[i % 20], kind: 1, content: 'bench $i'),
  ];
  final pools = {
    for (final t in [1, 2, 3]) t: PoolVerificacion(trabajadores: t),
  };
  for (final pool in pools.values) {
    await pool.arrancar();
  }
  print('núcleos=${Platform.numberOfProcessors} firmas/ronda=$n');

  Future<double> rondaPool(PoolVerificacion pool) async {
    final reloj = Stopwatch()..start();
    final resultados = await Future.wait([
      for (final e in eventos) pool.verificar(e.pubkey, e.id, e.sig)!,
    ]);
    reloj.stop();
    if (resultados.any((r) => r != ResultadoFirma.valida)) {
      throw StateError('firma válida rechazada por el pool');
    }
    return reloj.elapsedMicroseconds / 1000;
  }

  double rondaSecuencial() {
    final reloj = Stopwatch()..start();
    for (final e in eventos) {
      if (!verificarFirma(e.pubkey, hexABytes(e.id), e.sig)) {
        throw StateError('firma válida rechazada en secuencial');
      }
    }
    reloj.stop();
    return reloj.elapsedMicroseconds / 1000;
  }

  // Calentamiento de este hilo y rondas intercaladas.
  rondaSecuencial();
  final tiempos = <String, List<double>>{'secuencial': []};
  for (var ronda = 0; ronda < 3; ronda++) {
    tiempos['secuencial']!.add(rondaSecuencial());
    for (final entrada in pools.entries) {
      tiempos
          .putIfAbsent('pool ${entrada.key}', () => [])
          .add(await rondaPool(entrada.value));
    }
  }
  for (final entrada in tiempos.entries) {
    final mejor = entrada.value.reduce((a, b) => a < b ? a : b);
    final media =
        entrada.value.reduce((a, b) => a + b) / entrada.value.length;
    print('${entrada.key}: media ${media.toStringAsFixed(0)} ms '
        '(${(n / (media / 1000)).toStringAsFixed(0)} firmas/s), '
        'mejor ${mejor.toStringAsFixed(0)} ms '
        '(${(n / (mejor / 1000)).toStringAsFixed(0)} firmas/s)');
  }
  for (final pool in pools.values) {
    await pool.cerrar();
  }
}
