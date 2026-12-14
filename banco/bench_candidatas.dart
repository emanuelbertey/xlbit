/// Bench: armar las candidatas de la difusión en vivo
/// (Sesion.candidatas en lib/sesion.dart). La vía vieja
/// deduplicaba con un Set de vistas nuevo por evento,
/// hasheando cada candidata aunque no hubiera suscripciones
/// sin `kinds` con las que solapar; la nueva devuelve el
/// conjunto por kind tal cual en ese caso y solo deduplica
/// cuando hay solape posible. Acá se simulan los dos
/// conjuntos (1.800 candidatas kinds[1], ninguna sin kinds)
/// y se alternan las vías en la misma corrida.
/// Uso: dart run banco/bench_candidatas.dart
library;

typedef Sub = ({int ws, String subId, List<int> filtros});

void main() {
  final porKind = <Sub>{
    for (var i = 0; i < 1800; i++)
      (ws: i ~/ 20, subId: 's${i % 20}', filtros: [i]),
  };
  final sinKinds = <Sub>{};

  int vieja() {
    var n = 0;
    Iterable<Sub> candidatas() sync* {
      final vistas = <Sub>{};
      for (final sub in sinKinds) {
        if (vistas.add(sub)) yield sub;
      }
      for (final sub in porKind) {
        if (vistas.add(sub)) yield sub;
      }
    }

    for (final _ in candidatas()) {
      n++;
    }
    return n;
  }

  int nueva() {
    var n = 0;
    Iterable<Sub> candidatas() {
      if (sinKinds.isEmpty) return porKind;
      return () sync* {
        yield* sinKinds;
        for (final sub in porKind) {
          if (!sinKinds.contains(sub)) yield sub;
        }
      }();
    }

    for (final _ in candidatas()) {
      n++;
    }
    return n;
  }

  assert(vieja() == nueva() && vieja() == 1800);
  final tiempos = <String, List<double>>{'vieja': [], 'nueva': []};
  for (var ronda = 0; ronda < 9; ronda++) {
    for (final (nombre, fn) in [('vieja', vieja), ('nueva', nueva)]) {
      final sw = Stopwatch()..start();
      for (var i = 0; i < 200; i++) {
        fn();
      }
      sw.stop();
      tiempos[nombre]!.add(sw.elapsedMicroseconds / 200);
    }
  }
  double mediana(List<double> v) => (v..sort())[v.length ~/ 2];
  print('1.800 candidatas kinds[1], ninguna sin kinds, por evento: '
      'vieja ${mediana(tiempos['vieja']!).toStringAsFixed(1)} µs, '
      'nueva ${mediana(tiempos['nueva']!).toStringAsFixed(1)} µs');
}
