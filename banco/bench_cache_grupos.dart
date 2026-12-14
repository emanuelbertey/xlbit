/// Bench del cache GLOBAL de grupos NIP-29: estados por id (lo
/// llena `puedeLeerGrupo` con el tag `h` de cualquier EVENT
/// difundido, o sea con ids que elige el cliente) y conjuntos
/// de `gruposOcultos` por autenticados (lo llena cada
/// REQ/COUNT/NEG-OPEN). Sin tope, ambos crecen para siempre:
/// ids `h` distintos nunca se desalojan y cada conjunto
/// autenticado nuevo copia el set de grupos privados entero.
/// El presupuesto es propio del cache de grupos ([cache]
/// grupos_mb en relay.toml; RELAY_RAM_MB reparte como atajo):
/// correr con RELAY_RAM_MB=128 y =512 muestra que acota el RSS.
/// Uso: RELAY_RAM_MB=128 dart run banco/bench_cache_grupos.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/grupo_nip29.dart';
import 'package:relay_nostr/config_relay.dart';
import 'package:relay_nostr/sesion.dart';

import 'bench_sql.dart' show hexDe;

double _mb(int bytes) => bytes / (1024 * 1024);

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_cache_grupos');
  final config = ConfigRelay.actual;
  final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db', config);
  final sesion =
      Sesion(almacen, trabajadoresVerificacion: 0, config: config);
  print('grupos_mb=${config.cacheGruposMb} (estados '
      '${config.bytesGrupos * 3 ~/ 4 ~/ 1024} KiB, ocultos '
      '${config.bytesGrupos ~/ 4 ~/ 1024} KiB), '
      'RSS en reposo ${_mb(ProcessInfo.currentRss).toStringAsFixed(1)} MB');

  // A: 20.000 ids de grupo inexistentes, como los que deja un
  // cliente publicando kind 1 con tag h distinto cada vez (el
  // valor puede ocupar casi todo el mensaje de 128 KiB; acá 256
  // caracteres, conservador).
  var rss0 = ProcessInfo.currentRss;
  var sw = Stopwatch()..start();
  for (var i = 0; i < 20000; i++) {
    estadoGrupo(sesion, 'grupo-falso-$i-${'x' * 240}');
  }
  sw.stop();
  print('A estadoGrupo x20.000 ids falsos: '
      'cache=${sesion.cacheGrupos.length} entradas, '
      'RSS +${_mb(ProcessInfo.currentRss - rss0).toStringAsFixed(1)} MB, '
      '${sw.elapsedMilliseconds} ms');

  // B: 1.000 grupos privados sembrados y 1.000 conjuntos
  // autenticados distintos pidiendo gruposOcultos (cada REQ de
  // un usuario autenticado nuevo): cada entrada cacheada copia
  // el set de 1.000 ids privados.
  for (var i = 0; i < 1000; i++) {
    almacen.guardar(Evento(
      id: hexDe('grupo-$i'),
      pubkey: hexDe('admin-grupo-$i'),
      createdAt: 1700000000 + i,
      kind: 9007,
      tags: [
        ['h', 'privado-$i'],
        ['private'],
        ['hidden'],
      ],
      content: '',
      sig: hexDe('sig-grupo-$i') + hexDe('sig2-grupo-$i'),
    ));
  }
  invalidarCacheGrupo(sesion);
  rss0 = ProcessInfo.currentRss;
  sw = Stopwatch()..start();
  var ocultos = 0;
  for (var i = 0; i < 1000; i++) {
    ocultos = gruposOcultos(sesion, {hexDe('usuario-$i')}).mensajes.length;
  }
  sw.stop();
  print('B gruposOcultos x1.000 autenticados (1.000 grupos '
      'privados, ocultos=$ocultos, '
      'cache=${sesion.cacheGruposGlobal.ocultos.length} conjuntos): '
      'RSS +${_mb(ProcessInfo.currentRss - rss0).toStringAsFixed(1)} MB, '
      '${sw.elapsedMilliseconds} ms');
  await dir.delete(recursive: true);
}
