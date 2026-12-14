/// Elección de la letra de tag que maneja una consulta con
/// varias letras (`#t` + `#p`): se camina el índice
/// (name, value, created_at DESC, event_id) de la letra más
/// rara y las demás se prueban por PK, en vez de
/// materializar los ids de cada letra con `IN (SELECT ...)`
/// y ordenar antes del LIMIT — con 60.000 eventos sembrados,
/// `#t [tema] + #p [autor]` (30.000 contra 30 menciones)
/// tardaba ~98-101 ms por WebSocket y `#t + #s` denso
/// 333 ms, contra 3,5 ms de `#t` solo
/// (banco/bench_tag_letras.py). Manejar desde la letra común
/// probando la rara sería peor que materializar si la
/// intersección es rala (caminar 30.000 filas probando PK),
/// así que la rareza se mide, no se adivina por la letra:
/// conteo por el índice acotado a [topeConteoTag] filas
/// (~0,6 ms una letra común; una rara cuenta exacto en
/// menos, y el tope distingue una letra de 3.000
/// coincidencias —`#p` x100 autores— de una de 30.000). Con
/// todas comunes el conteo empata en el tope y maneja la
/// primera: si la intersección es densa el LIMIT corta
/// enseguida y si es disjunta se camina una letra entera
/// probando la otra por PK.
library;

import 'consulta_sql.dart';
import 'sqlite_preparadas.dart';

/// Tope del conteo de rareza por letra: alcanza para
/// distinguir una letra rara de una común sin caminarla
/// entera; el conteo de la siguiente letra se acota además
/// a lo que ya se sabe de la mejor (si la mejor tiene 30,
/// contar la otra hasta 31 basta para descartarla).
const topeConteoTag = 8193;

/// La letra conductora entre [letras] (todas con valores):
/// la de menor conteo acotado, entre las que pueden manejar
/// por ramas ([maxValoresTagRamas] valores como mucho; una
/// letra con cientos de valores queda como EXISTS probada
/// por PK). null si ninguna puede manejar y toca el `where`
/// de siempre. Con una sola letra no se cuenta nada: es la
/// conductora, como antes de existir este archivo.
(String, List<String>)? letraConductora(
    SentenciasPreparadas preparadas, List<(String, List<String>)> letras) {
  final candidatas = [
    for (final letra in letras)
      if (letra.$2.length <= maxValoresTagRamas) letra,
  ];
  if (candidatas.isEmpty) return null;
  if (letras.length == 1) return candidatas.single;
  (String, List<String>)? mejor;
  var mejorConteo = topeConteoTag;
  for (final letra in candidatas) {
    // Contar hasta mejorConteo: si llega al tope no es más
    // rara que la mejor conocida y no hace falta el total.
    final conteo = preparadas.selectPreparada(
        'SELECT count(*) AS c FROM (SELECT 1 FROM event_tags '
        'WHERE name = ? AND value IN '
        '(${List.filled(letra.$2.length, '?').join(', ')}) '
        'LIMIT $mejorConteo)',
        [letra.$1, ...letra.$2]).first['c'] as int;
    if (mejor == null || conteo < mejorConteo) {
      mejor = letra;
      mejorConteo = conteo;
      if (conteo == 0) break; // nada puede ser más raro
    }
  }
  return mejor;
}

/// Cómo se prueban las letras que no manejan, sin
/// materializar sus ids: una de un solo valor va como JOIN
/// contra la PK (event_id, name, value) de event_tags —a lo
/// sumo una fila por evento, no duplica— y una de varios
/// valores como EXISTS por la misma PK (un JOIN
/// multiplicaría el evento si trae dos valores aceptados y
/// se comería el LIMIT). Devuelve los JOIN para el FROM
/// (con sus parámetros, que en el SQL van antes que los del
/// WHERE) y la condición EXISTS para el WHERE (con los
/// suyos). El EXISTS referencia `event_tags.event_id` y no
/// `events.id`: así el planificador prueba la otra letra
/// antes de buscar el evento y solo lo busca si cumple —
/// en el peor caso (dos letras comunes disjuntas) caminar
/// la conductora probando la otra bajó de ~459 a ~392 ms de
/// SQL con 120.000 eventos, y el JOIN de un valor con el
/// orden fijado por CROSS JOIN en consultas_sqlite.dart a
/// ~238 ms, contra ~392 materializando ambas letras.
({
  String joins,
  List<Object?> paramsJoins,
  String donde,
  List<Object?> paramsDonde
}) pruebanOtrasLetras(
    List<(String, List<String>)> letras, (String, List<String>) conductora) {
  final joins = StringBuffer();
  final paramsJoins = <Object?>[];
  final cond = <String>[];
  final paramsDonde = <Object?>[];
  var n = 0;
  for (final letra in letras) {
    if (identical(letra, conductora)) continue;
    if (letra.$2.length == 1) {
      joins.write(' CROSS JOIN event_tags otra$n '
          'ON otra$n.event_id = event_tags.event_id '
          'AND otra$n.name = ? AND otra$n.value = ?');
      paramsJoins.addAll([letra.$1, letra.$2.single]);
      n++;
    } else {
      cond.add('EXISTS (SELECT 1 FROM event_tags otra '
          'WHERE otra.event_id = event_tags.event_id '
          'AND otra.name = ? AND otra.value IN '
          '(${List.filled(letra.$2.length, '?').join(', ')}))');
      paramsDonde.add(letra.$1);
      paramsDonde.addAll(letra.$2);
    }
  }
  return (
    joins: joins.toString(),
    paramsJoins: paramsJoins,
    donde: cond.isEmpty ? '1' : cond.join(' AND '),
    paramsDonde: paramsDonde,
  );
}
