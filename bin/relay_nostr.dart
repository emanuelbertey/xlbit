import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/identidad.dart';
import 'package:relay_nostr/config_relay.dart';
import 'package:relay_nostr/relay.dart';

/// Uso: dart run bin/relay_nostr.dart [puerto] [ruta_sqlite] [ruta_identidad]
Future<void> main(List<String> args) async {
  final puerto = args.isNotEmpty ? int.parse(args[0]) : 7777;
  final ruta = args.length > 1 ? args[1] : 'relay.db';
  final rutaIdentidad = args.length > 2 ? args[2] : 'relay_identidad.key';
  final identidad = IdentidadRelay.cargarOCrear(rutaIdentidad);
  // Todo lo ajustable vive en relay.toml (RELAY_CONFIG o
  // ./relay.toml; ejemplo en relay.ejemplo.toml): identidad
  // NIP-11, MB por cache, límites y espera de reconexión. El
  // entorno pisa al archivo; inválido no rompe: aviso y defaults.
  final (config, avisos) = ConfigRelay.cargar();
  for (final aviso in avisos) {
    stderr.writeln('aviso: $aviso');
  }
  final almacen = AlmacenSqlite.abrir(ruta, config);
  final relay = RelayNostr(almacen,
      identidad: identidad,
      config: config,
      // Isolates de verificación Schnorr: sin variable, un
      // núcleo menos el hilo principal; 0 = desactivado y la
      // firma se verifica sincrónica como antes.
      trabajadoresVerificacion: int.tryParse(
          Platform.environment['RELAY_ISOLATES_VERIFICACION'] ?? ''),
      colaVerificacion:
          int.tryParse(Platform.environment['RELAY_COLA_VERIFICACION'] ?? '') ??
              512,
      // La cola de salida sale de [cache] cola_salida_mb (o de
      // RELAY_COLA_SALIDA_BYTES, que pisa al TOML en cargar()).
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
  await ProcessSignal.sigint.watch().first;
  await relay.detener();
  almacen.cerrar();
}
