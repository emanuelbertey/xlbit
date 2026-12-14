/// Micro-bench temporal: costo de escanear subcadena vs construir
/// índice de trigramas (bitset / set) por evento, para decidir el
/// umbral en Filtro.coincide. dart run banco/bench_indice_trigramas.dart
library;

import 'dart:typed_data';

void main() {
  for (final kb in [2, 32, 90]) {
    final contenido = 'nota honesta ${'palabra ' * (kb * 128)}';
    final termino = 'palabra palabra palabra ausente7';
    int medir(String nombre, int Function() f) {
      f();
      final tiempos = <double>[];
      var r = 0;
      for (var ronda = 0; ronda < 5; ronda++) {
        final sw = Stopwatch()..start();
        for (var i = 0; i < 20; i++) {
          r += f();
        }
        sw.stop();
        tiempos.add(sw.elapsedMicroseconds / 20);
      }
      tiempos.sort();
      print('${kb}KiB $nombre: ${tiempos[2].toStringAsFixed(1)} us/op (r=$r)');
      return r;
    }

    medir('contains ausente', () => contenido.contains(termino) ? 1 : 0);
    medir('toLowerCase', () => contenido.toLowerCase().length);
    medir('bitset 2^18 trigramas', () {
      final bits = Uint8List(1 << 15);
      final n = contenido.length;
      for (var i = 0; i + 2 < n; i++) {
        final h = (contenido.codeUnitAt(i) * 65599 +
                contenido.codeUnitAt(i + 1) * 257 +
                contenido.codeUnitAt(i + 2)) &
            0x3FFFF;
        bits[h >> 3] |= 1 << (h & 7);
      }
      return bits[0];
    });
    medir('set trigramas', () {
      final s = <int>{};
      final n = contenido.length;
      for (var i = 0; i + 2 < n; i++) {
        s.add((contenido.codeUnitAt(i) << 32) |
            (contenido.codeUnitAt(i + 1) << 16) |
            contenido.codeUnitAt(i + 2));
      }
      return s.length;
    });

    medir('bitset uni+bi+tri mezclado', () {
      final bits = Uint8List(1 << 15);
      final n = contenido.length;
      void poner(int h) {
        h &= 0x3FFFF;
        bits[h >> 3] |= 1 << (h & 7);
      }
      for (var i = 0; i < n; i++) {
        final c1 = contenido.codeUnitAt(i);
        poner(c1 * 0x9E3779B1 ^ 0x11);
        if (i + 1 < n) {
          final c2 = contenido.codeUnitAt(i + 1);
          poner(c1 * 0x9E3779B1 ^ c2 * 0x85EBCA6B ^ 0x22);
          if (i + 2 < n) {
            final c3 = contenido.codeUnitAt(i + 2);
            var h = c1 * 0x9E3779B1 ^ c2 * 0x85EBCA6B ^ c3 * 0xC2B2AE35;
            h ^= h >> 13;
            poner(h);
          }
        }
      }
      return bits[0];
    });
  }
}
