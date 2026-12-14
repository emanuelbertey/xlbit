/// Certificado Let's Encrypt por desafío DNS-01 con lego
/// (cliente ACME en Go, MIT, un solo exe; va empaquetado en
/// el artifact de Windows junto a Caddy, checksum oficial
/// verificado en el workflow). Con DNS-01 la validación es
/// un registro TXT vía la API de DuckDNS: NO hace falta abrir
/// el 80 ni el 443 para validar, así que anda aunque esos
/// puertos estén en conflicto en el router. Todo corre local
/// en la máquina del dueño: el token DuckDNS va solo por
/// variable de entorno al proceso hijo (nunca en la línea de
/// comandos ni en logs) y la clave privada la genera lego
/// ahí mismo, en la carpeta de certificados junto al
/// relay.toml. Si lego no está o falla, el llamador cae al
/// ACME HTTP-01 de Caddy (que sí necesita el 80) y avisa.
library;

import 'dart:async';
import 'dart:io';

/// Ejecuta un proceso y espera su resultado; inyectable para
/// testear sin lego real.
typedef EjecutarProceso = Future<ProcessResult> Function(
    String ejecutable, List<String> args, Map<String, String> entorno);

Future<ProcessResult> _ejecutarReal(
        String ejecutable, List<String> args, Map<String, String> entorno) =>
    Process.run(ejecutable, args, environment: entorno)
        .timeout(const Duration(minutes: 3));

class CertificadoDns {
  CertificadoDns({
    required this.subdominio,
    required this.token,
    required this.directorio,
    this.email,
    EjecutarProceso? ejecutar,
    this.avisar,
    this.intervaloRenovacion = const Duration(hours: 24),
  }) : _ejecutar = ejecutar ?? _ejecutarReal;

  final String subdominio;

  /// Secreto: solo viaja en el entorno del hijo.
  final String token;

  /// Carpeta local de certificados (junto al relay.toml).
  /// lego guarda en <directorio>/certificates/<host>.crt/.key
  /// y su cuenta ACME en <directorio>/accounts/.
  final String directorio;

  /// Email de la cuenta ACME; default ndart@<host>.
  final String? email;
  final EjecutarProceso _ejecutar;
  final void Function(String mensaje)? avisar;
  final Duration intervaloRenovacion;
  Timer? _timer;

  String get host => '$subdominio.duckdns.org';
  String get rutaCertificado => '$directorio/certificates/$host.crt';
  String get rutaClave => '$directorio/certificates/$host.key';

  bool get _certificadoEnDisco =>
      File(rutaCertificado).existsSync() && File(rutaClave).existsSync();

  String get _ejecutable {
    final nombre = Platform.isWindows ? 'lego.exe' : 'lego';
    final dirExe = File(Platform.resolvedExecutable).parent;
    for (final candidato in [
      '${dirExe.path}/$nombre',
      '${dirExe.parent.path}/$nombre',
      nombre,
    ]) {
      if (File(candidato).existsSync()) return candidato;
    }
    return nombre; // PATH
  }

  /// Argumentos de lego (sin el token: eso va por entorno).
  /// `lego run` obtiene o renueva según haga falta.
  List<String> get argumentos => [
        'run',
        '--accept-tos',
        '--email',
        email ?? 'ndart@$host',
        '--dns',
        'duckdns',
        '--domains',
        host,
        '--path',
        directorio,
      ];

  String _sinToken(String texto) =>
      token.isEmpty ? texto : texto.replaceAll(token, '(token)');

  /// Corre lego una vez (obtener o renovar si toca). true si
  /// al terminar hay certificado+clave en disco. [alRenovar]
  /// se llama si el certificado cambió en esta corrida.
  Future<bool> asegurar({void Function()? alRenovar}) async {
    final antes = _certificadoEnDisco
        ? File(rutaCertificado).lastModifiedSync()
        : null;
    try {
      final resultado = await _ejecutar(_ejecutable, argumentos, {
        ...Platform.environment,
        'DUCKDNS_TOKEN': token,
      });
      if (resultado.exitCode != 0) {
        avisar?.call('Certificado DNS-01: lego falló '
            '(código ${resultado.exitCode}): '
            '${_sinToken('${resultado.stderr}'.trim())}');
        return _certificadoEnDisco;
      }
    } catch (e) {
      avisar?.call('Certificado DNS-01: no pude correr lego '
          '(${_sinToken('$e')})');
      return _certificadoEnDisco;
    }
    if (!_certificadoEnDisco) {
      avisar?.call('Certificado DNS-01: lego terminó sin dejar '
          'certificado en $directorio');
      return false;
    }
    final despues = File(rutaCertificado).lastModifiedSync();
    if (antes == null || despues.isAfter(antes)) {
      avisar?.call('Certificado DNS-01 listo para $host '
          '(validado por TXT de DuckDNS, sin abrir el 80)');
      alRenovar?.call();
    }
    return true;
  }

  /// Renovación periódica (diaria por default): lego solo
  /// renueva cuando el certificado está por vencer.
  void iniciarRenovacion({void Function()? alRenovar}) {
    _timer?.cancel();
    _timer = Timer.periodic(intervaloRenovacion, (_) {
      unawaited(asegurar(alRenovar: alRenovar));
    });
  }

  void detener() {
    _timer?.cancel();
    _timer = null;
  }
}
