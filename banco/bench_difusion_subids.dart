/// Bench: difusión con subIds todos distintos (1000 conexiones,
/// cada una su subId). Hoy cada subId distinto paga
/// jsonEncode(['EVENT', subId, evento.aJson()]) entero; la
/// alternativa codifica el evento una vez y concatena el
/// prefijo por subId, como ya hace el REQ con textos de SQLite.
/// Uso: dart run banco/bench_difusion_subids.dart
library;

import 'dart:convert';

import 'package:relay_nostr/cola_salida.dart';
import 'package:relay_nostr/evento.dart';

void main() {
  String hex(int i) => i.toRadixString(16).padLeft(64, '0');
  final subIds = [for (var i = 0; i < 1000; i++) 'sub-$i'];
  Evento evento(int kb) => Evento(
        id: hex(1),
        pubkey: hex(2),
        createdAt: 1700000000,
        kind: 1,
        tags: [
          ['t', 'tema'],
          ['p', hex(3)],
        ],
        content: 'texto de prueba con ñ y "comillas" ' * (kb * 1024 ~/ 36),
        sig: '0' * 128,
      );

  int actual(Evento e) {
    var bytes = 0;
    final porSub = <String, (String, int)>{};
    for (final sub in subIds) {
      final (t, b) = porSub.putIfAbsent(sub, () {
        final texto = jsonEncode(['EVENT', sub, e.aJson()]);
        return (texto, largoUtf8(texto));
      });
      bytes += b + t.length * 0;
    }
    return bytes;
  }

  int prefijo(Evento e) {
    var bytes = 0;
    final eventoJson = jsonEncode(e.aJson());
    final bytesEvento = largoUtf8(eventoJson);
    for (final sub in subIds) {
      final pref = '["EVENT",${jsonEncode(sub)},';
      final t = '$pref$eventoJson]';
      bytes += largoUtf8(pref) + bytesEvento + 1 + t.length * 0;
    }
    return bytes;
  }

  for (final kb in [0, 2, 10]) {
    final e = evento(kb);
    // Calentar y verificar que ambas vías dan el mismo texto.
    assert(actual(e) == prefijo(e));
    final tiempos = <String, List<double>>{'actual': [], 'prefijo': []};
    for (var ronda = 0; ronda < 7; ronda++) {
      for (final (nombre, fn) in [('actual', actual), ('prefijo', prefijo)]) {
        final sw = Stopwatch()..start();
        fn(e);
        sw.stop();
        tiempos[nombre]!.add(sw.elapsedMicroseconds / 1000);
      }
    }
    double mediana(List<double> v) => (v..sort())[v.length ~/ 2];
    print('evento ~${kb == 0 ? 0.3 : kb} KB, 1000 subIds distintos: '
        'actual ${mediana(tiempos['actual']!).toStringAsFixed(2)} ms, '
        'prefijo ${mediana(tiempos['prefijo']!).toStringAsFixed(2)} ms');
  }
}
