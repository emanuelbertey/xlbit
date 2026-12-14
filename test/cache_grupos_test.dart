/// Topes LRU de los caches de grupos (banco/bench_cache_grupos.dart):
/// ids `h` falsos y conjuntos autenticados nuevos no pueden hacer
/// crecer la memoria sin límite, y desalojar no rompe el estado
/// real: el grupo privado se reconstruye de SQLite al volver.
import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/grupo_nip29.dart';
import 'package:relay_nostr/sesion.dart';
import 'package:test/test.dart';

String hexDe(String semilla) => semilla.codeUnits
    .fold(0, (a, b) => a * 31 + b)
    .toRadixString(16)
    .padLeft(64, '0')
    .substring(0, 64);

void main() {
  test('cacheGrupos y gruposOcultos quedan acotados y coherentes', () async {
    final dir = await Directory.systemTemp.createTemp('cache_grupos');
    addTearDown(() => dir.delete(recursive: true));
    final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');
    final sesion = Sesion(almacen, trabajadoresVerificacion: 0);
    final admin = hexDe('admin');
    almacen.guardar(Evento(
      id: hexDe('crear-grupo'),
      pubkey: admin,
      createdAt: 1700000000,
      kind: 9007,
      tags: const [
        ['h', 'club'],
        ['private'],
        ['hidden'],
      ],
      content: '',
      sig: hexDe('sig') + hexDe('sig2'),
    ));
    expect(estadoGrupo(sesion, 'club')?.privado, isTrue);
    expect(gruposOcultos(sesion, const {}).mensajes, {'club'});

    // Inundación de ids falsos (tag h de cualquier EVENT) y de
    // conjuntos autenticados (cada REQ de un usuario nuevo).
    for (var i = 0; i < maxCacheGrupos + 500; i++) {
      expect(estadoGrupo(sesion, 'falso-$i'), isNull);
    }
    expect(sesion.cacheGrupos.length, lessThanOrEqualTo(maxCacheGrupos));
    for (var i = 0; i < maxCacheOcultos + 50; i++) {
      expect(gruposOcultos(sesion, {hexDe('usuario-$i')}).mensajes, {'club'});
    }

    // Tras el desalojo, el grupo real se reconstruye igual y el
    // miembro sigue viendo lo que el anónimo no.
    final club = estadoGrupo(sesion, 'club');
    expect(club?.privado, isTrue);
    expect(club?.miembros, contains(admin));
    expect(gruposOcultos(sesion, {admin}).mensajes, isEmpty);
    expect(gruposOcultos(sesion, const {}).mensajes, {'club'});
  });
}
