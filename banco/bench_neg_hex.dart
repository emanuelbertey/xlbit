/// Costo en el hilo principal de validar el hex de un mensaje
/// NEG-OPEN/NEG-MSG (lib/handlers/neg_handler.dart): el mensaje
/// puede traer ~120.000 caracteres hex (tope 128 KiB) y se
/// valida antes de cargar registros o reconciliar, repetible
/// 20 veces/s por conexión (rate limit). Compara el RegExp
/// anterior, creado por llamada, contra el escaneo manual
/// actual (esHexMinuscula de lib/hex.dart), con rondas
/// alternadas y mediana porque la VM comparte CPU.
/// Uso: dart run banco/bench_neg_hex.dart
library;

import 'package:relay_nostr/hex.dart';

bool hexAntes(String h) =>
    h.length.isEven && RegExp(r'^[0-9a-f]*$').hasMatch(h);

bool hexNuevo(String h) => h.length.isEven && esHexMinuscula(h, h.length);

double _mediana(List<double> valores) {
  final ordenados = [...valores]..sort();
  return ordenados[ordenados.length ~/ 2];
}

void escenario(String nombre, String s, int n) {
  if (hexAntes(s) != hexNuevo(s)) {
    throw StateError('$nombre: la variante no da lo mismo');
  }
  for (var i = 0; i < 20; i++) {
    hexAntes(s);
    hexNuevo(s);
  }
  final tiemposAntes = <double>[];
  final tiemposNuevo = <double>[];
  for (var ronda = 0; ronda < 9; ronda++) {
    for (final (fn, tiempos) in ronda.isEven
        ? [(hexAntes, tiemposAntes), (hexNuevo, tiemposNuevo)]
        : [(hexNuevo, tiemposNuevo), (hexAntes, tiemposAntes)]) {
      final sw = Stopwatch()..start();
      var ok = 0;
      for (var i = 0; i < n; i++) {
        if (fn(s)) ok++;
      }
      sw.stop();
      if (ok < 0) print(ok); // que el JIT no elimine el bucle
      tiempos.add(sw.elapsedMicroseconds / n);
    }
  }
  print('$nombre (${s.length} caracteres): regex '
      '${_mediana(tiemposAntes).toStringAsFixed(2)} µs/op, manual '
      '${_mediana(tiemposNuevo).toStringAsFixed(2)} µs/op');
}

void main() {
  escenario('NEG chico válido', 'ab12' * 50, 20000);
  escenario('NEG IdList válido', 'ab12' * 2000, 2000);
  escenario('NEG máximo válido', 'ab12' * 30000, 200);
  escenario('NEG máximo inválido al final', '${'ab12' * 29999}ab1Z', 200);
  escenario('NEG máximo inválido al principio', 'Z${'ab12' * 29999}ab1', 20000);
}
