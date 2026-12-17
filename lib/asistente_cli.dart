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
import 'package:ndart/ndart.dart';

import 'config_casa.dart';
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
  (RelayConfig, ConfigCasa) correr(RelayConfig config, ConfigCasa casa) {
    _escribir('=== Configuración de ndart (config_cli) ===');
    _escribir('Enter deja el valor entre corchetes. '
        'Lo que respondas queda guardado en $rutaToml y no se '
        'pregunta de nuevo.');
    var subdominio = _preguntar(
        'Dirección DuckDNS (subdominio, sin .duckdns.org)',
        defecto: casa.duckdnsSubdominio);
    subdominio = _normalizarSubdominio(subdominio);
    var token = casa.duckdnsToken ?? '';
    if (subdominio.isNotEmpty) {
      _escribir('El token DuckDNS queda guardado en $rutaToml '
          '(archivo local, fuera de git). No lo compartas.');
      token = _preguntar('Token de DuckDNS',
          defecto: token.isEmpty ? null : '(ya guardado)');
      if (token == '(ya guardado)') token = casa.duckdnsToken ?? '';
    }
    final publicar = _siNo(
        '¿Publicar tu relay en otros relays (NIP-65/66)?',
        defecto: config.autoPush);
    var semillas = config.publicationRelays;
    if (publicar) {
      semillas = _preguntarSemillas(semillas);
    }
    final nueva = config.copyWith(
      autoPush: publicar,
      publicationRelays: semillas,
    );
    final nuevaCasa = casa.copiar(
      configCli: false,
      duckdnsSubdominio: subdominio.isEmpty ? null : subdominio,
      duckdnsToken: token.isEmpty ? null : token,
      upnp: subdominio.isEmpty ? casa.upnp : true,
      wssCaddy: subdominio.isEmpty ? casa.wssCaddy : true,
    );
    _guardar(nueva, nuevaCasa);
    if (nuevaCasa.duckdnsSubdominio != null) {
      // Caddyfile para wss://<subdominio>.duckdns.org con
      // certificado automático; va junto al relay.toml.
      final dir = File(rutaToml).parent.path;
      File('$dir/Caddyfile').writeAsStringSync(generarCaddyfile(
          nuevaCasa.duckdnsSubdominio!, 7777,
          puertoWss: nuevaCasa.wssPuerto));
      _escribir('Tu dirección va a ser '
          'wss://${nuevaCasa.duckdnsSubdominio}.duckdns.org'
          '${nuevaCasa.wssPuerto == 443 ? '' : ':${nuevaCasa.wssPuerto}'} '
          '(Caddy saca el certificado solo; si el 443 está en '
          'conflicto en tu router, al arrancar cae solo a '
          ':8443 y te aviso).');
    }
    _escribir('Guardado en $rutaToml. Para volver a '
        'configurar, poné config_cli = true en [cli].');
    return (nueva, nuevaCasa);
  }

  void _guardar(RelayConfig c, ConfigCasa casa) {
    final archivo = File(rutaToml);
    var texto = archivo.existsSync() ? archivo.readAsStringSync() : '';
    texto = fijarClaveToml(texto, 'cli', 'config_cli', 'false');
    if (casa.duckdnsSubdominio != null) {
      texto = fijarClaveToml(texto, 'red', 'duckdns_subdominio',
          textoToml(casa.duckdnsSubdominio!));
      texto = fijarClaveToml(
          texto, 'red', 'upnp', casa.upnp ? 'true' : 'false');
      texto = fijarClaveToml(
          texto, 'red', 'wss_caddy', casa.wssCaddy ? 'true' : 'false');
    }
    if (casa.duckdnsToken != null) {
      texto = fijarClaveToml(
          texto, 'red', 'duckdns_token', textoToml(casa.duckdnsToken!));
    }
    texto = fijarClaveToml(texto, 'publicacion', 'auto_push',
        c.autoPush ? 'true' : 'false');
    if (c.publicationRelays.isNotEmpty) {
      texto = fijarClaveToml(texto, 'publicacion', 'relays',
          listaToml(c.publicationRelays));
    }
    archivo.writeAsStringSync(texto);
  }
}
