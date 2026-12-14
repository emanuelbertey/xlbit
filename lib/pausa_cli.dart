/// Ventana CLI que no se cierra sola en Windows (Emanuel
/// 2026-12-14): si el ejecutable se lanza con doble clic, al
/// terminar o fallar la ventana queda abierta mostrando el
/// estado/error y esperando Enter. Solo en consola
/// interactiva: en modo servicio/headless, con --sin-pausa o
/// RELAY_SIN_PAUSA=1 no pausa (tests y systemd no se cuelgan).
library;

import 'dart:io';

/// ¿Corresponde pausar al final? Solo si hay terminal
/// interactiva de entrada y salida y nadie lo desactivó.
bool debePausar({
  required bool stdinEsTerminal,
  required bool stdoutEsTerminal,
  List<String> args = const [],
  Map<String, String> entorno = const {},
}) {
  if (!stdinEsTerminal || !stdoutEsTerminal) return false;
  if (args.contains('--sin-pausa')) return false;
  final env = entorno['RELAY_SIN_PAUSA'];
  if (env == '1' || env == 'true') return false;
  return true;
}

/// Pausa esperando Enter si [debePausar]; [leer] inyectable
/// para testear. Devuelve si pausó.
bool pausarAlFinal({
  List<String> args = const [],
  Map<String, String>? entorno,
  bool? stdinEsTerminal,
  bool? stdoutEsTerminal,
  String? Function()? leer,
  void Function(String mensaje)? escribir,
}) {
  final pausar = debePausar(
    stdinEsTerminal: stdinEsTerminal ?? stdin.hasTerminal,
    stdoutEsTerminal: stdoutEsTerminal ?? stdout.hasTerminal,
    args: args,
    entorno: entorno ?? Platform.environment,
  );
  if (!pausar) return false;
  (escribir ?? ((m) => stdout.writeln(m)))(
      '\nEnter para cerrar esta ventana...');
  (leer ?? stdin.readLineSync)();
  return true;
}
