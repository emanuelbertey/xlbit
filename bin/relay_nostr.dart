import 'dart:io';

import 'package:relay_nostr/abrir_puerto.dart';
import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/asistente_cli.dart';
import 'package:relay_nostr/caddy.dart';
import 'package:relay_nostr/config_relay.dart';
import 'package:relay_nostr/duckdns.dart';
import 'package:relay_nostr/identidad.dart';
import 'package:relay_nostr/pausa_cli.dart';
import 'package:relay_nostr/relay.dart';
import 'package:relay_nostr/ruta_config.dart';

/// Uso: relay_nostr [puerto] [ruta_sqlite] [ruta_identidad]
///      [--sin-pausa]
///
/// Todo lo ajustable vive en relay.toml (RELAY_CONFIG,
/// ./relay.toml, junto al ejecutable o en su carpeta padre
/// —layout bin/ + raíz del zip—; ejemplo en
/// relay.ejemplo.toml). Con
/// [cli] config_cli = true, al arrancar pregunta dirección y
/// token DuckDNS y si publicar en otros relays, y lo guarda.
/// En Windows con doble clic la ventana no se cierra sola:
/// al terminar o fallar espera Enter (salvo --sin-pausa o
/// RELAY_SIN_PAUSA=1, para servicio/headless).
Future<void> main(List<String> args) async {
  final posicionales = [
    for (final a in args)
      if (!a.startsWith('--')) a,
  ];
  try {
    await _correr(posicionales);
  } catch (e) {
    stderr.writeln('error: $e');
    exitCode = 1;
  }
  pausarAlFinal(args: args);
}

