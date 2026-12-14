/// Bench: probar candidatas de difusión por autor ajeno
/// (índice por autor en Sesion, lib/sesion.dart). Simula el
/// bucle de difundirEvento con Filtro/Evento reales: 1.800
/// suscripciones kinds[1] authors[ajeno] (90 conexiones x 20,
/// como banco/bench_difusion_autor.py). La vía vieja las
/// probaba todas con coincide en cada kind 1; la nueva las
/// indexa por autor y un evento de otro autor no prueba
/// ninguna. Con el autor que sí coincide, ambas prueban las
/// 1.800 (entregan todas): ahí no debe haber regresión.
/// Uso: dart run banco/bench_difusion_autor.dart
library;

import 'package:relay_nostr/claves.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';

void main() {
  final ajeno = 'f' * 64;
  final subs = <List<Filtro>>[
    for (var i = 0; i < 1800; i++)
      [
        Filtro({
          'kinds': [1],
          'authors': [ajeno],
          'limit': 0,
        })
      ],
  ];
  final porAutor = <String, List<List<Filtro>>>{ajeno: subs};
  final honesto = Evento.crear(ClavesNostr.generar(), kind: 1, content: 'nota');
  // Evento del autor que las subs piden: pubkey forzada a
  // ajeno (coincide no verifica firma, solo campos).
  final delAjeno = Evento(
      id: 'a' * 64,
      pubkey: ajeno,
      createdAt: honesto.createdAt,
      kind: 1,
      tags: const [],
      content: 'nota',
      sig: 'b' * 128);

  int vieja(Evento e) {
    var n = 0;
    for (final sub in subs) {
      if (sub.any((f) => f.coincide(e))) n++;
    }
    return n;
  }

  int nueva(Evento e) {
    var n = 0;
    for (final sub in porAutor[e.pubkey] ?? const <List<Filtro>>[]) {
      if (sub.any((f) => f.coincide(e))) n++;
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
  print('1.800 subs kinds[1] authors[ajeno], por evento kind 1: '
      'autor ajeno vieja ${us('vieja-ajeno')} µs, '
      'nueva ${us('nueva-ajeno')} µs; '
      'autor que coincide vieja ${us('vieja-coincide')} µs, '
      'nueva ${us('nueva-coincide')} µs');
}
