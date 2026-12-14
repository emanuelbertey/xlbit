/// Traducción de un [Filtro] NIP-01 a WHERE de SQLite, para que el
/// filtrado lo haga el motor con índices y no Dart escaneando todo.
/// Semántica idéntica a [Filtro.coincide]: prefijos en ids/authors,
/// kinds, since/until inclusivos, tags `#x` por tabla `event_tags`.
library;

import 'busqueda.dart';
import 'filtro.dart';

class ConsultaSql {
  ConsultaSql(this.where, this.params,
      {this.relevancia,
      this.paramsRelevancia = const [],
      this.matchFts,
      this.terminos = const [],
      this.whereSinSearch = '1',
      this.paramsSinSearch = const []});

  /// Condición sin la palabra WHERE; `0` si nada puede coincidir.
  final String where;
  final List<Object?> params;

  /// NIP-50: términos de `search` ya parseados y la condición
  /// sin los LIKE de contenido, para la ventana reciente de
  /// `almacen_sqlite.dart`: traer los últimos eventos que
  /// cumplen el resto del filtro y probar los términos en Dart
  /// sobre esa ventana acotada, en vez de rankear todas las
  /// coincidencias de la base.
  final List<String> terminos;
  final String whereSinSearch;
  final List<Object?> paramsSinSearch;

  /// NIP-50: expresión de relevancia (apariciones de los términos)
  /// para ordenar resultados de búsqueda, no por fecha. null sin
  /// `search`: un término constante en el ORDER BY (`0 * 1`)
  /// impedía usar el índice (kind, created_at) para ordenar y
  /// SQLite ordenaba TODAS las filas que matcheaban con un
  /// TEMP B-TREE antes del LIMIT — medido con
  /// banco/bench_req_count.py, 60.000 kind 1: REQ limit=1
  /// 19,83 ms de SQL contra 0,01 ms ordenando solo por fecha.
  /// Solo se usa cuando no hay [matchFts] (términos cortos): con
  /// índice FTS manda `bm25(events_fts)`, que puntúa sin armar
  /// copias del contenido por fila como el `replace` de acá —
  /// con un término común (60.000 coincidencias) la expresión
  /// costaba ~180 ms por REQ en banco/bench_busqueda.py.
  final String? relevancia;
  final List<Object?> paramsRelevancia;

  /// NIP-50: expresión MATCH del índice FTS5 de trigramas para
  /// los términos de 3+ caracteres, o null si no hay ninguno.
  /// Va aparte del [where] porque cada consulta la usa distinto:
  /// `consultar` hace JOIN con events_fts para ordenar por
  /// bm25 y el resto (COUNT, registros, ocultos) la usa como
  /// prefiltro `rowid IN (SELECT ... MATCH ?)`. El LIKE del
  /// [where] verifica exacto sobre los candidatos, así la
  /// semántica es la de siempre (subcadena literal, acentos y
  /// puntuación incluidos; el trigram no excluye ningún match
  /// del LIKE). Un término de 1-2 caracteres no tiene
  /// trigramas: queda solo el LIKE, como antes.
  final String? matchFts;
}

/// Rango [prefijo, sucesor) equivalente a startsWith, usable por
/// índice. null si el prefijo vacío coincide con todo.
(String, String)? _rangoPrefijo(String prefijo) {
  if (prefijo.isEmpty) return null;
  final unidades = prefijo.codeUnits.toList();
  while (unidades.isNotEmpty && unidades.last == 0xFFFF) {
    unidades.removeLast();
  }
  if (unidades.isEmpty) return (prefijo, '\u{10FFFF}');
  unidades[unidades.length - 1]++;
  return (prefijo, String.fromCharCodes(unidades));
}

