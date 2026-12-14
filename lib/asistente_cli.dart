/// Asistente de arranque config_cli (Emanuel 2026-12-14): con
/// `[cli] config_cli = true` en relay.toml, al arrancar
/// pregunta por consola la dirección DuckDNS, el token y si
/// activa publicar en otros relays (auto_push NIP-65/66, con
/// sus relays semilla). Lo respondido se guarda en relay.toml
/// y config_cli queda en false: no pregunta de nuevo. El token
/// DuckDNS es secreto: queda en el archivo (fuera de git, ver
/// .gitignore) y jamás se imprime en logs.
library;

import 'dart:io';

import 'caddy.dart';
import 'config_relay.dart';
import 'toml_editar.dart';

/// Pregunta por consola; inyectable para testear sin terminal.
typedef LeerLinea = String? Function(String pregunta);

class AsistenteCli {
  AsistenteCli({
    required this.rutaToml,
    LeerLinea? leer,
    void Function(String mensaje)? escribir,
  })  : _leer = leer ?? _leerConsola,
        _escribir = escribir ?? ((m) => stdout.writeln(m));

  final String rutaToml;
  final LeerLinea _leer;
  final void Function(String mensaje) _escribir;

  static String? _leerConsola(String pregunta) {
    stdout.write(pregunta);
    return stdin.readLineSync();
  }

  String _preguntar(String pregunta, {String? defecto}) {
    final respuesta = _leer(defecto == null
            ? '$pregunta: '
            : '$pregunta [$defecto]: ')
        ?.trim();
    if (respuesta == null || respuesta.isEmpty) return defecto ?? '';
    return respuesta;
  }

  bool _siNo(String pregunta, {bool defecto = false}) {
    final r = _preguntar('$pregunta (s/n)',
            defecto: defecto ? 's' : 'n')
        .toLowerCase();
    return r == 's' || r == 'si' || r == 'sí' || r == 'y' || r == 'yes';
  }

  /// Una semilla válida es URL ws:// o wss:// con host.
  static bool _esSemillaValida(String r) {
    final uri = Uri.tryParse(r);
    return uri != null &&
        (uri.scheme == 'ws' || uri.scheme == 'wss') &&
        uri.host.isNotEmpty &&
        !r.contains(' ');
  }

  /// Pregunta los relays semilla validando cada uno: una
  /// entrada que no es URL ws(s) (p. ej. responder "s" de
  /// nuevo) no se guarda: avisa y vuelve a preguntar. Enter
  /// deja el valor entre corchetes.
  List<String> _preguntarSemillas(List<String> defecto) {
    final sanas = [
      for (final r in defecto)
        if (_esSemillaValida(r)) r,
    ];
    while (true) {
      final crudo = _leer('Relays semilla separados por coma '
              '(wss://...)${sanas.isEmpty ? '' : ' [${sanas.join(',')}]'}: ')
          ?.trim();
      if (crudo == null || crudo.isEmpty) return sanas;
      final pedidas = [
        for (final r in crudo.split(','))
          if (r.trim().isNotEmpty) r.trim(),
      ];
      final invalidas = [
        for (final r in pedidas)
          if (!_esSemillaValida(r)) r,
      ];
      if (invalidas.isEmpty && pedidas.isNotEmpty) {
        return pedidas.toSet().toList();
      }
      _escribir('Eso no es una URL de relay válida: '
          '${invalidas.join(', ')} (tiene que empezar con '
          'ws:// o wss://, p. ej. wss://relay.ejemplo.com). '
          'Probá de nuevo, o Enter para dejar el valor entre '
          'corchetes.');
    }
  }

  /// Acepta el subdominio solo o el dominio completo
  /// (con o sin https:// y barra final) y guarda solo el
  /// subdominio.
  static String _normalizarSubdominio(String crudo) {
    var s = crudo.trim().toLowerCase();
    s = s.replaceFirst(RegExp(r'^https?://'), '');
    s = s.split('/').first;
    if (s.endsWith('.duckdns.org')) {
      s = s.substring(0, s.length - '.duckdns.org'.length);
    }
    return s.trim();
  }

