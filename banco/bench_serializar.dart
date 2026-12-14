/// Costo en el hilo principal de serializar un evento para
/// calcular su id (`Evento.serializar`/`_escapar`), que se paga
/// por cada EVENT en `validarSinFirma` antes de mandar la firma
/// al pool. Compara la implementación actual de la librería
/// (camino rápido sin especiales + escape por `replaceAll`
/// nativo) contra la anterior (runa por runa con StringBuffer,
/// copiada acá como referencia) con rondas alternadas y mediana,
/// porque
/// la VM comparte CPU y una sola pasada miente.
/// Uso: dart run banco/bench_serializar.dart
library;

import 'package:relay_nostr/evento.dart';

String escaparAntes(String s) {
  final b = StringBuffer('"');
  for (final c in s.runes) {
    switch (c) {
      case 0x0A:
        b.write(r'\n');
      case 0x22:
        b.write(r'\"');
      case 0x5C:
        b.write(r'\\');
      case 0x0D:
        b.write(r'\r');
      case 0x09:
        b.write(r'\t');
      case 0x08:
        b.write(r'\b');
      case 0x0C:
        b.write(r'\f');
      default:
        b.writeCharCode(c);
    }
  }
  return (b..write('"')).toString();
}

String serializarAntes(String pubkey, int createdAt, int kind,
    List<List<String>> tags, String content) {
  final tagsJson =
      tags.map((t) => '[${t.map(escaparAntes).join(',')}]').join(',');
  return '[0,${escaparAntes(pubkey)},$createdAt,$kind,'
      '[$tagsJson],${escaparAntes(content)}]';
}

double _mediana(List<double> valores) {
  final ordenados = [...valores]..sort();
  return ordenados[ordenados.length ~/ 2];
}

void escenario(String nombre, String content, List<List<String>> tags) {
  final pubkey = 'a' * 64;
  String actual() => Evento.serializar(pubkey, 1700000000, 1, tags, content);
  String antes() => serializarAntes(pubkey, 1700000000, 1, tags, content);
  if (actual() != antes()) {
    throw StateError('$nombre: la variante no da lo mismo');
  }
  final n = content.length > 50000 ? 100 : 2000;
  for (var i = 0; i < 200; i++) {
    actual();
    antes();
  }
  final tiemposActual = <double>[];
  final tiemposAntes = <double>[];
  for (var ronda = 0; ronda < 7; ronda++) {
    for (final (fn, tiempos) in ronda.isEven
        ? [(actual, tiemposActual), (antes, tiemposAntes)]
        : [(antes, tiemposAntes), (actual, tiemposActual)]) {
      final sw = Stopwatch()..start();
      for (var i = 0; i < n; i++) {
        fn();
      }
      tiempos.add(sw.elapsedMicroseconds / n);
    }
  }
  print('$nombre (${content.length} chars, ${tags.length} tags): '
      'actual ${_mediana(tiemposActual).toStringAsFixed(1)} us/op, '
      'antes ${_mediana(tiemposAntes).toStringAsFixed(1)} us/op');
}

Future<void> main() async {
  escenario('nota corta', 'hola mundo, esto es una nota de prueba', const [
    ['t', 'nostr']
  ]);
  escenario('articulo 10KB', 'palabra ' * 1250, const [
    ['d', 'articulo'],
    ['title', 'Titulo']
  ]);
  escenario('grande 100KB', 'palabra ' * 12500, const [
    ['t', 'nostr']
  ]);
  escenario(
      'con escapes 10KB', 'linea "con comillas" y \\ barra\n' * 320, const [
    ['t', 'nostr']
  ]);
  escenario('muchos tags', 'nota', [
    for (var i = 0; i < 500; i++) ['p', 'b' * 64]
  ]);
  escenario('unicode 10KB', 'áéíóú ñ ü 🚀 ' * 800, const [
    ['t', 'nostr']
  ]);
}
