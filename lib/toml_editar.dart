/// Editar claves puntuales de relay.toml conservando el resto
/// del archivo tal cual (comentarios incluidos): lo usa el
/// asistente config_cli para guardar lo respondido sin pisar
/// la configuración que ya hubiera.
library;

/// Devuelve [texto] con `clave = valorToml` dentro de
/// `[seccion]`: reemplaza la línea si la clave ya estaba en
/// esa sección, la agrega al final de la sección si no, y crea
/// la sección al final del archivo si no existía.
String fijarClaveToml(
    String texto, String seccion, String clave, String valorToml) {
  final lineas = texto.split('\n');
  var enSeccion = false;
  var finSeccion = -1;
  for (var i = 0; i < lineas.length; i++) {
    final limpia = lineas[i].trim();
    if (limpia.startsWith('[') && limpia.endsWith(']')) {
      if (enSeccion && finSeccion < 0) finSeccion = i;
      enSeccion = limpia == '[$seccion]';
      continue;
    }
    if (enSeccion && limpia.startsWith('$clave') &&
        limpia.substring(clave.length).trimLeft().startsWith('=')) {
      lineas[i] = '$clave = $valorToml';
      return lineas.join('\n');
    }
  }
  if (finSeccion < 0 && enSeccion) finSeccion = lineas.length;
  if (finSeccion >= 0) {
    lineas.insert(finSeccion, '$clave = $valorToml');
    return lineas.join('\n');
  }
  final base = texto.endsWith('\n') || texto.isEmpty ? texto : '$texto\n';
  return '$base\n[$seccion]\n$clave = $valorToml\n';
}

/// String TOML entre comillas, escapando lo mínimo.
String textoToml(String valor) =>
    '"${valor.replaceAll('\\', '\\\\').replaceAll('"', '\\"')}"';

/// Lista de strings TOML: ["a", "b"].
String listaToml(List<String> valores) =>
    '[${valores.map(textoToml).join(', ')}]';
