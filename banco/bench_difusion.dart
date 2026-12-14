/// Bench de difusión en vivo sola, sin red ni firma: el bucle de
/// evento_handler prueba cada evento contra cada suscripción con
/// Filtro.coincide. Simula 50 clientes × 20 suscripciones (el tope
/// por conexión) con filtros típicos y mide ms por evento difundido.
/// Uso: dart run banco/bench_difusion.dart [eventos]
library;

import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';

void main(List<String> args) {
  final nEventos = args.isNotEmpty ? int.parse(args[0]) : 200;
  String hex(int i) => i.toRadixString(16).padLeft(64, '0');

  // 1.000 filtros: mezcla de kinds, authors, #t y since, como los
  // que dejan abiertos clientes reales.
  final filtros = <Filtro>[
    for (var c = 0; c < 50; c++)
      for (var s = 0; s < 20; s++)
        switch (s % 4) {
          0 => Filtro({
              'kinds': [1, 7],
              '#t': ['tema${s % 5}'],
            }),
          1 => Filtro({
              'authors': [hex(c), hex(c + 1000)],
              'kinds': [1],
            }),
          2 => Filtro({
              'kinds': [1],
              'since': 1700000000,
            }),
          _ => Filtro({
              '#p': [hex(c)],
              'kinds': [1, 9, 1059],
            }),
        },
  ];
  final eventos = [
    for (var i = 0; i < nEventos; i++)
      Evento(
        id: hex(i + 5000),
        pubkey: hex(i % 50),
        createdAt: 1700000000 + i,
        kind: i % 3 == 0 ? 7 : 1,
        tags: [
          ['t', 'tema${i % 5}'],
          ['p', hex(i % 50)],
        ],
        content: 'nota de prueba número $i con algo de texto',
        sig: '0' * 128,
      ),
  ];

  int difundir() {
    var entregas = 0;
    for (final e in eventos) {
      for (final f in filtros) {
        if (f.coincide(e)) entregas++;
      }
    }
    return entregas;
  }

  difundir(); // calentar JIT
  final sw = Stopwatch()..start();
  final entregas = difundir();
  sw.stop();
  final ms = sw.elapsedMicroseconds / 1000;
  final pruebas = nEventos * filtros.length;
  print('difusión: $nEventos eventos × ${filtros.length} suscripciones '
      '= $pruebas coincide en ${ms.toStringAsFixed(1)} ms '
      '(${(ms / nEventos).toStringAsFixed(3)} ms/evento, '
      '${(pruebas / ms * 1000).toStringAsFixed(0)} coincide/s, '
      'entregas=$entregas)');
}
