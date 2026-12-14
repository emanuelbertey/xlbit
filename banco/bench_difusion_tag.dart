/// Bench: probar candidatas de difusión por tag ajeno
/// (índice por (letra, valor) en Sesion, lib/sesion.dart).
/// Simula el bucle de difundirEvento con Filtro/Evento
/// reales: 1.800 suscripciones kinds[1] #t[ajeno] (90
/// conexiones x 20, como banco/bench_difusion_tag.py). La
/// vía vieja las probaba todas con coincide en cada kind 1
/// (indexadas solo por kind); la nueva las indexa por tag y
/// un evento con otro #t no prueba ninguna. Con el tag que
/// sí coincide, ambas prueban las 1.800 (entregan todas):
/// ahí no debe haber regresión.
/// Uso: dart run banco/bench_difusion_tag.dart
library;

import 'package:relay_nostr/claves.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';

void main() {
  final subs = <List<Filtro>>[
    for (var i = 0; i < 1800; i++)
      [
        Filtro({
          'kinds': [1],
          '#t': ['ajeno'],
          'limit': 0,
        })
      ],
  ];
  final porTag = <(String, String), List<List<Filtro>>>{
    ('t', 'ajeno'): subs,
  };
  final claves = ClavesNostr.generar();
  final honesto = Evento.crear(claves, kind: 1, content: 'nota', tags: [
    ['t', 'nostr']
  ]);
  final delAjeno = Evento.crear(claves, kind: 1, content: 'nota', tags: [
    ['t', 'ajeno']
  ]);

  int vieja(Evento e) {
    var n = 0;
    for (final sub in subs) {
      if (sub.any((f) => f.coincide(e))) n++;
    }
    return n;
  }

  int nueva(Evento e) {
    var n = 0;
    for (final t in e.tags) {
      if (t.length < 2 || t[0].length != 1) continue;
      for (final sub in porTag[(t[0], t[1])] ?? const <List<Filtro>>[]) {
        if (sub.any((f) => f.coincide(e))) n++;
      }
    }
    return n;
  }

  assert(vieja(honesto) == 0 && nueva(honesto) == 0);
  assert(vieja(delAjeno) == 1800 && nueva(delAjeno) == 1800);
  final tiempos = <String, List<double>>{
    'vieja-ajeno': [],
    'nueva-ajeno': [],
    'vieja-coincide': [],
    'nueva-coincide': [],
  };
  for (var ronda = 0; ronda < 9; ronda++) {
    for (final (nombre, fn, e) in [
      ('vieja-ajeno', vieja, honesto),
      ('nueva-ajeno', nueva, honesto),
      ('vieja-coincide', vieja, delAjeno),
      ('nueva-coincide', nueva, delAjeno),
    ]) {
      final sw = Stopwatch()..start();
      for (var i = 0; i < 200; i++) {
        fn(e);
      }
      sw.stop();
      tiempos[nombre]!.add(sw.elapsedMicroseconds / 200);
    }
  }
  double mediana(List<double> v) => (v..sort())[v.length ~/ 2];
  String us(String k) => mediana(tiempos[k]!).toStringAsFixed(1);
  print('1.800 subs kinds[1] #t[ajeno], por evento kind 1: '
      'tag ajeno vieja ${us('vieja-ajeno')} µs, '
      'nueva ${us('nueva-ajeno')} µs; '
      'tag que coincide vieja ${us('vieja-coincide')} µs, '
      'nueva ${us('nueva-coincide')} µs');
}
