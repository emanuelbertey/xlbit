/// Bench: probar candidatas de difusión por id ajeno
/// (índice por id en Sesion, lib/sesion.dart). Simula el
/// bucle de difundirEvento con Filtro/Evento reales: 1.800
/// suscripciones solo-`ids`[ajeno] (90 conexiones x 20,
/// como banco/bench_difusion_id.py). La vía vieja las
/// dejaba en «sin kinds» y las probaba todas con coincide
/// en cada evento; la nueva las indexa por id y un evento
/// con otro id no prueba ninguna. Con el id que sí
/// coincide, ambas prueban las 1.800 (entregan todas): ahí
/// no debe haber regresión.
/// Uso: dart run banco/bench_difusion_id.dart
library;

import 'package:relay_nostr/claves.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';

void main() {
  final claves = ClavesNostr.generar();
  final honesto = Evento.crear(claves, kind: 1, content: 'nota');
  List<List<Filtro>> subsDe(String id) => [
        for (var i = 0; i < 1800; i++)
          [
            Filtro({
              'ids': [id],
              'limit': 0,
            })
          ],
      ];
  final ajenas = subsDe('b' * 64);
  final propias = subsDe(honesto.id);
  final porIdAjeno = <String, List<List<Filtro>>>{'b' * 64: ajenas};
  final porIdPropio = <String, List<List<Filtro>>>{honesto.id: propias};

  int vieja(List<List<Filtro>> subs, Evento e) {
    var n = 0;
    for (final sub in subs) {
      if (sub.any((f) => f.coincide(e))) n++;
    }
    return n;
  }

  int nueva(Map<String, List<List<Filtro>>> indice, Evento e) {
    var n = 0;
    for (final sub in indice[e.id] ?? const <List<Filtro>>[]) {
      if (sub.any((f) => f.coincide(e))) n++;
    }
    return n;
  }

  assert(vieja(ajenas, honesto) == 0 && nueva(porIdAjeno, honesto) == 0);
  assert(
      vieja(propias, honesto) == 1800 && nueva(porIdPropio, honesto) == 1800);
  final tiempos = <String, List<double>>{
    'vieja-ajeno': [],
    'nueva-ajeno': [],
    'vieja-coincide': [],
    'nueva-coincide': [],
  };
  for (var ronda = 0; ronda < 9; ronda++) {
    for (final (nombre, fn) in [
      ('vieja-ajeno', () => vieja(ajenas, honesto)),
      ('nueva-ajeno', () => nueva(porIdAjeno, honesto)),
      ('vieja-coincide', () => vieja(propias, honesto)),
      ('nueva-coincide', () => nueva(porIdPropio, honesto)),
    ]) {
      final sw = Stopwatch()..start();
      for (var i = 0; i < 200; i++) {
        fn();
      }
      sw.stop();
      tiempos[nombre]!.add(sw.elapsedMicroseconds / 200);
    }
  }
  double mediana(List<double> v) => (v..sort())[v.length ~/ 2];
  String us(String k) => mediana(tiempos[k]!).toStringAsFixed(1);
  print('1.800 subs ids[ajeno], por evento kind 1: '
      'id ajeno vieja ${us('vieja-ajeno')} µs, '
      'nueva ${us('nueva-ajeno')} µs; '
      'id que coincide vieja ${us('vieja-coincide')} µs, '
      'nueva ${us('nueva-coincide')} µs');
}