Future<void> _correr(List<String> args) async {
  final puerto = args.isNotEmpty ? int.parse(args[0]) : 7777;
  final ruta = args.length > 1 ? args[1] : 'relay.db';
  final rutaIdentidad = args.length > 2 ? args[2] : 'relay_identidad.key';
  final identidad = IdentidadRelay.cargarOCrear(rutaIdentidad);
  // Una sola resolución para leer y para que el asistente
  // guarde en el mismo archivo que se leyó (doble clic en
  // bin/ndart.exe con relay.toml en la raíz del zip).
  final rutaToml = resolverRutaConfig(
    entorno: Platform.environment,
    directorioActual: Directory.current.path,
    rutaEjecutable: Platform.resolvedExecutable,
    existe: (r) => File(r).existsSync(),
  );
  // Sin archivo en ningún lado no es error: defaults sin aviso
  // (salvo RELAY_CONFIG apuntando a un archivo que no está).
  final hayToml = File(rutaToml).existsSync() ||
      (Platform.environment['RELAY_CONFIG'] ?? '').isNotEmpty;
  var (config, avisos) =
      ConfigRelay.cargar(ruta: hayToml ? rutaToml : null);
  for (final aviso in avisos) {
    stderr.writeln('aviso: $aviso');
  }
  // Asistente config_cli: pregunta y guarda en relay.toml;
  // solo con consola interactiva (sin terminal no pregunta).
  if (config.configCli && stdin.hasTerminal && stdout.hasTerminal) {
    config = AsistenteCli(rutaToml: rutaToml).correr(config);
  }
  // URL pública: la de [servidor] url, o derivada de DuckDNS
  // ws://<subdominio>.duckdns.org:<puerto> (sin TLS: algunos
  // clientes web exigen wss://).
  final urlPublica = config.urlPublica ?? config.urlDuckdns(puerto);
  if (urlPublica != null) config = config.copiar(urlPublica: urlPublica);
  final almacen = AlmacenSqlite.abrir(ruta, config);
  final relay = RelayNostr(almacen,
      identidad: identidad,
      config: config,
      urlPublica: urlPublica,
      trabajadoresVerificacion: int.tryParse(
          Platform.environment['RELAY_ISOLATES_VERIFICACION'] ?? ''),
      colaVerificacion:
          int.tryParse(Platform.environment['RELAY_COLA_VERIFICACION'] ?? '') ??
              512,
      rafagaUpgrade:
          int.tryParse(Platform.environment['RELAY_RAFAGA_UPGRADE'] ?? '') ??
              120,
      upgradePorSegundo:
          int.tryParse(Platform.environment['RELAY_UPGRADES_POR_SEGUNDO'] ?? '') ??
              20,
      topeClaimsPendientes:
          int.tryParse(Platform.environment['RELAY_MAX_CLAIMS_PENDIENTES'] ?? '') ??
              1000,
      topeRegistrosNeg:
          int.tryParse(Platform.environment['RELAY_MAX_REGISTROS_NEG'] ?? '') ??
              50000,
      intervaloPing: Duration(
          seconds: switch (int.tryParse(Platform.environment['RELAY_PING_SEGUNDOS'] ?? '')) {
        final s? when s > 0 => s,
        _ => 30,
      }),
      idleHttp: Duration(
          seconds: switch (int.tryParse(Platform.environment['RELAY_HTTP_IDLE_SEGUNDOS'] ?? '')) {
        final s? when s > 0 => s,
        _ => 15,
      }));
  await relay.escuchar(puerto: puerto, host: '0.0.0.0');
  stdout.writeln('relay_nostr escuchando ws://0.0.0.0:$puerto  sqlite=$ruta');
  if (urlPublica != null) {
    stdout.writeln('dirección pública: $urlPublica');
  }
  stdout.writeln('config: ${config.nombre} (${config.software} '
      '${config.version}), caches ${config.totalCacheMb} MB en total '
      '(verificación ${config.cacheVerificacionMb}, grupos '
      '${config.cacheGruposMb}, conteos ${config.cacheConteosMb}, '
      'preparadas ${config.cachePreparadasMb}, sqlite '
      '${config.cacheSqliteMb}), cola de salida '
      '${config.colaSalidaMb} MiB/conexión');
  stdout.writeln('verificación Schnorr: '
      '${relay.sesion.poolVerificacion.trabajadores} isolates, '
      'cola máxima ${relay.sesion.poolVerificacion.colaMax}');
  // Solo la pública; la privada jamás se imprime.
  stdout.writeln('identidad del relay: ${identidad.publica}');
  stdout.writeln('npub: ${identidad.npub}');
  stdout.writeln('publicación propia NIP-65/66: '
      '${config.autoPush ? 'ENCENDIDA (auto_push=true) hacia '
          '${config.relaysPublicacion.join(', ')}' : 'apagada '
          '(auto_push=false)'}');
  // DuckDNS: actualizar la IP ya y cada N minutos (30 default).
  ActualizadorDuckdns? duckdns;
  if (config.duckdnsSubdominio != null && config.duckdnsToken != null) {
    duckdns = ActualizadorDuckdns(
      subdominio: config.duckdnsSubdominio!,
      token: config.duckdnsToken!,
      intervalo: Duration(minutes: config.duckdnsIntervaloMinutos),
      avisar: stdout.writeln,
    )..iniciar();
  }
  // wss:// vía Caddy empaquetado: certificado automático +
  // reverse_proxy al relay. Si Caddy no está o falla, el
  // relay sigue en ws:// y avisa claro.
  ProcesoCaddy? caddy;
  var caddyAndando = false;
  if (config.wssCaddy && config.duckdnsSubdominio != null) {
    caddy = ProcesoCaddy(
      subdominio: config.duckdnsSubdominio!,
      puertoRelay: puerto,
      // Junto al relay.toml que se leyó (raíz del zip en el
      // layout bin/ + raíz), no en un cwd impredecible.
      rutaCaddyfile: '${File(rutaToml).parent.path}/Caddyfile',
      avisar: stdout.writeln,
    );
    caddyAndando = await caddy.iniciar();
  }
  // UPnP/NAT-PMP/NAT-PCP: con Caddy andando se abren 443
  // (wss) y 80 (certificado Let's Encrypt); sin Caddy, el
  // puerto del relay para ws:// directo. Si falla, avisa y
  // el relay sigue andando igual.
  final puertoRouter = PuertoRouter(
    AbridorPuertoRouter(avisar: stdout.writeln),
    activado: config.upnp,
    avisar: stdout.writeln,
  );
  await puertoRouter.iniciar(
      puertosParaAbrir(caddyAndando: caddyAndando, puertoRelay: puerto));
  stdout.writeln('Ctrl+C para detener.');
  await ProcessSignal.sigint.watch().first;
  duckdns?.detener();
  await puertoRouter.detener();
  await caddy?.detener();
  await relay.detener();
  almacen.cerrar();
}
