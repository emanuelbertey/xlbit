/// Bench del portón NIP-29 en difusión en vivo: `_difundir`
/// llamaba `puedeLeerGrupo` por cada cliente conectado, y cada
/// llamada re-escaneaba los tags del evento (`_tag1` armaba la
/// lista de tags de esa letra) y tocaba el LRU de estado de
/// grupo. O sea O(clientes × tags) en el hilo principal por
/// evento, aunque el evento no sea de grupo: un kind 1 con
/// 2.000 tags (el tope) y 100 clientes pagaba 200.000 escaneos
/// de tag para concluir "no hay h". El portón se resuelve una
/// vez por evento (`portonGrupo`) y por cliente queda solo
/// probar membresía del conjunto autenticado.
/// Uso: dart run banco/bench_porton_grupo.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/grupo_nip29.dart';
import 'package:relay_nostr/sesion.dart';

import 'bench_sql.dart' show hexDe;

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_porton');
  final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');
  final sesion = Sesion(almacen, trabajadoresVerificacion: 0);

  // Grupo privado con un miembro, para el escenario restringido.
  almacen.guardar(Evento(
    id: hexDe('crea-privado'),
    pubkey: hexDe('admin'),
    createdAt: 1700000000,
    kind: 9007,
    tags: [
      ['h', 'privado'],
      ['private'],
    ],
    content: '',
    sig: hexDe('sig-a') + hexDe('sig-b'),
  ));

  // 100 clientes: uno autenticado como miembro, el resto anónimo
  // o autenticado como tercero.
  final clientes = <Set<String>>[
    {hexDe('admin')},
    for (var i = 1; i < 100; i++) i.isEven ? <String>{} : {hexDe('tercero-$i')},
  ];

  List<List<String>> tagsMuchos({String? h}) => [
        for (var i = 0; i < 1999; i++) ['t', 'tema$i'],
        if (h != null) ['h', h],
      ];

  Evento evento(String id, List<List<String>> tags) => Evento(
        id: hexDe(id),
        pubkey: hexDe('autor'),
        createdAt: 1700000001,
        kind: 1,
        tags: tags,
        content: 'nota',
        sig: hexDe('sig-c') + hexDe('sig-d'),
      );

  final escenarios = <String, Evento>{
    'sin h, 1999 tags': evento('sin-h', tagsMuchos()),
    'h abierto al final, 2000 tags':
        evento('h-abierto', tagsMuchos(h: 'abierto')),
    'h privado al final, 2000 tags':
        evento('h-privado', tagsMuchos(h: 'privado')),
    'h privado, pocos tags': evento('h-privado-corto', [
      ['h', 'privado'],
      ['t', 'tema'],
    ]),
  };

  const eventos = 1000;
  for (final escenario in escenarios.entries) {
    final e = escenario.value;
    // Patrón viejo: puedeLeerGrupo por cliente y evento.
    var permitidosViejo = 0;
    void patronViejo() {
      for (var i = 0; i < eventos; i++) {
        for (final aut in clientes) {
          if (puedeLeerGrupo(sesion, e, aut)) permitidosViejo++;
        }
      }
    }

    patronViejo(); // calentar JIT + cache de grupo
    permitidosViejo = 0;
    var sw = Stopwatch()..start();
    patronViejo();
    sw.stop();
    final usViejo = sw.elapsedMicroseconds / eventos;

    // Patrón nuevo: portón una vez por evento, membresía por cliente.
    var permitidosNuevo = 0;
    void patronNuevo() {
      for (var i = 0; i < eventos; i++) {
        final porton = portonGrupo(sesion, e);
        for (final aut in clientes) {
          if (porton(aut)) permitidosNuevo++;
        }
      }
    }

    patronNuevo();
    permitidosNuevo = 0;
    sw = Stopwatch()..start();
    patronNuevo();
    sw.stop();
    final usNuevo = sw.elapsedMicroseconds / eventos;
    if (permitidosNuevo != permitidosViejo) {
      throw StateError('${escenario.key}: permitidos viejo=$permitidosViejo '
          'nuevo=$permitidosNuevo');
    }
    print('${escenario.key}: viejo ${usViejo.toStringAsFixed(1)} -> '
        'nuevo ${usNuevo.toStringAsFixed(1)} µs/evento '
        '(100 clientes, permitidos=$permitidosNuevo)');
  }

  almacen.cerrar();
  await dir.delete(recursive: true);
}
