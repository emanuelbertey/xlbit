/// consultar en SQL debe dar exactamente lo mismo que filtrar en
/// Dart con Filtro.coincide: orden, limit por filtro y dedupe.
library;

import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/filtro.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';

String hexDe(String s) => sha256.convert(utf8.encode(s)).toString();

Evento sintetico(int i) => Evento(
      id: hexDe('ev-$i'),
      pubkey: hexDe('autor-${i % 7}'),
      createdAt: 1700000000 + (i % 50), // empates de created_at
      kind: [1, 1, 7, 2][i % 4],
      tags: [
        ['t', 'tema${i % 5}'],
        ['e', hexDe('ev-${i % 13}')],
        ['p', hexDe('autor-${(i + 1) % 7}')],
        ['d', 'doc${i % 3}'],
        ['expiration', '4102444800'],
      ],
      content: 'contenido $i',
      sig: hexDe('sig-$i') + hexDe('sig2-$i'),
    );

List<String> esperado(List<Evento> todos, List<Filtro> filtros) {
  final ordenados = [...todos]..sort((a, b) {
      final c = b.createdAt.compareTo(a.createdAt);
      return c != 0 ? c : a.id.compareTo(b.id);
    });
  final vistos = <String>{};
  final salida = <String>[];
  for (final f in filtros) {
    var tomados = 0;
    for (final e in ordenados) {
      if (f.limit != null && tomados >= f.limit!) break;
      if (!f.coincide(e)) continue;
      tomados++;
      if (vistos.add(e.id)) salida.add(e.id);
    }
  }
  final porId = {for (final e in todos) e.id: e};
  salida.sort((a, b) {
    final c = porId[b]!.createdAt.compareTo(porId[a]!.createdAt);
    return c != 0 ? c : a.compareTo(b);
  });
  return salida;
}

void main() {
  test('SQL == Dart en filtros variados', () async {
    final dir = await Directory.systemTemp.createTemp('consulta_sql');
    addTearDown(() => dir.delete(recursive: true));
    final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');
    final guardados = <Evento>[];
    for (var i = 0; i < 300; i++) {
      final e = sintetico(i);
      if (almacen.guardar(e)) guardados.add(e);
    }
    final casos = <List<Map<String, dynamic>>>[
      [{}],
      [
        {'kinds': [1], 'limit': 10}
      ],
      [
        {'authors': [hexDe('autor-3').substring(0, 8)]}
      ],
      [
        {'ids': [hexDe('ev-42').substring(0, 6), hexDe('ev-7')]}
      ],
      [
        {'since': 1700000010, 'until': 1700000020, 'kinds': [1, 7]}
      ],
      [
        {'#t': ['tema2']}
      ],
      [
        {'#e': [hexDe('ev-5')], '#p': [hexDe('autor-1')]}
      ],
      [
        {'kinds': [1], 'limit': 5},
        {'#t': ['tema1'], 'limit': 5},
      ],
      [
        {'ids': []}
      ],
      [
        {'kinds': [], 'limit': 3}
      ],
      [
        {'#t': []}
      ],
      [
        {'kinds': [1], 'limit': 0}
      ],
      [
        {'authors': ['']}
      ],
    ];
    for (final caso in casos) {
      final filtros = [for (final f in caso) Filtro(f)];
      final obtenido = [for (final e in almacen.consultar(filtros)) e.id];
      expect(obtenido, esperado(guardados, filtros), reason: '$caso');
    }
    almacen.cerrar();

    // Reapertura: migración de tags no duplica ni pierde.
    final reabierto = AlmacenSqlite.abrir('${dir.path}/relay.db');
    final filtros = [Filtro({'#t': ['tema2']})];
    expect([for (final e in reabierto.consultar(filtros)) e.id],
        esperado(guardados, filtros));
    reabierto.cerrar();
  });

  test('migración: base vieja sin event_tags hace backfill', () async {
    final dir = await Directory.systemTemp.createTemp('consulta_mig');
    addTearDown(() => dir.delete(recursive: true));
    final ruta = '${dir.path}/vieja.db';
    final db = sqlite3.open(ruta);
    db.execute('CREATE TABLE events (id TEXT PRIMARY KEY, pubkey TEXT, '
        'created_at INTEGER, kind INTEGER, tags TEXT, content TEXT, '
        'sig TEXT)');
    db.execute('CREATE INDEX idx_events_pubkey ON events(pubkey)');
    for (var i = 0; i < 5; i++) {
      final e = sintetico(i);
      db.execute('INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?)', [
        e.id,
        e.pubkey,
        e.createdAt,
        e.kind,
        jsonEncode(e.tags),
        e.content,
        e.sig,
      ]);
    }
    db.close();
    final almacen = AlmacenSqlite.abrir(ruta);
    expect(almacen.consultar([Filtro({'#t': ['tema1']})]).length, 1);
    expect(almacen.consultar([Filtro({'kinds': [1]})]).length, 3);
    almacen.cerrar();
    final reabierto = AlmacenSqlite.abrir(ruta);
    expect(reabierto.consultar([Filtro({'#t': ['tema1']})]).length, 1);
    reabierto.cerrar();
  });

  test('migración: event_tags sin created_at se completa y ordena', () async {
    final dir = await Directory.systemTemp.createTemp('consulta_mig_tag');
    addTearDown(() => dir.delete(recursive: true));
    final ruta = '${dir.path}/vieja.db';
    final db = sqlite3.open(ruta);
    // Esquema anterior a event_tags.created_at, ya en
    // user_version 2 (tags y expiración migrados).
    db.execute('CREATE TABLE events (id TEXT PRIMARY KEY, pubkey TEXT, '
        'created_at INTEGER, kind INTEGER, tags TEXT, content TEXT, '
        'sig TEXT, expiration INTEGER)');
    db.execute('CREATE TABLE event_tags (event_id TEXT NOT NULL, '
        'name TEXT NOT NULL, value TEXT NOT NULL, '
        'PRIMARY KEY (event_id, name, value))');
    db.execute('CREATE INDEX idx_event_tags_name_value '
        'ON event_tags(name, value, event_id)');
    for (var i = 0; i < 5; i++) {
      final e = sintetico(i);
      db.execute('INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, NULL)', [
        e.id,
        e.pubkey,
        e.createdAt,
        e.kind,
        jsonEncode([
          ['t', 'tema']
        ]),
        e.content,
        e.sig,
      ]);
      db.execute(
          'INSERT INTO event_tags VALUES (?, ?, ?)', [e.id, 't', 'tema']);
    }
    db.execute('PRAGMA user_version = 2');
    db.close();
    final almacen = AlmacenSqlite.abrir(ruta);
    // Orden por fecha descendente salido del índice de tags:
    // sintetico(i) tiene created_at creciente con i.
    final ids = [
      for (final e in almacen.consultar([
        Filtro({
          '#t': ['tema'],
          'limit': 3
        })
      ]))
        e.id
    ];
    expect(ids, [sintetico(4).id, sintetico(3).id, sintetico(2).id]);
    almacen.cerrar();
    final check = sqlite3.open(ruta);
    final fechas =
        check.select('SELECT created_at FROM event_tags ORDER BY created_at');
    expect([for (final f in fechas) f['created_at']],
        [for (var i = 0; i < 5; i++) sintetico(i).createdAt]);
    final indices =
        check.select("SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name = 'event_tags'");
    expect([for (final f in indices) f['name']],
        contains('idx_event_tags_name_value_created'));
    expect([for (final f in indices) f['name']],
        isNot(contains('idx_event_tags_name_value')));
    check.close();
  });
}
