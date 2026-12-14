/// Micro-banco del NEG-MSG IdList sobre el rango entero: sesión
/// de 50.000 registros, IdList con un id ajeno y bound infinito.
/// La primera respuesta es el IdList propio; las repeticiones
/// responden Skip pero igual calculan have/need contra los
/// 50.000 propios. La medición por WebSocket con usuarios Python
/// está en banco/bench_neg_idlist.py.
/// Uso: dart run banco/bench_neg_idlist.dart
library;

import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:relay_nostr/negentropy.dart';

void main() {
  final neg = Negentropy([
    for (var i = 0; i < 50000; i++)
      RegistroNegentropy(1700000000 + i,
          Uint8List.fromList(sha256.convert('id-$i'.codeUnits).bytes)),
  ]);
  final mensaje = Uint8List.fromList([
    0x61, 0, 0, 2, 1, // versión, bound infinito, modo IdList, 1 id
    ...List.filled(32, 0xaa),
  ]);
  // Primera: responde el IdList propio entero y deja el rango
  // marcado como enviado; calienta el JIT de paso.
  var r = neg.reconcile(mensaje);
  print('have=${r.have.length} need=${r.need.length} '
      'respuesta=${r.respuesta?.length} bytes');
  final tiempos = <double>[];
  for (var i = 0; i < 15; i++) {
    final reloj = Stopwatch()..start();
    r = neg.reconcile(mensaje);
    reloj.stop();
    tiempos.add(reloj.elapsedMicroseconds / 1000);
  }
  tiempos.sort();
  print('reconcile IdList 1 ajeno / 50k propios x15: '
      'mediana ${tiempos[7].toStringAsFixed(1)} ms '
      '(min ${tiempos.first.toStringAsFixed(1)}, '
      'max ${tiempos.last.toStringAsFixed(1)}), '
      'have=${r.have.length} need=${r.need.length}');
}
