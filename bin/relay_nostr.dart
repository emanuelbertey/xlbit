import 'dart:io';

import 'package:ndart/ndart.dart';
import 'package:relay_nostr/abrir_puerto.dart';
import 'package:relay_nostr/asistente_cli.dart';
import 'package:relay_nostr/caddy.dart';
import 'package:relay_nostr/certificado_dns.dart';
import 'package:relay_nostr/config_casa.dart';
import 'package:relay_nostr/duckdns.dart';
import 'package:relay_nostr/pausa_cli.dart';
import 'package:relay_nostr/puerto_wss.dart';
import 'package:relay_nostr/vigilante_red.dart';

/// Uso: relay_nostr [puerto] [ruta_sqlite] [ruta_identidad]
///      [--sin-pausa] [--migrate-plaintext-database]
///
/// Todo lo ajustable vive en relay.toml (RELAY_CONFIG,
/// ./relay.toml, junto al ejecutable o en su carpeta padre
/// —layout bin/ + raíz del zip—; ejemplo en
/// relay.ejemplo.toml). Con
/// [cli] config_cli = true, al arrancar pregunta dirección y
/// token DuckDNS y si publicar en otros relays, y lo guarda.
/// Con [database] encryption = "chacha20" la base se cifra
/// (ChaCha20) y la contraseña se pide por consola al
/// arrancar, sin eco y dos veces si la base es nueva o
/// todavía está plana (se migra sola en el lugar); si la
/// variable de key_env (NDART_DB_KEY) está en el entorno,
/// se usa esa y no se pregunta. La contraseña nunca va en
/// el TOML. Sin cifrado no se pide nada.
/// En Windows con doble clic la ventana no se cierra sola:
/// al terminar o fallar espera Enter (salvo --sin-pausa o
/// RELAY_SIN_PAUSA=1, para servicio/headless).
Future<void> main(List<String> args) async {
  final posicionales = [
    for (final a in args)
      if (!a.startsWith('--')) a,
  ];
  try {
    await _correr(posicionales,
        migrarBasePlana: args.contains('--migrate-plaintext-database') ||
            args.contains('--migrar-base-plana'));
  } catch (e) {
    stderr.writeln('error: $e');
    exitCode = 1;
  }
  pausarAlFinal(args: args);
}

