/// Vigilante de red para el mapeo UPnP (Emanuel 2026-12-14:
/// el router se apaga y al encender no trae el mapeo abierto;
/// al reconectar el wifi hay que volver a pedirlo sin
/// reiniciar el relay).
///
/// Dart puro no tiene API portable de "cambió la red", así
/// que se chequean las IP locales IPv4 cada pocos segundos
/// (NetworkInterface.list, liviano, sin salir a internet):
/// - había red y se quedó sin ninguna IP: se perdió el
///   wifi/red, se espera sin pedir nada.
/// - volvió una IP (reconexión) o cambió la IP local: se
///   re-pide el mapeo UPnP en el acto.
/// - nada cambió: igual se refresca el mapeo cada tanto,
///   porque el router puede reiniciar y perder el mapeo
///   conservando la misma IP (el pedido es idempotente: si
///   el mapeo sigue siendo nuestro no se toca, y si pasó a
///   otra máquina hay conflicto y no se roba).
/// - si el re-pedido falla (router todavía arrancando), se
///   reintenta con espera, nunca en bucle apretado. Un
///   conflicto con otra máquina no se reintenta hasta el
///   próximo refresco o cambio de red.
library;

import 'dart:async';
import 'dart:io';

import 'abrir_puerto.dart' show ResultadoReapertura;

/// Por qué se re-pide el mapeo.
enum MotivoReapertura { reconexion, cambioIp, refresco, reintento }

/// IP locales IPv4 actuales; conjunto vacío = sin red.
/// Inyectable para testear con fakes, sin red real.
typedef ConsultarIpsLocales = Future<Set<String>> Function();

/// IP locales IPv4 reales, sin loopback.
Future<Set<String>> ipsLocalesReales() async {
  final ips = <String>{};
  for (final interfaz in await NetworkInterface.list(
      includeLoopback: false, type: InternetAddressType.IPv4)) {
    for (final direccion in interfaz.addresses) {
      ips.add(direccion.address);
    }
  }
  return ips;
}

bool _mismasIps(Set<String> a, Set<String> b) =>
    a.length == b.length && a.containsAll(b);

/// Vigila la red y re-pide el mapeo UPnP cuando hace falta.
/// El trabajo de abrir lo hace [reabrir] (PuertoRouter); acá
/// solo se decide cuándo, sin pisarse ni entrar en bucle.
class VigilanteRed {
  VigilanteRed({
    required this.reabrir,
    ConsultarIpsLocales? consultarIps,
    this.intervaloChequeo = const Duration(seconds: 15),
    this.intervaloRefresco = const Duration(minutes: 5),
    this.intervaloReintento = const Duration(minutes: 1),
    this.avisar,
    DateTime Function()? reloj,
  })  : _consultarIps = consultarIps ?? ipsLocalesReales,
        _reloj = reloj ?? DateTime.now;

  /// Re-pide el mapeo de los puertos configurados.
  final Future<ResultadoReapertura> Function(MotivoReapertura motivo) reabrir;

  /// Cada cuánto se miran las IP locales.
  final Duration intervaloChequeo;

  /// Refresco del mapeo aunque nada cambie (router
  /// reiniciado con la misma IP, lease vencido).
  final Duration intervaloRefresco;

  /// Espera mínima entre reintentos si el re-pedido falló.
  final Duration intervaloReintento;
  final void Function(String mensaje)? avisar;
  final ConsultarIpsLocales _consultarIps;
  final DateTime Function() _reloj;

  Timer? _timer;
  Set<String>? _ips;
  DateTime? _ultimoPedido;
  bool _reintentoPendiente = false;
  bool _chequeando = false;

  /// Toma la foto inicial de la red y empieza a vigilar. El
  /// mapeo inicial ya lo pidió el arranque; el primer
  /// refresco corre un [intervaloRefresco] después.
  Future<void> iniciar() async {
    _ultimoPedido = _reloj();
    try {
      _ips = await _consultarIps();
    } catch (_) {
      _ips = null;
    }
    _timer?.cancel();
    _timer = Timer.periodic(intervaloChequeo, (_) => unawaited(chequear()));
  }

  void detener() {
    _timer?.cancel();
    _timer = null;
  }

  /// Un chequeo. Público para testear sin timers reales.
  Future<void> chequear() async {
    if (_chequeando) return;
    _chequeando = true;
    try {
      final Set<String> ips;
      try {
        ips = await _consultarIps();
      } catch (_) {
        // No se pudo mirar: no inventar un cambio de red.
        return;
      }
      final antes = _ips;
      _ips = ips;
      if (ips.isEmpty) {
        if (antes != null && antes.isNotEmpty) {
          avisar?.call('Red: se perdió la conexión (sin wifi/red); '
              'cuando vuelva re-pido el mapeo UPnP solo');
        }
        return;
      }
      final ahora = _reloj();
      final desdeUltimo = _ultimoPedido == null
          ? intervaloRefresco
          : ahora.difference(_ultimoPedido!);
      final MotivoReapertura? motivo;
      if (antes == null || antes.isEmpty) {
        motivo = MotivoReapertura.reconexion;
      } else if (!_mismasIps(antes, ips)) {
        motivo = MotivoReapertura.cambioIp;
      } else if (_reintentoPendiente && desdeUltimo >= intervaloReintento) {
        motivo = MotivoReapertura.reintento;
      } else if (desdeUltimo >= intervaloRefresco) {
        motivo = MotivoReapertura.refresco;
      } else {
        motivo = null;
      }
      if (motivo == null) return;
      if (motivo == MotivoReapertura.reconexion) {
        avisar?.call('Red: volvió la conexión; re-pido el '
            'mapeo UPnP al router');
      } else if (motivo == MotivoReapertura.cambioIp) {
        avisar?.call('Red: cambió la IP local '
            '(${antes!.join(', ')} -> ${ips.join(', ')}); '
            're-pido el mapeo UPnP al router');
      }
      _ultimoPedido = ahora;
      final resultado = await reabrir(motivo);
      // Fallo (router arrancando, sin respuesta): reintentar
      // con espera. Conflicto con otra máquina: no insistir
      // hasta el próximo refresco o cambio de red.
      _reintentoPendiente = resultado == ResultadoReapertura.fallo;
    } finally {
      _chequeando = false;
    }
  }
}
