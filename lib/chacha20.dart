/// ChaCha20 (RFC 8439) propio: clave de 32 bytes, nonce de
/// 12 bytes y contador desde 0, como pide NIP-44 v2. Cifra y
/// descifra igual (XOR con el flujo).
library;

import 'dart:typed_data';

int _rotar(int v, int c) =>
    ((v << c) | (v >> (32 - c))) & 0xffffffff;

void _cuarto(List<int> s, int a, int b, int c, int d) {
  s[a] = (s[a] + s[b]) & 0xffffffff;
  s[d] = _rotar(s[d] ^ s[a], 16);
  s[c] = (s[c] + s[d]) & 0xffffffff;
  s[b] = _rotar(s[b] ^ s[c], 12);
  s[a] = (s[a] + s[b]) & 0xffffffff;
  s[d] = _rotar(s[d] ^ s[a], 8);
  s[c] = (s[c] + s[d]) & 0xffffffff;
  s[b] = _rotar(s[b] ^ s[c], 7);
}

int _palabra(List<int> bytes, int offset) =>
    bytes[offset] |
    (bytes[offset + 1] << 8) |
    (bytes[offset + 2] << 16) |
    (bytes[offset + 3] << 24);

Uint8List chacha20(List<int> clave, List<int> nonce, List<int> datos) {
  if (clave.length != 32) {
    throw ArgumentError('ChaCha20: clave de 32 bytes');
  }
  if (nonce.length != 12) {
    throw ArgumentError('ChaCha20: nonce de 12 bytes');
  }
  // "expand 32-byte k" + clave + contador + nonce, little-endian.
  final inicial = <int>[
    0x61707865, 0x3320646e, 0x79622d32, 0x6b206574,
    for (var i = 0; i < 8; i++) _palabra(clave, i * 4),
    0,
    for (var i = 0; i < 3; i++) _palabra(nonce, i * 4),
  ];
  final salida = Uint8List(datos.length);
  for (var bloque = 0; bloque * 64 < datos.length; bloque++) {
    inicial[12] = bloque;
    final s = List<int>.of(inicial);
    for (var ronda = 0; ronda < 10; ronda++) {
      _cuarto(s, 0, 4, 8, 12);
      _cuarto(s, 1, 5, 9, 13);
      _cuarto(s, 2, 6, 10, 14);
      _cuarto(s, 3, 7, 11, 15);
      _cuarto(s, 0, 5, 10, 15);
      _cuarto(s, 1, 6, 11, 12);
      _cuarto(s, 2, 7, 8, 13);
      _cuarto(s, 3, 4, 9, 14);
    }
    final desde = bloque * 64;
    final hasta = desde + 64 < datos.length ? desde + 64 : datos.length;
    for (var i = desde; i < hasta; i++) {
      final palabra = (s[(i - desde) ~/ 4] + inicial[(i - desde) ~/ 4]) &
          0xffffffff;
      salida[i] = datos[i] ^ ((palabra >> ((i % 4) * 8)) & 0xff);
    }
  }
  return salida;
}
