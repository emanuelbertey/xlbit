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

/// Resultado de re-pedir todos los mapeos (vigilante de red):
/// `fallo` amerita reintento con espera (router arrancando),
/// `conflicto` no: el puerto es de otra máquina y no se toca
/// hasta el próximo refresco o cambio de red.
enum ResultadoReapertura { ok, conflicto, fallo }

/// Abre/cierra el puerto TCP del relay en el router.
abstract interface class AbridorPuerto {
  /// Intenta abrir [puerto] en el router.
  Future<ResultadoAbrirPuerto> abrir(int puerto);

  /// Olvida el gateway descubierto: tras un reinicio del
  /// router o un cambio de IP local, el cacheado puede
  /// apuntar a la dirección vieja. El próximo [abrir]
  /// re-descubre.
  void olvidarDescubrimiento();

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

  /// Último estado avisado por puerto (Emanuel 2026-12-17:
  /// el refresco cada 5 min no debe llenar la consola). Se
  /// avisa solo cuando el estado cambia: al inicio una vez
  /// (ya estaba abierto / se abrió / conflicto / fallo) y
  /// después solo si pasa algo nuevo (se perdió y se
  /// reabrió, apareció un conflicto, se resolvió). En
  /// estado estable, silencio. La clave 0 es el aviso
  /// genérico de «sin router compatible».
  final _ultimoEstadoAvisado = <int, String>{};

  void _avisarSiCambio(int puerto, String estado, String mensaje) {
    if (_ultimoEstadoAvisado[puerto] == estado) return;
    _ultimoEstadoAvisado[puerto] = estado;
    avisar?.call(mensaje);
  }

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
        _avisarSiCambio(
            0,
            'sin-router',
            'UPnP: no encontré un router compatible '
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
          _avisarSiCambio(
              puerto,
              'ya-abierto:${existente.ipInterna}',
              'UPnP: el puerto $puerto ya estaba abierto '
                  'en el router hacia esta máquina '
                  '(${existente.ipInterna}); lo dejo como está');
          return ResultadoAbrirPuerto.abierto;
        }
        _avisarSiCambio(
            puerto,
            'conflicto:${existente.ipInterna}:'
            '${existente.puertoInterno}',
            'UPnP: el puerto $puerto ya está mapeado en '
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
        _avisarSiCambio(puerto, 'rechazado',
            'UPnP: el router rechazó abrir el puerto '
            '$puerto; el relay anda igual');
        return ResultadoAbrirPuerto.fallo;
      }
      if (!_puertosAbiertos.contains(puerto)) {
        _puertosAbiertos.add(puerto);
      }
      // Si el estado anterior era otro (ya estaba abierto y
      // se perdió, había conflicto/fallo), esto es una
      // reapertura real y se avisa; si ya veníamos en
      // «abierto», el refresco queda en silencio.
      final reabierto = _ultimoEstadoAvisado[puerto] != null &&
          _ultimoEstadoAvisado[puerto] != 'abierto';
      _avisarSiCambio(
          puerto,
          'abierto',
          reabierto
              ? 'UPnP: puerto $puerto reabierto en el router '
                  '(${gateway.type})'
              : 'UPnP: puerto $puerto abierto en el router '
                  '(${gateway.type})');
      return ResultadoAbrirPuerto.abierto;
    } catch (e) {
      final texto = '$e';
      if (texto.contains('718') ||
          texto.contains('ConflictInMappingEntry')) {
        _avisarSiCambio(
            puerto,
            'conflicto-718',
            'UPnP: el puerto $puerto ya está mapeado en '
                'el router hacia otra máquina (conflicto 718) y no '
                'pude ver a qué IP apunta; no lo toco. Borrá ese '
                'mapeo en el router o cambiá el puerto; el relay '
                'anda igual');
        return ResultadoAbrirPuerto.conflicto;
      } else {
        _avisarSiCambio(puerto, 'fallo:$texto',
            'UPnP: no pude abrir el puerto $puerto ($e); '
            'el relay anda igual');
      }
      return ResultadoAbrirPuerto.fallo;
    }
  }

  @override
  void olvidarDescubrimiento() {
    _gateway = null;
  }

  @override
  Future<void> cerrar() async {
    final gateway = _gateway;
    final puertos = [..._puertosAbiertos];
    _gateway = null;
    _puertosAbiertos.clear();
    _ultimoEstadoAvisado.clear();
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

/// Coordinador chico: abre al arrancar si está activado,
/// re-pide los mismos puertos cuando el vigilante de red lo
/// pide (reconexión, cambio de IP, refresco) y cierra al
/// salir; un fallo jamás tumba el relay.
class PuertoRouter {
  PuertoRouter(this._abridor, {required this.activado, this.avisar});

  final AbridorPuerto _abridor;
  final bool activado;
  final void Function(String mensaje)? avisar;
  final _abiertos = <int>[];
  List<int> _deseados = const [];

  /// Errores inesperados ya avisados, para no repetir el
  /// mismo en cada refresco (Emanuel 2026-12-17).
  final _erroresAvisados = <String>{};

  /// Abre cada puerto de [puertos] (p. ej. 8443 para Caddy
  /// wss, o el del relay para ws:// directo) y los recuerda
  /// para re-pedirlos si la red vuelve. Solo esos puertos:
  /// ningún otro mapeo del router se toca.
  Future<void> iniciar(List<int> puertos) async {
    if (!activado) return;
    _deseados = List.of(puertos);
    await _abrirTodos();
  }

  /// Re-pide los puertos de [iniciar] re-descubriendo el
  /// gateway (el router pudo reiniciar o cambiar la IP).
  /// Idempotente: si el mapeo sigue siendo nuestro, queda
  /// como está; si se perdió, se vuelve a abrir; si pasó a
  /// otra máquina, conflicto y no se toca.
  Future<ResultadoReapertura> reabrir() async {
    if (!activado || _deseados.isEmpty) return ResultadoReapertura.ok;
    _abridor.olvidarDescubrimiento();
    return _abrirTodos();
  }

  Future<ResultadoReapertura> _abrirTodos() async {
    var resultado = ResultadoReapertura.ok;
    for (final puerto in _deseados) {
      try {
        switch (await _abridor.abrir(puerto)) {
          case ResultadoAbrirPuerto.abierto:
            if (!_abiertos.contains(puerto)) _abiertos.add(puerto);
          case ResultadoAbrirPuerto.conflicto:
            if (resultado == ResultadoReapertura.ok) {
              resultado = ResultadoReapertura.conflicto;
            }
          case ResultadoAbrirPuerto.fallo:
            resultado = ResultadoReapertura.fallo;
        }
      } catch (e) {
        if (_erroresAvisados.add('$puerto:$e')) {
          avisar?.call('UPnP: error inesperado abriendo el puerto '
              '$puerto ($e); el relay anda igual');
        }
        resultado = ResultadoReapertura.fallo;
      }
    }
    return resultado;
  }

  Future<void> detener() async {
    _deseados = const [];
    if (_abiertos.isEmpty) return;
    _abiertos.clear();
    try {
      await _abridor.cerrar();
    } catch (_) {}
  }
}
