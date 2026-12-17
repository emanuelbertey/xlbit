/// wss:// vía Caddy empaquetado (Emanuel 2026-12-14: "no
/// tengo wss, solo http/ws"). Caddy (Apache-2.0) va junto al
/// exe en el artifact de Windows, saca el certificado Let's
/// Encrypt solo y hace reverse_proxy al relay local: la
/// dirección pública pasa a wss://<subdominio>.duckdns.org.
/// Si Caddy no está o falla, el relay sigue en ws:// y avisa
/// claro. Puertos en el router: el wss ([red] wss_puerto,
/// default 443; si está en conflicto se cae a 8443, ver
/// puerto_wss.dart) y 80 (desafío HTTP-01 de Let's Encrypt;
/// el DNS-01 con DuckDNS pediría un plugin que el binario
/// oficial no trae); el puerto del relay solo si Caddy no
/// anda (fallback ws:// directo).
library;

import 'dart:async';
import 'dart:io';

/// Caddyfile para el subdominio DuckDNS + reverse proxy
/// WebSocket al relay local. Dos modos:
/// - Con [rutaCertificado]/[rutaClave] (lego DNS-01): tls
///   manual + auto_https off, Caddy no intenta su propio
///   ACME y no hace falta abrir el 80.
/// - Sin certificado: TLS automático de Caddy (HTTP-01,
///   necesita el 80 abierto).
/// Con puerto wss distinto de 443 va https_port en el
/// bloque global y la dirección pública lleva :<puerto>.
/// El header_up fija X-Forwarded-For a la IP real que vio
/// Caddy, pisando cualquier cadena que mande el cliente:
/// ndart la lee (solo desde loopback) para que el tope de
/// conexiones por IP sea por visitante y no compartido
/// entre todos detrás del proxy (429 al visitante 101,
/// medido 2026-12-17).
String generarCaddyfile(String subdominio, int puertoRelay,
    {int puertoWss = 443, String? rutaCertificado, String? rutaClave}) {
  final manual = rutaCertificado != null && rutaClave != null;
  final globales = [
    if (puertoWss != 443) '\thttps_port $puertoWss',
    if (manual) '\tauto_https off',
  ];
  String ruta(String r) => '"${r.replaceAll('\\', '/')}"';
  return '${globales.isEmpty ? '' : '{\n${globales.join('\n')}\n}\n\n'}'
      '${manual ? 'https://' : ''}$subdominio.duckdns.org'
      '${manual && puertoWss != 443 ? ':$puertoWss' : ''} {\n'
      '${manual ? '\ttls ${ruta(rutaCertificado)} ${ruta(rutaClave)}\n' : ''}'
      '\treverse_proxy localhost:$puertoRelay {\n'
      '\t\theader_up X-Forwarded-For {http.request.remote.host}\n'
      '\t}\n'
      '}\n';
}

/// Puertos a abrir en el router según haya Caddy andando:
/// wss + 80 (solo si el certificado es HTTP-01 de Caddy;
/// con DNS-01 el 80 no hace falta), o el del relay para
/// ws:// directo.
List<int> puertosParaAbrir({
  required bool caddyAndando,
  required int puertoRelay,
  int puertoWss = 443,
  bool certificadoDns01 = false,
}) =>
    caddyAndando
        ? [puertoWss, if (!certificadoDns01) 80]
        : [puertoRelay];

/// Lanza un proceso; inyectable para testear sin Caddy real.
typedef LanzarProceso = Future<Process> Function(
    String ejecutable, List<String> args);

/// Busca caddy(.exe) junto al ejecutable, en su carpeta padre
/// (layout bin/ + raíz del zip Windows), en el cwd o en el
/// PATH, y lo corre con el Caddyfile generado.
class ProcesoCaddy {
  ProcesoCaddy({
    required this.subdominio,
    required this.puertoRelay,
    this.puertoWss = 443,
    this.rutaCertificado,
    this.rutaClave,
    this.rutaCaddyfile = 'Caddyfile',
    LanzarProceso? lanzar,
    this.avisar,
  }) : _lanzar = lanzar ?? Process.start;

  final String subdominio;
  final int puertoRelay;

  /// Puerto wss efectivo (443 o el alternativo 8443).
  final int puertoWss;

  /// Certificado/clave de lego (DNS-01); null = ACME de Caddy.
  final String? rutaCertificado;
  final String? rutaClave;
  final String rutaCaddyfile;
  final LanzarProceso _lanzar;
  final void Function(String mensaje)? avisar;
  Process? _proceso;

  bool get andando => _proceso != null;

  /// Dirección wss pública, con puerto solo si no es 443.
  String get direccionWss => 'wss://$subdominio.duckdns.org'
      '${puertoWss == 443 ? '' : ':$puertoWss'}';

  String get _ejecutable {
    final nombre = Platform.isWindows ? 'caddy.exe' : 'caddy';
    final dirExe = File(Platform.resolvedExecutable).parent;
    for (final candidato in [
      '${dirExe.path}/$nombre',
      // Raíz del zip cuando el exe está en bin/.
      '${dirExe.parent.path}/$nombre',
      nombre, // cwd
    ]) {
      if (File(candidato).existsSync()) return candidato;
    }
    return nombre; // PATH
  }

  /// Genera el Caddyfile y arranca Caddy. true si quedó
  /// andando; si no está o falla, avisa y devuelve false (el
  /// relay sigue en ws://).
  Future<bool> iniciar() async {
    try {
      await File(rutaCaddyfile)
          .writeAsString(generarCaddyfile(subdominio, puertoRelay,
              puertoWss: puertoWss,
              rutaCertificado: rutaCertificado,
              rutaClave: rutaClave));
      final proceso =
          await _lanzar(_ejecutable, ['run', '--config', rutaCaddyfile]);
      _proceso = proceso;
      proceso.stdout.listen((_) {});
      proceso.stderr.listen((_) {});
      unawaited(proceso.exitCode.then((codigo) {
        if (_proceso == proceso) {
          _proceso = null;
          avisar?.call('Caddy se detuvo (código $codigo): la '
              'dirección $direccionWss deja de andar; el relay '
              'sigue en ws://');
        }
      }));
      // Darle un instante a fallar de entrada (p. ej. puerto
      // wss ocupado en esta máquina) antes de darlo por andando.
      await Future<void>.delayed(const Duration(milliseconds: 300));
      if (_proceso == null) return false;
      avisar?.call('Caddy andando: $direccionWss '
          '(certificado automático, proxy a localhost:'
          '$puertoRelay)');
      return true;
    } catch (e) {
      _proceso = null;
      avisar?.call('Caddy no está o no arrancó: el relay sigue '
          'en ws://$subdominio.duckdns.org:$puertoRelay '
          '(sin wss)');
      return false;
    }
  }

  Future<void> detener() async {
    final proceso = _proceso;
    _proceso = null;
    proceso?.kill();
  }

  /// Reinicia para tomar un certificado renovado por lego.
  Future<bool> reiniciar() async {
    await detener();
    return iniciar();
  }
}
