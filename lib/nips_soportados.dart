/// NIPs declarados en NIP-11, en un solo lugar: los usa la
/// info del relay (relay.dart) y la publicación propia
/// NIP-66 (publicacion_relay.dart, tag `N` por NIP).
/// Las extensiones con letra no entran en supported_nips
/// (lista de números): se declaran aparte, sin fingir un
/// número. 19/21/27/44/49 son librerías del proyecto: el relay
/// no descifra DM ajenos, en el protocolo van hex, no bech32, y
/// nunca ve la clave privada ni la contraseña de un ncryptsec.
/// 65/66: se sirven y validan siempre; la publicación propia
/// hacia afuera solo con [publicacion] auto_push = true.
library;

const nipsSoportados = [
  1, 2, 3, 4, 5, 9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 21, 22,
  23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38,
  39, 40, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 56,
  57, 58, 59, 60, 61, 62, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73,
  75, 77, 78, 82, 84, 85, 86, 87, 88, 89, 90, 92, 94, 98, 99,
];

const extensionesNipSoportadas = [
  '5A', '7D', 'A0', 'A3', 'A4', 'B0', 'B7', 'C0', 'C7', 'CC',
  'CD', 'F4',
];