Future<void> _correr(List<String> args,
    {bool migrarBasePlana = false}) async {
  final puerto = args.isNotEmpty ? int.parse(args[0]) : 7777;
  final ruta = args.length > 1 ? args[1] : 'relay.db';
  final rutaIdentidad = args.length > 2 ? args[2] : 'relay_identidad.key';
  final identidad = RelayIdentity.loadOrCreate(rutaIdentidad);
  // Una sola resolución para leer y para que el asistente
  // guarde en el mismo archivo que se leyó (doble clic en
  // bin/ndart.exe con relay.toml en la raíz del zip).
  final rutaToml = resolveConfigPath(
    environment: Platform.environment,
    currentDirectory: Directory.current.path,
    executablePath: Platform.resolvedExecutable,
    exists: (r) => File(r).existsSync(),
  );
  // Sin archivo en ningún lado no es error: defaults sin aviso
  // (salvo RELAY_CONFIG apuntando a un archivo que no está).
  final hayToml = File(rutaToml).existsSync() ||
      (Platform.environment['RELAY_CONFIG'] ?? '').isNotEmpty;
  var (config, avisos) =
      RelayConfig.load(path: hayToml ? rutaToml : null);
  var casa = ConfigCasa.cargar(hayToml ? rutaToml : null);
  for (final aviso in avisos) {
    stderr.writeln('aviso: $aviso');
  }
  // Asistente config_cli: pregunta y guarda en relay.toml;
  // solo con consola interactiva (sin terminal no pregunta).
  if (casa.configCli && stdin.hasTerminal && stdout.hasTerminal) {
    (config, casa) = AsistenteCli(rutaToml: rutaToml).correr(config, casa);
  }
  // Puerto wss efectivo ANTES de fijar la URL pública: si el
  // 443 está mapeado a otra máquina en el router, se cae a
  // 8443 y la dirección anunciada lleva :8443.
  final abridor = AbridorPuertoRouter(avisar: stdout.writeln);
  if (casa.upnp && casa.wssCaddy && casa.duckdnsSubdominio != null) {
    final efectivo = await elegirPuertoWss(
      configurado: casa.wssPuerto,
      abrir: abridor.abrir,
      avisar: stdout.writeln,
    );
    if (efectivo != casa.wssPuerto) {
      casa = casa.copiar(wssPuerto: efectivo);
    }
  }
  // URL pública efectiva: la de [servidor] url si es otra
  // dirección, o la derivada de DuckDNS con el puerto wss
  // real (si cayó a 8443, lleva :8443 también en el log y
  // en el anuncio 65/66, que lee config.publicUrl).
  final publicUrl = casa.urlPublicaEfectiva(config, puerto);
  if (publicUrl != null) config = config.copyWith(publicUrl: publicUrl);
  // [database] encryption = "chacha20": la contraseña sale
  // de la variable de entorno de key_env si está, si no se
  // pide por consola (sin eco, dos veces si la base es
  // nueva o todavía está plana). Una base plana existente
  // se migra sola en el lugar, conservando los eventos.
  // Nunca va en el TOML. Sin cifrado no se pide nada y la
  // base abre como siempre.
  final migrar = migrarBasePlana || isPlaintextDatabaseFile(ruta);
  final contrasena = databasePassphrase(
    config: config,
    databaseExists: databaseFileExists(ruta),
    migratePlaintext: migrar,
    promptLabel: 'Contraseña de la base de datos: ',
    confirmLabel: 'Repetí la contraseña de la base de datos: ',
  );
  final almacen = contrasena != null
      ? SqliteStore.openEncrypted(ruta, DatabaseEncryption(contrasena),
          config: config, migratePlaintextDatabase: migrar)
      : SqliteStore.open(ruta, config);
  final relay = RelayNostr(almacen,
      identity: identidad,
      config: config,
      publicUrl: publicUrl,
      verificationWorkers: int.tryParse(
          Platform.environment['RELAY_ISOLATES_VERIFICACION'] ?? ''),
      verificationQueueCap:
          int.tryParse(Platform.environment['RELAY_COLA_VERIFICACION'] ?? '') ??
              512,
      upgradeBurst:
          int.tryParse(Platform.environment['RELAY_RAFAGA_UPGRADE'] ?? '') ??
              120,
      upgradesPerSecond:
          int.tryParse(Platform.environment['RELAY_UPGRADES_POR_SEGUNDO'] ?? '') ??
              20,
      pendingClaimsCap:
          int.tryParse(Platform.environment['RELAY_MAX_CLAIMS_PENDIENTES'] ?? '') ??
              1000,
      negRecordsCap:
          int.tryParse(Platform.environment['RELAY_MAX_REGISTROS_NEG'] ?? '') ??
              50000,
      pingInterval: Duration(
          seconds: switch (int.tryParse(Platform.environment['RELAY_PING_SEGUNDOS'] ?? '')) {
        final s? when s > 0 => s,
        _ => 30,
      }),
      idleHttp: Duration(
          seconds: switch (int.tryParse(Platform.environment['RELAY_HTTP_IDLE_SEGUNDOS'] ?? '')) {
        final s? when s > 0 => s,
        _ => 15,
      }));
  await relay.listen(port: puerto, host: '0.0.0.0');
  stdout.writeln('relay_nostr escuchando ws://0.0.0.0:$puerto  sqlite=$ruta'
      '${contrasena != null ? ' (cifrada ChaCha20)' : ''}');
  if (publicUrl != null) {
    stdout.writeln('dirección pública: $publicUrl');
  }
  stdout.writeln('config: ${config.name} (${config.software} '
      '${config.version}), caches ${config.totalCacheMb} MB en total '
      '(verificación ${config.verificationCacheMb}, grupos '
      '${config.groupsCacheMb}, conteos ${config.countsCacheMb}, '
      'preparadas ${config.preparedCacheMb}, sqlite '
      '${config.sqliteCacheMb}), cola de salida '
      '${config.outputQueueMb} MiB/conexión');
  stdout.writeln('verificación Schnorr: '
      '${relay.session.verificationPool.workers} isolates, '
      'cola máxima ${relay.session.verificationPool.queueCap}');
  // Solo la pública; la privada jamás se imprime.
  stdout.writeln('identidad del relay: ${identidad.publicKey}');
  stdout.writeln('npub: ${identidad.npub}');
  stdout.writeln('publicación propia NIP-65/66: '
      '${config.autoPush ? 'ENCENDIDA (auto_push=true) hacia '
          '${config.publicationRelays.join(', ')}' : 'apagada '
          '(auto_push=false)'}');
  // DuckDNS: actualizar la IP ya y cada N minutos (30 default).
  ActualizadorDuckdns? duckdns;
  if (casa.duckdnsSubdominio != null && casa.duckdnsToken != null) {
    duckdns = ActualizadorDuckdns(
      subdominio: casa.duckdnsSubdominio!,
      token: casa.duckdnsToken!,
      intervalo: Duration(minutes: casa.duckdnsIntervaloMinutos),
      avisar: stdout.writeln,
    )..iniciar();
  }
  // Certificado por DNS-01 con lego (TXT vía DuckDNS): no
  // necesita abrir 80/443 para validar. Si lego no está o
  // falla, Caddy cae a su ACME HTTP-01 (necesita el 80).
  CertificadoDns? certificado;
  var certificadoListo = false;
  if (casa.wssCaddy &&
      casa.certificadoDns01 &&
      casa.duckdnsSubdominio != null &&
      casa.duckdnsToken != null) {
    certificado = CertificadoDns(
      subdominio: casa.duckdnsSubdominio!,
      token: casa.duckdnsToken!,
      directorio: '${File(rutaToml).parent.path}/certificados',
      email: casa.acmeEmail,
      avisar: stdout.writeln,
    );
    certificadoListo = await certificado.asegurar();
    if (!certificadoListo) {
      stdout.writeln('Certificado DNS-01 no listo: Caddy va a '
          'intentar su ACME HTTP-01, que necesita el puerto '
          '80 abierto en el router');
    }
  }
  // wss:// vía Caddy empaquetado + reverse_proxy al relay.
  // Con certificado de lego va tls manual; si Caddy no está
  // o falla, el relay sigue en ws:// y avisa claro.
  ProcesoCaddy? caddy;
  var caddyAndando = false;
  if (casa.wssCaddy && casa.duckdnsSubdominio != null) {
    caddy = ProcesoCaddy(
      subdominio: casa.duckdnsSubdominio!,
      puertoRelay: puerto,
      puertoWss: casa.wssPuerto,
      rutaCertificado: certificadoListo ? certificado!.rutaCertificado : null,
      rutaClave: certificadoListo ? certificado!.rutaClave : null,
      // Junto al relay.toml que se leyó (raíz del zip en el
      // layout bin/ + raíz), no en un cwd impredecible.
      rutaCaddyfile: '${File(rutaToml).parent.path}/Caddyfile',
      avisar: stdout.writeln,
    );
    caddyAndando = await caddy.iniciar();
  }
  // Renovación diaria del certificado; al renovar, Caddy
  // reinicia para tomar el nuevo.
  certificado?.iniciarRenovacion(alRenovar: () {
    final c = caddy;
    if (c != null && c.andando) {
      c.reiniciar().ignore();
    }
  });
  // UPnP: con Caddy andando, el puerto wss (ya pedido arriba
  // con caída a 8443 si había conflicto; re-pedirlo es
  // idempotente) y el 80 solo si el certificado es HTTP-01
  // (con DNS-01 no hace falta); sin Caddy, el puerto del
  // relay para ws://. Solo esos puertos se tocan.
  final puertoRouter = PuertoRouter(
    abridor,
    activado: casa.upnp,
    avisar: stdout.writeln,
  );
  await puertoRouter.iniciar(puertosParaAbrir(
      caddyAndando: caddyAndando,
      puertoRelay: puerto,
      puertoWss: casa.wssPuerto,
      certificadoDns01: certificadoListo));
  // Vigilante de red: si el router se apaga y vuelve, o se
  // pierde y recupera el wifi, re-pide el mapeo UPnP solo
  // (y refresca DuckDNS, que la IP pública pudo cambiar),
  // sin reiniciar el relay. Chequeo de IP local cada 15 s y
  // refresco del mapeo cada 5 min por si el router reinició
  // con la misma IP y perdió el mapeo.
  VigilanteRed? vigilante;
  if (casa.upnp) {
    vigilante = VigilanteRed(
      avisar: stdout.writeln,
      reabrir: (motivo) async {
        if (motivo != MotivoReapertura.refresco) {
          duckdns?.actualizar().ignore();
        }
        return puertoRouter.reabrir();
      },
    );
    await vigilante.iniciar();
  }
  stdout.writeln('Ctrl+C para detener.');
  // Consola interactiva en stdin (help, ip_list, nip_list,
  // stats, npub_stats, ban_list, ban, unban): datos de la
  // sesión en memoria, sin guardar en disco. Solo con
  // terminal real.
  final consola =
      stdin.hasTerminal ? attachRelayConsole(relay.session) : null;
  if (consola != null) {
    stdout.writeln('consola: escribí help para ver los comandos');
  }
  await ProcessSignal.sigint.watch().first;
  await consola?.cancel();
  vigilante?.detener();
  duckdns?.detener();
  certificado?.detener();
  await puertoRouter.detener();
  await abridor.cerrar();
  await caddy?.detener();
  await relay.stop();
  almacen.close();
}
