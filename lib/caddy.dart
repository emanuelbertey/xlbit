/// wss:// vía Caddy empaquetado (Emanuel 2026-12-14: "no
/// tengo wss, solo http/ws"). Caddy (Apache-2.0) va junto al
/// exe en el artifact de Windows, saca el certificado Let's
/// Encrypt solo y hace reverse_proxy al relay local: la
/// dirección pública pasa a wss://<subdominio>.duckdns.org.
/// Si Caddy no está o falla, el relay sigue en ws:// y avisa
/// claro. Puertos en el router: 443 (wss) y 80 (desafío
/// Let's Encrypt); el puerto del relay solo si Caddy no anda
/// (fallback ws:// directo).
library;

import 'dart:async';
import 'dart:io';

/// Caddyfile para el subdominio DuckDNS: TLS automático de
/// Caddy + reverse proxy WebSocket al relay local.
String generarCaddyfile(String subdominio, int puertoRelay) =>
    '$subdominio.duckdns.org {\n'
    '\treverse_proxy localhost:$puertoRelay\n'
    '}\n';

/// Puertos a abrir en el router según haya Caddy andando.
List<int> puertosParaAbrir({
  required bool caddyAndando,
  required int puertoRelay,
}) =>
    caddyAndando ? const [443, 80] : [puertoRelay];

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
    this.rutaCaddyfile = 'Caddyfile',
    LanzarProceso? lanzar,
    this.avisar,
  }) : _lanzar = lanzar ?? Process.start;

  final String subdominio;
  final int puertoRelay;
  final String rutaCaddyfile;
  final LanzarProceso _lanzar;
  final void Function(String mensaje)? avisar;
  Process? _proceso;

  bool get andando => _proceso != null;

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
          .writeAsString(generarCaddyfile(subdominio, puertoRelay));
      final proceso =
          await _lanzar(_ejecutable, ['run', '--config', rutaCaddyfile]);
      _proceso = proceso;
      proceso.stdout.listen((_) {});
      proceso.stderr.listen((_) {});
      unawaited(proceso.exitCode.then((codigo) {
        if (_proceso == proceso) {
          _proceso = null;
          avisar?.call('Caddy se detuvo (código $codigo): la '
              'dirección wss://$subdominio.duckdns.org deja de '
              'andar; el relay sigue en ws://');
        }
      }));
      // Darle un instante a fallar de entrada (p. ej. puerto
      // 443 ocupado) antes de darlo por andando.
      await Future<void>.delayed(const Duration(milliseconds: 300));
      if (_proceso == null) return false;
      avisar?.call('Caddy andando: wss://$subdominio.duckdns.org '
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
}
