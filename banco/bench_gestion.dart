/// Costo de los chequeos de gestión que paga cada EVENT en el
/// hilo principal (handler EVENT): banpubkey + banevent +
/// disallowkind + hayAlguno(allowpubkey) + vanishHasta, tal cual
/// los llama _procesar. Uso: dart run banco/bench_gestion.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/gestion.dart';

import 'bench_sql.dart' show hexDe, medirMs;

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_gestion');
  final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');
  final g = Gestion(almacen.db);
  final pubkey = hexDe('autor');
  final id = hexDe('evento');

  bool chequeoEvento() =>
      g.tiene('banpubkey', pubkey) ||
      g.tiene('banevent', id) ||
      g.tiene('disallowkind', '1') ||
      (g.hayAlguno('allowpubkey') && !g.tiene('allowpubkey', pubkey)) ||
      g.vanishHasta(pubkey) != null;

  // Calentar (JIT y, si hay cache, su carga perezosa).
  for (var i = 0; i < 3000; i++) {
    chequeoEvento();
  }
  final vacio = medirMs(chequeoEvento, 5000);
  print('gestion vacía (caso común): ${vacio.toStringAsFixed(4)} ms/EVENT '
      '(${(vacio * 1000).toStringAsFixed(1)} µs en 5 chequeos)');

  // Con allowlist activa se suma tiene('allowpubkey', pubkey).
  g.poner('allowpubkey', pubkey);
  for (var i = 0; i < 3000; i++) {
    chequeoEvento();
  }
  final conAllow = medirMs(chequeoEvento, 5000);
  print('con allowlist:              ${conAllow.toStringAsFixed(4)} ms/EVENT '
      '(${(conAllow * 1000).toStringAsFixed(1)} µs en 6 chequeos)');

  // Corrección tras mutar: ban puesto y quitado se ve al instante.
  g.poner('banpubkey', pubkey);
  final baneado = chequeoEvento();
  g.quitar('banpubkey', pubkey);
  final libre = chequeoEvento();
  g.registrarVanish(pubkey, 123, '{}');
  final vanish = g.vanishHasta(pubkey);
  print('ban puesto=$baneado tras quitar=$libre vanishHasta=$vanish');
  almacen.cerrar();
  await dir.delete(recursive: true);
}
