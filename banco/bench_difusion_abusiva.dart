/// Bench de difusión abusiva: el peor caso que los topes de
/// limites.dart permiten dejar abierto. Una conexión puede dejar
/// 20 suscripciones × 10 filtros, cada filtro con hasta 1.000
/// valores; la difusión prueba cada evento honesto contra todos
/// esos filtros en el hilo principal, así que el costo lo paga
/// otro. Simula 10 conexiones abusivas (200 suscripciones de un
/// filtro) en tres formas que no matchean nunca: authors con
/// 1.000 hex64, kinds con 1.000 kinds y search sobre contenido
/// grande. Uso: dart run banco/bench_difusion_abusiva.dart [eventos]
library;

import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';

void main(List<String> args) {
  final nEventos = args.isNotEmpty ? int.parse(args[0]) : 50;
  String hex(int i) => i.toRadixString(16).padLeft(64, '0');

  // Prefijo común largo: startsWith compara casi todo el string
  // antes de fallar, como haría un atacante que conoce el formato.
  final autores = [
    for (var i = 0; i < 1000; i++) '${'a' * 60}${hex(i).substring(60)}'
  ];
  final kinds = [for (var i = 0; i < 1000; i++) 10000 + i];
  final valoresP = [
    for (var i = 0; i < 1000; i++) '${'b' * 60}${hex(i).substring(60)}'
  ];

  final escenarios = <String, List<Filtro>>{
    'authors x1000': [
      for (var s = 0; s < 200; s++) Filtro({'authors': autores}),
    ],
    'kinds x1000': [
      for (var s = 0; s < 200; s++) Filtro({'kinds': kinds}),
    ],
    '#p x1000': [
      for (var s = 0; s < 200; s++) Filtro({'#p': valoresP}),
    ],
    'search 32KiB': [
      for (var s = 0; s < 200; s++)
        Filtro({
          'kinds': [1],
          'search': 'termino-que-no-esta'
        }),
    ],
  };

  final eventos = [
    for (var i = 0; i < nEventos; i++)
      Evento(
        id: hex(i + 5000),
        pubkey: '${'a' * 60}ffff',
        createdAt: 1700000000 + i,
        kind: 1,
        tags: [
          ['p', '${'b' * 60}ffff'],
          for (var t = 0; t < 100; t++) ['t', 'tema$t'],
        ],
        content: 'nota honesta ${'x' * 32768}',
        sig: '0' * 128,
      ),
  ];

  for (final escenario in escenarios.entries) {
    int difundir() {
      var entregas = 0;
      for (final e in eventos) {
        for (final f in escenario.value) {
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
    print('${escenario.key}: $nEventos eventos × '
        '${escenario.value.length} filtros en '
        '${ms.toStringAsFixed(1)} ms '
        '(${(ms / nEventos).toStringAsFixed(3)} ms/evento, '
        'entregas=$entregas)');
  }
}
