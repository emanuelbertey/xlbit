/// Abrir el puerto del relay en el router de casa con
/// UPnP/NAT-PMP/NAT-PCP (paquete `port_forwarder`, MIT), para
/// correr ndart en una laptop sin tocar el router a mano
/// (Emanuel 2026-12-14). Tras una interfaz propia para testear
/// con mock sin router real. Si el router no soporta o falla,
/// avisa claro y el relay sigue andando igual: nunca crash.
/// Ojo: si el proveedor tiene CGNAT, abrir el puerto de casa
/// no alcanza para que entre gente de afuera.
library;

import 'dart:async';

import 'package:port_forwarder/port_forwarder.dart';

/// Abre/cierra el puerto TCP del relay en el router.
abstract interface class AbridorPuerto {
  /// Intenta abrir [puerto]; true si quedó abierto.
  Future<bool> abrir(int puerto);

  /// Cierra lo abierto por [abrir] (salida limpia).
  Future<void> cerrar();
}

/// Implementación real con `port_forwarder`: descubre el
/// gateway (UPnP, NAT-PMP o NAT-PCP, lo que soporte) y pide el
/// mapeo TCP. Todo con timeout: un router mudo no cuelga el
/// arranque.
class AbridorPuertoRouter implements AbridorPuerto {
  AbridorPuertoRouter({this.avisar, this.timeout = const Duration(seconds: 10)});

  final void Function(String mensaje)? avisar;
  final Duration timeout;
  Gateway? _gateway;
  final _puertosAbiertos = <int>[];

  @override
  Future<bool> abrir(int puerto) async {
    try {
      final gateway = await Gateway.discover().timeout(timeout);
      if (gateway == null) {
        avisar?.call('UPnP: no encontré un router compatible '
            '(UPnP/NAT-PMP/NAT-PCP); el relay anda igual, pero '
            'desde afuera puede no entrar nadie');
        return false;
      }
      final ok = await gateway
          .openPort(
              protocol: PortType.tcp,
              externalPort: puerto,
              internalPort: puerto,
              portDescription: 'ndart relay Nostr')
          .timeout(timeout);
      if (!ok) {
        avisar?.call('UPnP: el router rechazó abrir el puerto '
            '$puerto; el relay anda igual');
        return false;
      }
      _gateway = gateway;
      _puertosAbiertos.add(puerto);
      avisar?.call('UPnP: puerto $puerto abierto en el router '
          '(${gateway.type})');
      return true;
    } catch (e) {
      avisar?.call('UPnP: no pude abrir el puerto $puerto ($e); '
          'el relay anda igual');
      return false;
    }
  }

  @override
  Future<void> cerrar() async {
    final gateway = _gateway;
    final puertos = [..._puertosAbiertos];
    _gateway = null;
    _puertosAbiertos.clear();
    if (gateway == null) return;
    for (final puerto in puertos) {
      try {
        await gateway
            .closePort(protocol: PortType.tcp, externalPort: puerto)
            .timeout(timeout);
      } catch (_) {
        // Salida limpia: si el router no responde, no importa.
      }
    }
  }
}

/// Coordinador chico: abre al arrancar si está activado y
/// cierra al salir; un fallo jamás tumba el relay.
class PuertoRouter {
  PuertoRouter(this._abridor, {required this.activado, this.avisar});

  final AbridorPuerto _abridor;
  final bool activado;
  final void Function(String mensaje)? avisar;
  final _abiertos = <int>[];

  /// Abre cada puerto de [puertos] (p. ej. 443+80 para Caddy
  /// wss, o el del relay para ws:// directo).
  Future<void> iniciar(List<int> puertos) async {
    if (!activado) return;
    for (final puerto in puertos) {
      try {
        if (await _abridor.abrir(puerto)) _abiertos.add(puerto);
      } catch (e) {
        avisar?.call('UPnP: error inesperado abriendo el puerto '
            '$puerto ($e); el relay anda igual');
      }
    }
  }

  Future<void> detener() async {
    if (_abiertos.isEmpty) return;
    _abiertos.clear();
    try {
      await _abridor.cerrar();
    } catch (_) {}
  }
}
