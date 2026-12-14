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
import 'dart:io';

import 'package:port_forwarder/port_forwarder.dart';

import 'consulta_mapeo.dart';

export 'consulta_mapeo.dart' show ConsultarMapeo, MapeoPuerto;

/// Resultado de pedir un puerto al router. `conflicto` es el
/// mapeo ya existente hacia otra máquina (718): es el caso
/// que amerita caer a otro puerto (443 -> 8443).
enum ResultadoAbrirPuerto { abierto, conflicto, fallo }

/// Abre/cierra el puerto TCP del relay en el router.
abstract interface class AbridorPuerto {
  /// Intenta abrir [puerto] en el router.
  Future<ResultadoAbrirPuerto> abrir(int puerto);

  /// Cierra lo abierto por [abrir] (salida limpia).
  Future<void> cerrar();
}

/// Implementación real con `port_forwarder`: descubre el
/// gateway (UPnP, NAT-PMP o NAT-PCP, lo que soporte) y pide el
/// mapeo TCP. Todo con timeout: un router mudo no cuelga el
/// arranque.
class AbridorPuertoRouter implements AbridorPuerto {
  AbridorPuertoRouter({
    this.avisar,
    this.timeout = const Duration(seconds: 10),
    Future<Gateway?> Function()? descubrir,
    ConsultarMapeo? consultarMapeo,
    Future<Set<String>> Function()? direccionesPropias,
  })  : _descubrir = descubrir ?? Gateway.discover,
        _consultarMapeo = consultarMapeo ??
            ((p) => consultarMapeoUpnp(p,
                timeout: const Duration(seconds: 4))),
        _direccionesPropias = direccionesPropias ?? _ipsLocales;

  final void Function(String mensaje)? avisar;
  final Duration timeout;
  final Future<Gateway?> Function() _descubrir;
  final ConsultarMapeo _consultarMapeo;
  final Future<Set<String>> Function() _direccionesPropias;
  Gateway? _gateway;
  final _puertosAbiertos = <int>[];

  static Future<Set<String>> _ipsLocales() async {
    final ips = <String>{};
    for (final interfaz in await NetworkInterface.list(
        includeLoopback: false, type: InternetAddressType.IPv4)) {
      for (final direccion in interfaz.addresses) {
        ips.add(direccion.address);
      }
    }
    return ips;
  }

  @override
  Future<ResultadoAbrirPuerto> abrir(int puerto) async {
    try {
      final gateway = _gateway ?? await _descubrir().timeout(timeout);
      if (gateway == null) {
        avisar?.call('UPnP: no encontré un router compatible '
            '(UPnP/NAT-PMP/NAT-PCP); el relay anda igual, pero '
            'desde afuera puede no entrar nadie');
        return ResultadoAbrirPuerto.fallo;
      }
      _gateway = gateway;
      // Antes de pedir el mapeo, ver si el puerto ya está
      // mapeado: pedirlo igual da ConflictInMappingEntry
      // (718) sin decir de quién es. Nunca se roba un mapeo
      // ajeno.
      final existente = await _consultarMapeo(puerto)
          .timeout(timeout, onTimeout: () => null);
      if (existente != null) {
        final propias = await _direccionesPropias();
        propias.add(gateway.internalAddress.address);
        if (propias.contains(existente.ipInterna) &&
            existente.puertoInterno == puerto) {
          avisar?.call('UPnP: el puerto $puerto ya estaba abierto '
              'en el router hacia esta máquina '
              '(${existente.ipInterna}); lo dejo como está');
          return ResultadoAbrirPuerto.abierto;
        }
        avisar?.call('UPnP: el puerto $puerto ya está mapeado en '
            'el router hacia otra máquina '
            '(${existente.ipInterna}:${existente.puertoInterno}); '
            'no lo toco. Borrá ese mapeo en el router o cambiá '
            'el puerto; el relay anda igual, pero desde afuera '
            'puede no entrar nadie por ese puerto');
        return ResultadoAbrirPuerto.conflicto;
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
        return ResultadoAbrirPuerto.fallo;
      }
      _puertosAbiertos.add(puerto);
      avisar?.call('UPnP: puerto $puerto abierto en el router '
          '(${gateway.type})');
      return ResultadoAbrirPuerto.abierto;
    } catch (e) {
      final texto = '$e';
      if (texto.contains('718') ||
          texto.contains('ConflictInMappingEntry')) {
        avisar?.call('UPnP: el puerto $puerto ya está mapeado en '
            'el router hacia otra máquina (conflicto 718) y no '
            'pude ver a qué IP apunta; no lo toco. Borrá ese '
            'mapeo en el router o cambiá el puerto; el relay '
            'anda igual');
        return ResultadoAbrirPuerto.conflicto;
      } else {
        avisar?.call('UPnP: no pude abrir el puerto $puerto ($e); '
            'el relay anda igual');
      }
      return ResultadoAbrirPuerto.fallo;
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
        if (await _abridor.abrir(puerto) ==
            ResultadoAbrirPuerto.abierto) {
          _abiertos.add(puerto);
        }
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
