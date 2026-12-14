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
    subdominio = subdominio.replaceAll('.duckdns.org', '').trim();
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
      final crudo = _preguntar(
          'Relays semilla separados por coma (wss://...)',
          defecto: semillas.isEmpty ? null : semillas.join(','));
      semillas = [
        for (final r in crudo.split(','))
          if (r.trim().isNotEmpty) r.trim(),
      ];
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
      File('$dir/Caddyfile').writeAsStringSync(
          generarCaddyfile(nueva.duckdnsSubdominio!, 7777));
      _escribir('Tu dirección va a ser '
          'wss://${nueva.duckdnsSubdominio}.duckdns.org '
          '(Caddy saca el certificado solo; si Caddy no está, '
          'queda ws:// y te aviso al arrancar).');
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