/// ids/authors a SQL. Un valor de 64 caracteres solo puede
/// coincidir por igualdad (la columna es hex64), así que va por
/// `IN` sobre la PK/índice; solo los prefijos cortos (< 64, uso
/// interno: el REQ exige hex64 exacto, limites.dart) van por
/// rango, y uno de más de 64 nunca coincide y se descarta.
/// Antes todo iba por rango OR: con 20.000 eventos sembrados un
/// REQ con 1.000 ids distintos tardaba 1.150 ms de mediana por
/// WebSocket (SQLite no fusiona 1.000 rangos OR con el ORDER BY
/// y escanea), contra 0,93 ms con un solo id; por `IN` el mismo
/// REQ baja a 11,98 ms, casi todo parsear/validar el mensaje
/// (banco/bench_filtro_duplicados.py).
void _prefijos(List<String> cond, List<Object?> params, String columna,
    List<String> valores) {
  if (valores.isEmpty) {
    cond.add('0');
    return;
  }
  if (valores.contains('')) return; // prefijo vacío: coincide todo
  final exactos = [
    for (final v in valores)
      if (v.length == 64) v,
  ];
  final partes = <String>[];
  if (exactos.isNotEmpty) {
    partes.add('$columna IN (${_marcas(exactos.length)})');
    params.addAll(exactos);
  }
  for (final p in valores) {
    if (p.length >= 64) continue;
    final rango = _rangoPrefijo(p)!;
    partes.add('($columna >= ? AND $columna < ?)');
    params.addAll([rango.$1, rango.$2]);
  }
  cond.add(partes.isEmpty ? '0' : '(${partes.join(' OR ')})');
}

String _marcas(int n) => List.filled(n, '?').join(', ');

ConsultaSql filtroASql(Filtro f) {
  final cond = <String>[];
  final params = <Object?>[];
  if (f.ids != null) _prefijos(cond, params, 'id', f.ids!);
  if (f.authors != null) _prefijos(cond, params, 'pubkey', f.authors!);
  if (f.kinds != null) {
    if (f.kinds!.isEmpty) {
      cond.add('0');
    } else {
      cond.add('kind IN (${_marcas(f.kinds!.length)})');
      params.addAll(f.kinds!);
    }
  }
  if (f.since != null) {
    cond.add('created_at >= ?');
    params.add(f.since);
  }
  if (f.until != null) {
    cond.add('created_at <= ?');
    params.add(f.until);
  }
  for (final tag in f.tagsFiltro.entries) {
    if (tag.value.isEmpty) {
      cond.add('0');
      continue;
    }
    // IN sobre el índice (name, value, event_id): SQLite entra por
    // los tags que coinciden, no escanea events probando EXISTS.
    cond.add('id IN (SELECT event_id FROM event_tags WHERE '
        'name = ? AND value IN (${_marcas(tag.value.length)}))');
    params.add(tag.key);
    params.addAll(tag.value);
  }
  // NIP-50: cada término debe estar en el contenido (AND).
  // Sin `lower(content)`: el LIKE de SQLite ya es insensible a
  // mayúsculas ASCII (el término viene en minúsculas de
  // terminosBusqueda) y lower() también solo baja ASCII, así
  // que el resultado es el mismo sin asignar una copia del
  // contenido por fila escaneada. `events.content` calificado:
  // con el JOIN a events_fts (que también tiene content) el
  // nombre pelado sería ambiguo.
  final terminos = terminosBusqueda(f.search);
  // Foto antes de agregar los LIKE: la ventana reciente prueba
  // los términos en Dart sobre esta condición sola.
  final whereSinSearch = cond.isEmpty ? '1' : cond.join(' AND ');
  final paramsSinSearch = List<Object?>.of(params);
  final indexables = [
    for (final t in terminos)
      if (t.runes.length >= 3) t,
  ];
  for (final t in terminos) {
    cond.add("events.content LIKE ? ESCAPE '\\'");
    params.add(patronLike(t));
  }
  final relevancia = terminos.isEmpty
      ? null
      : terminos
          .map((_) => '(length(events.content) - '
              'length(replace(lower(events.content), ?, \'\')))')
          .join(' + ');
  return ConsultaSql(cond.isEmpty ? '1' : cond.join(' AND '), params,
      relevancia: relevancia,
      paramsRelevancia: terminos,
      terminos: terminos,
      whereSinSearch: whereSinSearch,
      paramsSinSearch: paramsSinSearch,
      matchFts: indexables.isEmpty
          ? null
          : indexables
              .map((t) => '"${t.replaceAll('"', '""')}"')
              .join(' AND '));
}
