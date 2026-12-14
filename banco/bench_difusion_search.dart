/// Bench de difusión con `search` de términos DISTINTOS por filtro:
/// el cache por término de Filtro.coincide (filtro.dart) cubre el
/// mismo término repetido en 200 filtros (bench_difusion_abusiva:
/// 0,035 ms/evento), pero cada término distinto re-escanea el
/// contenido entero en minúsculas. Una conexión deja 20 subs x 10
/// filtros = 200 términos distintos vivos sin pagar más que el REQ
/// inicial, y cada evento honesto grande paga 200 escaneos de
/// subcadena en el hilo principal. Eventos frescos por ronda: el
/// cache es por objeto Evento (Expando) y reusarlos mediría el
/// cache, no el escaneo. Uso:
/// dart run banco/bench_difusion_search.dart [eventos]
library;

import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';

void main(List<String> args) {
  final nEventos = args.isNotEmpty ? int.parse(args[0]) : 20;
  String hex(int i) => i.toRadixString(16).padLeft(64, '0');

  // Términos ausentes y distintos con prefijo que sí aparece en el
  // contenido: el escaneo compara casi todo el término en cada
  // aparición antes de fallar, como haría un atacante.
  List<Filtro> filtrosDistintos(int n) => [
        for (var s = 0; s < n; s++)
          Filtro({
            'kinds': [1],
            'search': 'palabra palabra palabra ausente$s',
          }),
      ];

  final escenarios = <String, List<Filtro>>{
    'search distinto x200 (1 conn)': filtrosDistintos(200),
    'search distinto x2000 (10 conn)': filtrosDistintos(2000),
    'search mismo x200 (control)': [
      for (var s = 0; s < 200; s++)
        Filtro({
          'kinds': [1],
          'search': 'palabra palabra palabra ausente0',
        }),
    ],
  };

  var ronda = 0;
  List<Evento> eventosFrescos(int kb) => [
        for (var i = 0; i < nEventos; i++)
          Evento(
            id: hex(ronda * 100000 + i + 5000),
            pubkey: hex(1),
            createdAt: 1700000000 + i,
            kind: 1,
            tags: const [],
            content: 'nota honesta ${'palabra ' * (kb * 128)} $i',
            sig: '0' * 128,
          ),
      ];

  for (final kb in [2, 32, 90]) {
    for (final escenario in escenarios.entries) {
      int difundir() {
        ronda++;
        var entregas = 0;
        for (final e in eventosFrescos(kb)) {
          for (final f in escenario.value) {
            if (f.coincide(e)) entregas++;
          }
        }
        return entregas;
      }

      difundir(); // calentar JIT
      // Mediana de 3 rondas: la VM es compartida con el otro reloj.
      final tiempos = <double>[];
      var entregas = 0;
      for (var r = 0; r < 3; r++) {
        final sw = Stopwatch()..start();
        entregas = difundir();
        sw.stop();
        tiempos.add(sw.elapsedMicroseconds / 1000 / nEventos);
      }
      tiempos.sort();
      print('contenido ${kb}KiB ${escenario.key}: '
          '${tiempos[1].toStringAsFixed(3)} ms/evento '
          '(entregas=$entregas)');
    }
  }
}
