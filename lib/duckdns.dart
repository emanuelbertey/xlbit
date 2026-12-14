/// Actualizador DuckDNS: mantiene `<subdominio>.duckdns.org`
/// apuntando a la IP pública de casa, actualizando al arrancar
/// y cada N minutos (default 30, Emanuel 2026-12-14). GET a
/// duckdns.org/update con domains y token e ip vacía
/// (automática). El token es secreto: nunca va a logs ni a
/// mensajes de error. dart:io, sin dependencias nuevas.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// Hace el GET y devuelve el cuerpo; inyectable para testear
/// contra un servidor local mock sin salir a internet.
typedef PedidoHttp = Future<String> Function(Uri uri);

Future<String> _getReal(Uri uri) async {
  final cliente = HttpClient()
    ..connectionTimeout = const Duration(seconds: 10);
  try {
    final pedido = await cliente.getUrl(uri);
    final respuesta = await pedido.close();
    return await respuesta.transform(utf8.decoder).join();
  } finally {
    cliente.close(force: true);
  }
}

class ActualizadorDuckdns {
  ActualizadorDuckdns({
    required this.subdominio,
    required this.token,
    this.intervalo = const Duration(minutes: 30),
    this.base = 'https://www.duckdns.org',
    PedidoHttp? pedido,
    this.avisar,
  }) : _pedido = pedido ?? _getReal;

  final String subdominio;

  /// Secreto: no loguear jamás (ni en errores).
  final String token;
  final Duration intervalo;
  final String base;
  final PedidoHttp _pedido;
  final void Function(String mensaje)? avisar;
  Timer? _timer;

  Uri get _uri => Uri.parse('$base/update').replace(queryParameters: {
        'domains': subdominio,
        'token': token,
        'ip': '',
      });

  /// Una actualización. true si DuckDNS respondió OK.
  Future<bool> actualizar() async {
    try {
      final cuerpo = (await _pedido(_uri)).trim();
      if (cuerpo == 'OK') {
        avisar?.call('DuckDNS: $subdominio.duckdns.org '
            'actualizado a tu IP pública');
        return true;
      }
      avisar?.call('DuckDNS: rechazó la actualización de '
          '$subdominio.duckdns.org (respuesta KO: revisá '
          'subdominio y token)');
      return false;
    } catch (e) {
      // Sin el URI en el mensaje: lleva el token.
      avisar?.call('DuckDNS: no pude actualizar '
          '$subdominio.duckdns.org (error de red); reintento '
          'en el próximo ciclo');
      return false;
    }
  }

  /// Actualiza ya y repite cada [intervalo].
  void iniciar() {
    unawaited(actualizar());
    _timer?.cancel();
    _timer = Timer.periodic(intervalo, (_) => unawaited(actualizar()));
  }

  void detener() {
    _timer?.cancel();
    _timer = null;
  }
}
