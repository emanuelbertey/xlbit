/// Config de la capa de casa de xlbit: secciones [cli] y
/// [red] del relay.toml (asistente config_cli, DuckDNS,
/// Caddy, lego, UPnP). El motor es ndart: su ConfigRelay lee
/// [server]/[cache]/[limits]/[publication] del mismo archivo
/// (alias en español aceptados). Esta clase solo lee lo de
/// la casa, con el parser TOML de ndart.
library;

import 'dart:io';

import 'package:ndart/ndart.dart';

class ConfigCasa {
  const ConfigCasa({
    this.configCli = false,
    this.upnp = false,
    this.duckdnsSubdominio,
    this.duckdnsToken,
    this.duckdnsIntervaloMinutos = 30,
    this.wssCaddy = false,
    this.wssPuerto = 443,
    this.certificadoDns01 = true,
    this.acmeEmail,
  });

  /// [cli] config_cli: al arrancar, el asistente pregunta
  /// dirección y token DuckDNS y si publicar (auto_push).
  final bool configCli;

  /// [red] upnp: abrir puertos en el router al arrancar.
  final bool upnp;

  /// [red] duckdns_subdominio / duckdns_token. El token es
  /// secreto: queda en relay.toml local, jamás a logs ni git.
  final String? duckdnsSubdominio;
  final String? duckdnsToken;
  final int duckdnsIntervaloMinutos;

  /// [red] wss_caddy / wss_puerto: wss:// vía Caddy.
  final bool wssCaddy;
  final int wssPuerto;

  /// [red] certificado_dns01: certificado por DNS-01 con
  /// lego + token DuckDNS, sin abrir el 80.
  final bool certificadoDns01;

  /// [red] acme_email; null = ndart@<host>.
  final String? acmeEmail;

  ConfigCasa copiar({
    bool? configCli,
    bool? upnp,
    String? duckdnsSubdominio,
    String? duckdnsToken,
    int? duckdnsIntervaloMinutos,
    bool? wssCaddy,
    int? wssPuerto,
    bool? certificadoDns01,
    String? acmeEmail,
  }) =>
      ConfigCasa(
        configCli: configCli ?? this.configCli,
        upnp: upnp ?? this.upnp,
        duckdnsSubdominio: duckdnsSubdominio ?? this.duckdnsSubdominio,
        duckdnsToken: duckdnsToken ?? this.duckdnsToken,
        duckdnsIntervaloMinutos:
            duckdnsIntervaloMinutos ?? this.duckdnsIntervaloMinutos,
        wssCaddy: wssCaddy ?? this.wssCaddy,
        wssPuerto: wssPuerto ?? this.wssPuerto,
        certificadoDns01: certificadoDns01 ?? this.certificadoDns01,
        acmeEmail: acmeEmail ?? this.acmeEmail,
      );

  /// Lee [cli] y [red] del relay.toml en [ruta]; sin archivo
  /// o sin secciones, defaults. Claves desconocidas se
  /// ignoran acá (el motor avisa las suyas).
  static ConfigCasa cargar(String? ruta) {
    if (ruta == null) return const ConfigCasa();
    final archivo = File(ruta);
    if (!archivo.existsSync()) return const ConfigCasa();
    final tabla = parsearToml(archivo.readAsStringSync());
    Object? v(String seccion, String clave) => tabla[seccion]?[clave];
    bool boolDe(String s, String c, bool defecto) {
      final x = v(s, c);
      return x is bool ? x : defecto;
    }

    int intDe(String s, String c, int defecto) {
      final x = v(s, c);
      return x is int ? x : defecto;
    }

    String? textoDe(String s, String c) {
      final x = v(s, c);
      return x is String && x.trim().isNotEmpty ? x.trim() : null;
    }

    return ConfigCasa(
      configCli: boolDe('cli', 'config_cli', false),
      upnp: boolDe('red', 'upnp', false),
      duckdnsSubdominio: textoDe('red', 'duckdns_subdominio'),
      duckdnsToken: textoDe('red', 'duckdns_token'),
      duckdnsIntervaloMinutos: intDe('red', 'duckdns_intervalo_minutos', 30),
      wssCaddy: boolDe('red', 'wss_caddy', false),
      wssPuerto: switch (intDe('red', 'wss_puerto', 443)) {
        final p when p >= 1 && p <= 65535 => p,
        _ => 443,
      },
      certificadoDns01: boolDe('red', 'certificado_dns01', true),
      acmeEmail: textoDe('red', 'acme_email'),
    );
  }

  /// URL derivada de DuckDNS: wss://<sub>.duckdns.org[:puerto]
  /// con Caddy, o ws://...:<puerto> sin TLS.
  String? urlDuckdns(int puerto) => duckdnsSubdominio == null
      ? null
      : wssCaddy
          ? 'wss://$duckdnsSubdominio.duckdns.org'
              '${wssPuerto == 443 ? '' : ':$wssPuerto'}'
          : 'ws://$duckdnsSubdominio.duckdns.org:$puerto';

  /// URL pública efectiva: la explícita de [server] url manda,
  /// salvo que sea la DuckDNS derivada sin el puerto efectivo
  /// (quedó guardada sin :8443 de antes de la caída): esa se
  /// corrige a la derivada.
  String? urlPublicaEfectiva(ConfigRelay motor, int puerto) {
    final derivada = urlDuckdns(puerto);
    final explicita = motor.urlPublica?.trim();
    if (explicita == null || explicita.isEmpty) return derivada;
    if (derivada == null || !wssCaddy || wssPuerto == 443) {
      return explicita;
    }
    final uri = Uri.tryParse(explicita);
    final esDuckdnsSinPuerto = uri != null &&
        uri.scheme == 'wss' &&
        uri.host == '$duckdnsSubdominio.duckdns.org' &&
        (!uri.hasPort || uri.port == 443) &&
        (uri.path.isEmpty || uri.path == '/');
    return esDuckdnsSinPuerto ? derivada : explicita;
  }
}