  /// Corre el asistente sobre [config] y devuelve la config
  /// nueva, ya guardada en relay.toml con config_cli=false.
  ConfigRelay correr(ConfigRelay config) {
    _escribir('=== Configuración de ndart (config_cli) ===');
    _escribir('Enter deja el valor entre corchetes. '
        'Lo que respondas queda guardado en $rutaToml y no se '
        'pregunta de nuevo.');
    var subdominio = _preguntar(
        'Dirección DuckDNS (subdominio, sin .duckdns.org)',
        defecto: config.duckdnsSubdominio);
    subdominio = _normalizarSubdominio(subdominio);
    var token = config.duckdnsToken ?? '';
    if (subdominio.isNotEmpty) {
      _escribir('El token DuckDNS queda guardado en $rutaToml '
          '(archivo local, fuera de git). No lo compartas.');
      token = _preguntar('Token de DuckDNS',
          defecto: token.isEmpty ? null : '(ya guardado)');
      if (token == '(ya guardado)') token = config.duckdnsToken ?? '';
    }
    final publicar = _siNo(
        '¿Publicar tu relay en otros relays (NIP-65/66)?',
        defecto: config.autoPush);
    var semillas = config.relaysPublicacion;
    if (publicar) {
      semillas = _preguntarSemillas(semillas);
    }
    final nueva = config.copiar(
      configCli: false,
      duckdnsSubdominio: subdominio.isEmpty ? null : subdominio,
      duckdnsToken: token.isEmpty ? null : token,
      autoPush: publicar,
      relaysPublicacion: semillas,
      upnp: subdominio.isEmpty ? config.upnp : true,
      wssCaddy: subdominio.isEmpty ? config.wssCaddy : true,
    );
    _guardar(nueva);
    if (nueva.duckdnsSubdominio != null) {
      // Caddyfile para wss://<subdominio>.duckdns.org con
      // certificado automático; va junto al relay.toml.
      final dir = File(rutaToml).parent.path;
      File('$dir/Caddyfile').writeAsStringSync(generarCaddyfile(
          nueva.duckdnsSubdominio!, 7777,
          puertoWss: nueva.wssPuerto));
      _escribir('Tu dirección va a ser '
          'wss://${nueva.duckdnsSubdominio}.duckdns.org'
          '${nueva.wssPuerto == 443 ? '' : ':${nueva.wssPuerto}'} '
          '(Caddy saca el certificado solo; si el 443 está en '
          'conflicto en tu router, al arrancar cae solo a '
          ':8443 y te aviso).');
    }
    _escribir('Guardado en $rutaToml. Para volver a '
        'configurar, poné config_cli = true en [cli].');
    return nueva;
  }

  void _guardar(ConfigRelay c) {
    final archivo = File(rutaToml);
    var texto = archivo.existsSync() ? archivo.readAsStringSync() : '';
    texto = fijarClaveToml(texto, 'cli', 'config_cli', 'false');
    if (c.duckdnsSubdominio != null) {
      texto = fijarClaveToml(texto, 'red', 'duckdns_subdominio',
          textoToml(c.duckdnsSubdominio!));
      texto = fijarClaveToml(
          texto, 'red', 'upnp', c.upnp ? 'true' : 'false');
      texto = fijarClaveToml(
          texto, 'red', 'wss_caddy', c.wssCaddy ? 'true' : 'false');
    }
    if (c.duckdnsToken != null) {
      texto = fijarClaveToml(
          texto, 'red', 'duckdns_token', textoToml(c.duckdnsToken!));
    }
    texto = fijarClaveToml(texto, 'publicacion', 'auto_push',
        c.autoPush ? 'true' : 'false');
    if (c.relaysPublicacion.isNotEmpty) {
      texto = fijarClaveToml(texto, 'publicacion', 'relays',
          listaToml(c.relaysPublicacion));
    }
    archivo.writeAsStringSync(texto);
  }
}
