/// Red en casa + CLI (Emanuel 2026-12-14): asistente
/// config_cli (pregunta, guarda en relay.toml, no re-pregunta),
/// actualizador DuckDNS contra mock local (URL correcta, sin
/// token en logs, intervalo), abridor de puerto mock (abre al
/// arrancar, cierra al salir, fallo no tumba) y pausa de
/// ventana solo en consola interactiva.
import 'dart:async';
import 'dart:io';

import 'package:port_forwarder/port_forwarder.dart';
import 'package:relay_nostr/abrir_puerto.dart';
import 'package:relay_nostr/asistente_cli.dart';
import 'package:relay_nostr/consulta_mapeo.dart';
import 'package:relay_nostr/caddy.dart';
import 'package:relay_nostr/certificado_dns.dart';
import 'package:ndart/ndart.dart';
import 'package:relay_nostr/config_casa.dart';
import 'package:relay_nostr/duckdns.dart';
import 'package:relay_nostr/pausa_cli.dart';
import 'package:relay_nostr/puerto_wss.dart';
import 'package:test/test.dart';

/// Gateway de mentira para probar el manejo de mapeos ya
/// existentes sin router real.
class _GatewayMock extends Gateway {
  _GatewayMock({this.errorAlAbrir});
  final Object? errorAlAbrir;
  final abiertos = <int>[];
  final cerrados = <int>[];

  @override
  GatewayType get type => GatewayType.upnp;

  @override
  InternetAddress get internalAddress => InternetAddress('192.168.1.50');

  @override
  Future<InternetAddress> get externalAddress async =>
      InternetAddress('203.0.113.7');

  @override
  Future<bool> openPort({
    required PortType protocol,
    required int externalPort,
    int? internalPort,
    String portDescription = 'DartUPnP',
    int leaseDuration = 0,
  }) async {
    if (errorAlAbrir != null) throw errorAlAbrir!;
    abiertos.add(externalPort);
    return true;
  }

  @override
  Future<bool> closePort({
    required PortType protocol,
    required int externalPort,
  }) async {
    cerrados.add(externalPort);
    return true;
  }

  @override
  Future<bool> isMapped({
    required PortType protocol,
    required int externalPort,
  }) async =>
      abiertos.contains(externalPort);
}

class _AbridorMock implements AbridorPuerto {
  _AbridorMock({this.falla = false});
  final bool falla;
  final eventos = <String>[];

  @override
  Future<ResultadoAbrirPuerto> abrir(int puerto) async {
    eventos.add('abrir:$puerto');
    if (falla) throw StateError('router mudo');
    return ResultadoAbrirPuerto.abierto;
  }

  @override
  void olvidarDescubrimiento() => eventos.add('olvidar');

  @override
  Future<void> cerrar() async => eventos.add('cerrar');
}

void main() {
  group('asistente config_cli', () {
    late Directory dir;
    setUp(() async => dir = await Directory.systemTemp.createTemp('cli'));
    tearDown(() => dir.delete(recursive: true));

    test('pregunta, guarda en relay.toml y no re-pregunta', () async {
      final ruta = '${dir.path}/relay.toml';
      await File(ruta).writeAsString('[cli]\nconfig_cli = true\n'
          '[cache]\ngrupos_mb = 64\n');
      final respuestas = [
        'minombre.duckdns.org',
        'token-secreto-de-prueba',
        's',
        'wss://relay.ejemplo.com, wss://otro.ejemplo.com',
      ];
      final preguntas = <String>[];
      final asistente = AsistenteCli(
        rutaToml: ruta,
        leer: (p) {
          preguntas.add(p);
          return respuestas.removeAt(0);
        },
        escribir: (_) {},
      );
      final (nueva, nuevaCasa) = asistente.correr(
          const RelayConfig(), const ConfigCasa(configCli: true));
      expect(nuevaCasa.configCli, isFalse);
      expect(nuevaCasa.duckdnsSubdominio, 'minombre');
      expect(nuevaCasa.duckdnsToken, 'token-secreto-de-prueba');
      expect(nueva.autoPush, isTrue);
      expect(nueva.publicationRelays,
          ['wss://relay.ejemplo.com', 'wss://otro.ejemplo.com']);
      expect(nuevaCasa.upnp, isTrue);
      // Guardado: recargar del archivo da lo mismo, conserva lo
      // que ya había y config_cli quedó false (no re-pregunta).
      final (recargada, avisos) =
          RelayConfig.load(path: ruta, environment: {});
      final casaRecargada = ConfigCasa.cargar(ruta);
      expect(avisos, isEmpty);
      expect(casaRecargada.configCli, isFalse);
      expect(casaRecargada.duckdnsSubdominio, 'minombre');
      expect(casaRecargada.duckdnsToken, 'token-secreto-de-prueba');
      expect(recargada.autoPush, isTrue);
      expect(recargada.groupsCacheMb, 64);
      expect(casaRecargada.wssCaddy, isTrue);
      expect(casaRecargada.urlDuckdns(7777),
          'wss://minombre.duckdns.org');
      // El asistente generó el Caddyfile junto al relay.toml.
      final caddyfile = await File('${dir.path}/Caddyfile').readAsString();
      expect(caddyfile, contains('minombre.duckdns.org'));
      expect(caddyfile, contains('reverse_proxy localhost:7777'));
    });

    test('semilla inválida ("s") se rechaza y re-pregunta', () async {
      final ruta = '${dir.path}/relay.toml';
      final respuestas = [
        'minombre',
        'token-secreto-de-prueba',
        's',
        's', // no es URL: no se guarda, vuelve a preguntar
        'https://relay.ejemplo.com', // tampoco: es ws(s)
        'wss://relay.ejemplo.com',
      ];
      final mensajes = <String>[];
      final asistente = AsistenteCli(
        rutaToml: ruta,
        leer: (_) => respuestas.removeAt(0),
        escribir: mensajes.add,
      );
      final (nueva, nuevaCasa) = asistente.correr(
          const RelayConfig(), const ConfigCasa(configCli: true));
      expect(nuevaCasa.duckdnsSubdominio, 'minombre');
      expect(nueva.publicationRelays, ['wss://relay.ejemplo.com']);
      expect(mensajes.join(), contains('no es una URL de relay válida'));
      final texto = await File(ruta).readAsString();
      expect(texto, isNot(contains('"s"')));
    });

    test('Enter en semillas deja el default entre corchetes', () async {
      final ruta = '${dir.path}/relay.toml';
      final respuestas = ['', 's', ''];
      final asistente = AsistenteCli(
        rutaToml: ruta,
        leer: (_) => respuestas.removeAt(0),
        escribir: (_) {},
      );
      final (nueva, _) = asistente.correr(
        const RelayConfig(publicationRelays: ['wss://relay.ejemplo.com']),
        const ConfigCasa(configCli: true),
      );
      expect(nueva.autoPush, isTrue);
      expect(nueva.publicationRelays, ['wss://relay.ejemplo.com']);
    });

    test('subdominio solo y dominio completo guardan lo mismo',
        () async {
      for (final entrada in [
        'minombre',
        'minombre.duckdns.org',
        'https://minombre.duckdns.org/',
      ]) {
        final ruta = '${dir.path}/relay.toml';
        final respuestas = [entrada, 'token-secreto-de-prueba', 'n'];
        final asistente = AsistenteCli(
          rutaToml: ruta,
          leer: (_) => respuestas.removeAt(0),
          escribir: (_) {},
        );
        final (nueva, nuevaCasa) = asistente.correr(
          const RelayConfig(), const ConfigCasa(configCli: true));
        expect(nuevaCasa.duckdnsSubdominio, 'minombre', reason: entrada);
      }
    });

    test('sin DuckDNS y sin publicar: no guarda token ni semillas',
        () async {
      final ruta = '${dir.path}/relay.toml';
      final respuestas = ['', 'n'];
      final asistente = AsistenteCli(
        rutaToml: ruta,
        leer: (_) => respuestas.removeAt(0),
        escribir: (_) {},
      );
      final (nueva, nuevaCasa) = asistente.correr(
          const RelayConfig(), const ConfigCasa(configCli: true));
      expect(nuevaCasa.duckdnsSubdominio, isNull);
      expect(nueva.autoPush, isFalse);
      final texto = await File(ruta).readAsString();
      expect(texto, contains('config_cli = false'));
      expect(texto, isNot(contains('duckdns_token')));
    });
  });

  group('DuckDNS', () {
    test('pega a la URL correcta y no loguea el token', () async {
      Uri? pedida;
      final logs = <String>[];
      final actualizador = ActualizadorDuckdns(
        subdominio: 'minombre',
        token: 'token-secreto-de-prueba',
        pedido: (uri) async {
          pedida = uri;
          return 'OK';
        },
        avisar: logs.add,
      );
      expect(await actualizador.actualizar(), isTrue);
      expect(pedida!.host, 'www.duckdns.org');
      expect(pedida!.path, '/update');
      expect(pedida!.queryParameters['domains'], 'minombre');
      expect(pedida!.queryParameters['token'],
          'token-secreto-de-prueba');
      expect(pedida!.queryParameters['ip'], '');
      expect(logs.join(), isNot(contains('token-secreto')));
    });

    test('KO y error de red: avisa sin filtrar token', () async {
      final logs = <String>[];
      final ko = ActualizadorDuckdns(
        subdominio: 'minombre',
        token: 'token-secreto-de-prueba',
        pedido: (_) async => 'KO',
        avisar: logs.add,
      );
      expect(await ko.actualizar(), isFalse);
      final roto = ActualizadorDuckdns(
        subdominio: 'minombre',
        token: 'token-secreto-de-prueba',
        pedido: (_) async => throw const SocketException('sin red'),
        avisar: logs.add,
      );
      expect(await roto.actualizar(), isFalse);
      expect(logs.join(), isNot(contains('token-secreto')));
    });

    test('respeta el intervalo (30 min default, corto en test)',
        () async {
      var pedidos = 0;
      final actualizador = ActualizadorDuckdns(
        subdominio: 'minombre',
        token: 't',
        intervalo: const Duration(milliseconds: 60),
        pedido: (_) async {
          pedidos++;
          return 'OK';
        },
      );
      expect(const ConfigCasa().duckdnsIntervaloMinutos, 30);
      actualizador.iniciar();
      await Future<void>.delayed(const Duration(milliseconds: 200));
      actualizador.detener();
      final alDetener = pedidos;
      expect(alDetener, greaterThanOrEqualTo(3));
      await Future<void>.delayed(const Duration(milliseconds: 150));
      expect(pedidos, alDetener);
    });
  });

  group('abrir puerto en el router', () {
    test('abre al arrancar y cierra al salir', () async {
      final mock = _AbridorMock();
      final puerto = PuertoRouter(mock, activado: true);
      await puerto.iniciar([7777]);
      await puerto.detener();
      expect(mock.eventos, ['abrir:7777', 'cerrar']);
    });

    test('desactivado no toca el router', () async {
      final mock = _AbridorMock();
      final puerto = PuertoRouter(mock, activado: false);
      await puerto.iniciar([7777]);
      await puerto.detener();
      expect(mock.eventos, isEmpty);
    });

    AbridorPuertoRouter abridorCon(
      _GatewayMock gateway,
      MapeoPuerto? mapeo,
      List<String> avisos,
    ) =>
        AbridorPuertoRouter(
          avisar: avisos.add,
          descubrir: () async => gateway,
          consultarMapeo: (_) async => mapeo,
          direccionesPropias: () async => {'192.168.1.50'},
        );

    test('mapeo ya existente hacia esta máquina: OK, no re-pide',
        () async {
      final gateway = _GatewayMock();
      final avisos = <String>[];
      final abridor = abridorCon(
          gateway,
          const MapeoPuerto(ipInterna: '192.168.1.50', puertoInterno: 443),
          avisos);
      expect(await abridor.abrir(443), ResultadoAbrirPuerto.abierto);
      expect(gateway.abiertos, isEmpty);
      expect(avisos.join(), contains('ya estaba abierto'));
      // Refrescos periódicos con el mismo estado: silencio,
      // no llenar la consola (Emanuel 2026-12-17).
      await abridor.abrir(443);
      await abridor.abrir(443);
      expect(avisos, hasLength(1));
      // No se creó acá: al salir no se cierra el mapeo ajeno
      // preexistente.
      await abridor.cerrar();
      expect(gateway.cerrados, isEmpty);
    });

    test('avisos UPnP: una vez por estado, reapertura avisa',
        () async {
      final gateway = _GatewayMock();
      final avisos = <String>[];
      MapeoPuerto? mapeo = const MapeoPuerto(
          ipInterna: '192.168.1.50', puertoInterno: 8443);
      final abridor = AbridorPuertoRouter(
        avisar: avisos.add,
        descubrir: () async => gateway,
        consultarMapeo: (_) async => mapeo,
        direccionesPropias: () async => {'192.168.1.50'},
      );
      // Inicio: ya estaba abierto, un aviso; refresco, nada.
      await abridor.abrir(8443);
      await abridor.abrir(8443);
      expect(avisos, hasLength(1));
      // Se perdió el mapeo y se reabre: un aviso de
      // reapertura; el refresco siguiente, silencio.
      mapeo = null;
      await abridor.abrir(8443);
      expect(avisos, hasLength(2));
      expect(avisos.last, contains('reabierto'));
      await abridor.abrir(8443);
      expect(avisos, hasLength(2));
      // Aparece un conflicto nuevo: avisa una vez y el
      // refresco con el mismo conflicto no repite.
      mapeo = const MapeoPuerto(
          ipInterna: '192.168.1.99', puertoInterno: 8443);
      expect(await abridor.abrir(8443),
          ResultadoAbrirPuerto.conflicto);
      expect(avisos, hasLength(3));
      await abridor.abrir(8443);
      expect(avisos, hasLength(3));
    });

    test('mapeo hacia otra IP: avisa cuál y no lo roba', () async {
      final gateway = _GatewayMock();
      final avisos = <String>[];
      final abridor = abridorCon(
          gateway,
          const MapeoPuerto(ipInterna: '192.168.1.99', puertoInterno: 443),
          avisos);
      expect(await abridor.abrir(443), ResultadoAbrirPuerto.conflicto);
      expect(gateway.abiertos, isEmpty);
      expect(avisos.join(), contains('192.168.1.99'));
      expect(avisos.join(), contains('Borrá ese mapeo en el router'));
    });

    test('sin mapeo previo: pide la apertura como siempre', () async {
      final gateway = _GatewayMock();
      final avisos = <String>[];
      final abridor = abridorCon(gateway, null, avisos);
      expect(await abridor.abrir(443), ResultadoAbrirPuerto.abierto);
      expect(gateway.abiertos, [443]);
      await abridor.cerrar();
      expect(gateway.cerrados, [443]);
    });

    test('conflicto 718 sin consulta previa: aviso claro', () async {
      final gateway = _GatewayMock(
          errorAlAbrir:
              Exception('ConflictInMappingEntry (status code: 718)'));
      final avisos = <String>[];
      final abridor = abridorCon(gateway, null, avisos);
      expect(await abridor.abrir(80), ResultadoAbrirPuerto.conflicto);
      expect(avisos.join(), contains('otra máquina'));
      expect(avisos.join(), contains('Borrá ese mapeo en el router'));
    });

    test('parseo de la consulta UPnP (controlURL y mapeo)', () {
      const descripcion = '<root><device><serviceList>'
          '<service><serviceType>'
          'urn:schemas-upnp-org:service:WANIPConnection:1'
          '</serviceType><controlURL>/ctl/IPConn</controlURL>'
          '</service></serviceList></device></root>';
      final ubicacion = Uri.parse('http://192.168.1.1:1900/desc.xml');
      expect(extraerControlUrl(descripcion, ubicacion).toString(),
          'http://192.168.1.1:1900/ctl/IPConn');
      expect(extraerTipoServicio(descripcion),
          'urn:schemas-upnp-org:service:WANIPConnection:1');
      const respuesta = '<s:Envelope><s:Body>'
          '<u:GetSpecificPortMappingEntryResponse>'
          '<NewInternalPort>443</NewInternalPort>'
          '<NewInternalClient>192.168.1.99</NewInternalClient>'
          '</u:GetSpecificPortMappingEntryResponse>'
          '</s:Body></s:Envelope>';
      final mapeo = parsearMapeoSoap(respuesta)!;
      expect(mapeo.ipInterna, '192.168.1.99');
      expect(mapeo.puertoInterno, 443);
      const fault = '<s:Envelope><s:Body><s:Fault><detail>'
          '<UPnPError><errorCode>714</errorCode></UPnPError>'
          '</detail></s:Fault></s:Body></s:Envelope>';
      expect(parsearMapeoSoap(fault), isNull);
    });

    test('fallo del router no tumba el relay', () async {
      final mock = _AbridorMock(falla: true);
      final avisos = <String>[];
      final puerto =
          PuertoRouter(mock, activado: true, avisar: avisos.add);
      await puerto.iniciar([7777]); // no tira
      await puerto.detener();
      expect(avisos.join(), contains('anda igual'));
    });
  });

  group('puerto wss configurable y caída a 8443', () {
    test('sin conflicto queda 443 y la URL va sin puerto', () async {
      final pedidos = <int>[];
      final efectivo = await elegirPuertoWss(
        configurado: 443,
        abrir: (p) async {
          pedidos.add(p);
          return ResultadoAbrirPuerto.abierto;
        },
      );
      expect(efectivo, 443);
      expect(pedidos, [443]);
      const config = ConfigCasa(
          wssCaddy: true, duckdnsSubdominio: 'minombre');
      expect(config.urlDuckdns(7777), 'wss://minombre.duckdns.org');
    });

    test('conflicto en 443 cae a 8443 y la URL lleva :8443', () async {
      final pedidos = <int>[];
      final avisos = <String>[];
      final efectivo = await elegirPuertoWss(
        configurado: 443,
        abrir: (p) async {
          pedidos.add(p);
          return p == 443
              ? ResultadoAbrirPuerto.conflicto
              : ResultadoAbrirPuerto.abierto;
        },
        avisar: avisos.add,
      );
      expect(efectivo, 8443);
      expect(pedidos, [443, 8443]);
      expect(avisos.join(), contains('reintento con el puerto 8443'));
      final config = const ConfigCasa(
              wssCaddy: true, duckdnsSubdominio: 'minombre')
          .copiar(wssPuerto: efectivo);
      expect(config.urlDuckdns(7777),
          'wss://minombre.duckdns.org:8443');
      // El Caddyfile escucha en 8443 vía https_port.
      final caddyfile =
          generarCaddyfile('minombre', 7777, puertoWss: efectivo);
      expect(caddyfile, contains('https_port 8443'));
      expect(caddyfile, contains('reverse_proxy localhost:7777'));
      expect(
          puertosParaAbrir(
              caddyAndando: true, puertoRelay: 7777, puertoWss: 8443),
          [8443, 80]);
    });

    test('conflicto en 443 y 8443: avisa y queda 8443', () async {
      final avisos = <String>[];
      final efectivo = await elegirPuertoWss(
        configurado: 443,
        abrir: (_) async => ResultadoAbrirPuerto.conflicto,
        avisar: avisos.add,
      );
      expect(efectivo, 8443);
      expect(avisos.join(), contains('también está mapeado'));
    });

    test('fallo sin conflicto o puerto fijado: no cambia', () async {
      expect(
          await elegirPuertoWss(
              configurado: 443,
              abrir: (_) async => ResultadoAbrirPuerto.fallo),
          443);
      final pedidos = <int>[];
      expect(
          await elegirPuertoWss(
              configurado: 9443,
              abrir: (p) async {
                pedidos.add(p);
                return ResultadoAbrirPuerto.conflicto;
              }),
          9443);
      expect(pedidos, [9443]);
    });

    test('[red] wss_puerto se parsea y valida rango', () async {
      final dir = await Directory.systemTemp.createTemp('wss');
      addTearDown(() => dir.delete(recursive: true));
      final f = File('${dir.path}/relay.toml');
      await f.writeAsString('[red]\nwss_caddy = true\n'
          'wss_puerto = 8443\nduckdns_subdominio = "minombre"\n');
      final c = ConfigCasa.cargar(f.path);
      expect(c.wssPuerto, 8443);
      expect(c.urlDuckdns(7777), 'wss://minombre.duckdns.org:8443');
      await f.writeAsString('[red]\nwss_puerto = 99999\n');
      final c2 = ConfigCasa.cargar(f.path);
      expect(c2.wssPuerto, 443);
    });

    test('URL pública efectiva: puerto real, explícita manda',
        () {
      const base = ConfigCasa(
          wssCaddy: true, duckdnsSubdominio: 'minombre');
      // 443: sin puerto en la URL.
      expect(base.urlPublicaEfectiva(const RelayConfig(), 7777),
          'wss://minombre.duckdns.org');
      // Caída a 8443: la derivada lleva :8443.
      final caida = base.copiar(wssPuerto: 8443);
      expect(caida.urlPublicaEfectiva(const RelayConfig(), 7777),
          'wss://minombre.duckdns.org:8443');
      // Explícita guardada sin puerto (de antes de la caída):
      // se corrige, anunciar sin :8443 apunta a otra máquina.
      expect(
          caida.urlPublicaEfectiva(
              const RelayConfig(publicUrl: 'wss://minombre.duckdns.org'),
              7777),
          'wss://minombre.duckdns.org:8443');
      // Explícita distinta: manda tal cual.
      expect(
          caida.urlPublicaEfectiva(
              const RelayConfig(publicUrl: 'wss://relay.ejemplo.com'),
              7777),
          'wss://relay.ejemplo.com');
      expect(
          caida.urlPublicaEfectiva(
              const RelayConfig(
                  publicUrl: 'wss://minombre.duckdns.org:9443'),
              7777),
          'wss://minombre.duckdns.org:9443');
      // Vacía = no configurada, se deriva.
      expect(caida.urlPublicaEfectiva(const RelayConfig(publicUrl: ''), 7777),
          'wss://minombre.duckdns.org:8443');
    });
  });

  group('certificado DNS-01 con lego', () {
    late Directory dir;
    setUp(() async => dir = await Directory.systemTemp.createTemp('lego'));
    tearDown(() => dir.delete(recursive: true));

    test('token solo por environment, nunca en args ni logs', () async {
      List<String>? argsUsados;
      Map<String, String>? entornoUsado;
      final avisos = <String>[];
      final cert = CertificadoDns(
        subdominio: 'minombre',
        token: 'token-secreto-de-prueba',
        directorio: '${dir.path}/certificados',
        ejecutar: (exe, args, environment) async {
          argsUsados = args;
          entornoUsado = environment;
          // lego deja el certificado en certificates/<host>.crt
          final carpeta = Directory('${dir.path}/certificados/certificates');
          await carpeta.create(recursive: true);
          await File('${carpeta.path}/minombre.duckdns.org.crt')
              .writeAsString('CERT');
          await File('${carpeta.path}/minombre.duckdns.org.key')
              .writeAsString('KEY');
          return ProcessResult(1, 0, 'ok', '');
        },
        avisar: avisos.add,
      );
      var renovado = false;
      expect(await cert.asegurar(alRenovar: () => renovado = true), isTrue);
      expect(renovado, isTrue);
      expect(argsUsados, containsAllInOrder(['run', '--accept-tos']));
      expect(argsUsados, containsAll(['--dns', 'duckdns']));
      expect(argsUsados, contains('minombre.duckdns.org'));
      expect(argsUsados!.join(' '), isNot(contains('token-secreto')));
      expect(entornoUsado!['DUCKDNS_TOKEN'], 'token-secreto-de-prueba');
      expect(avisos.join(), isNot(contains('token-secreto')));
      expect(avisos.join(), contains('sin abrir el 80'));
      expect(cert.rutaCertificado,
          endsWith('certificates/minombre.duckdns.org.crt'));
    });

    test('lego falla sin certificado previo: fallback claro', () async {
      final avisos = <String>[];
      final cert = CertificadoDns(
        subdominio: 'minombre',
        token: 'token-secreto-de-prueba',
        directorio: '${dir.path}/certificados',
        ejecutar: (_, __, ___) async =>
            ProcessResult(1, 1, '', 'error con token-secreto-de-prueba'),
        avisar: avisos.add,
      );
      expect(await cert.asegurar(), isFalse);
      expect(avisos.join(), contains('lego falló'));
      expect(avisos.join(), isNot(contains('token-secreto')));
    });

    test('Caddyfile con tls manual y auto_https off, sin 80', () {
      final caddyfile = generarCaddyfile('minombre', 7777,
          puertoWss: 8443,
          rutaCertificado: 'certificados/certificates/minombre.crt',
          rutaClave: 'certificados/certificates/minombre.key');
      expect(caddyfile, contains('https_port 8443'));
      expect(caddyfile, contains('auto_https off'));
      expect(caddyfile, contains('https://minombre.duckdns.org:8443'));
      expect(caddyfile, contains('tls "certificados/'));
      expect(
          puertosParaAbrir(
              caddyAndando: true,
              puertoRelay: 7777,
              puertoWss: 8443,
              certificadoDns01: true),
          [8443]);
      expect(
          puertosParaAbrir(
              caddyAndando: true, puertoRelay: 7777, puertoWss: 443),
          [443, 80]);
    });

    test('renovación periódica corre lego y avisa al renovar',
        () async {
      var corridas = 0;
      final cert = CertificadoDns(
        subdominio: 'minombre',
        token: 't',
        directorio: '${dir.path}/certificados',
        intervaloRenovacion: const Duration(milliseconds: 60),
        ejecutar: (_, __, ___) async {
          corridas++;
          final carpeta = Directory('${dir.path}/certificados/certificates');
          await carpeta.create(recursive: true);
          await File('${carpeta.path}/minombre.duckdns.org.crt')
              .writeAsString('CERT$corridas');
          await File('${carpeta.path}/minombre.duckdns.org.key')
              .writeAsString('KEY');
          return ProcessResult(1, 0, '', '');
        },
      );
      cert.iniciarRenovacion();
      await Future<void>.delayed(const Duration(milliseconds: 200));
      cert.detener();
      expect(corridas, greaterThanOrEqualTo(2));
    });
  });

  group('pausa de ventana CLI', () {
    test('solo interactiva y sin desactivar', () {
      expect(
          debePausar(stdinEsTerminal: true, stdoutEsTerminal: true),
          isTrue);
      expect(
          debePausar(stdinEsTerminal: false, stdoutEsTerminal: true),
          isFalse);
      expect(
          debePausar(stdinEsTerminal: true, stdoutEsTerminal: false),
          isFalse);
      expect(
          debePausar(
              stdinEsTerminal: true,
              stdoutEsTerminal: true,
              args: ['--sin-pausa']),
          isFalse);
      expect(
          debePausar(
              stdinEsTerminal: true,
              stdoutEsTerminal: true,
              entorno: {'RELAY_SIN_PAUSA': '1'}),
          isFalse);
    });

    test('pausarAlFinal espera Enter solo si corresponde', () {
      var leyo = false;
      final pauso = pausarAlFinal(
        stdinEsTerminal: true,
        stdoutEsTerminal: true,
        entorno: {},
        leer: () {
          leyo = true;
          return '';
        },
        escribir: (_) {},
      );
      expect(pauso, isTrue);
      expect(leyo, isTrue);
      leyo = false;
      final noPauso = pausarAlFinal(
        stdinEsTerminal: false,
        stdoutEsTerminal: false,
        entorno: {},
        leer: () {
          leyo = true;
          return '';
        },
        escribir: (_) {},
      );
      expect(noPauso, isFalse);
      expect(leyo, isFalse);
    });
  });

  group('config [cli]/[red]', () {
    test('parsea config_cli, upnp y DuckDNS; URL derivada', () async {
      final dir = await Directory.systemTemp.createTemp('red');
      addTearDown(() => dir.delete(recursive: true));
      final f = File('${dir.path}/relay.toml');
      await f.writeAsString('[cli]\nconfig_cli = true\n'
          '[red]\nupnp = true\n'
          'duckdns_subdominio = "minombre"\n'
          'duckdns_token = "secreto"\n'
          'duckdns_intervalo_minutos = 30\n');
      final (_, avisos) = RelayConfig.load(path: f.path, environment: {});
      expect(avisos, isEmpty);
      final c = ConfigCasa.cargar(f.path);
      expect(c.configCli, isTrue);
      expect(c.upnp, isTrue);
      expect(c.duckdnsSubdominio, 'minombre');
      expect(c.duckdnsIntervaloMinutos, 30);
      expect(c.urlDuckdns(7777), 'ws://minombre.duckdns.org:7777');
      expect(c.copiar(wssCaddy: true).urlDuckdns(7777),
          'wss://minombre.duckdns.org');
    });
  });

  group('Caddy wss', () {
    test('Caddyfile y puertos según Caddy andando o no', () {
      expect(
          generarCaddyfile('minombre', 7777),
          'minombre.duckdns.org {\n'
          '\treverse_proxy localhost:7777 {\n'
          '\t\theader_up X-Forwarded-For {http.request.remote.host}\n'
          '\t}\n'
          '}\n');
      expect(puertosParaAbrir(caddyAndando: true, puertoRelay: 7777),
          [443, 80]);
      expect(puertosParaAbrir(caddyAndando: false, puertoRelay: 7777),
          [7777]);
    });

    test('sin Caddy: avisa y sigue en ws://', () async {
      final avisos = <String>[];
      final caddy = ProcesoCaddy(
        subdominio: 'minombre',
        puertoRelay: 7777,
        rutaCaddyfile:
            '${Directory.systemTemp.path}/caddyfile_test_ndart',
        lanzar: (_, __) async =>
            throw const ProcessException('caddy', []),
        avisar: avisos.add,
      );
      expect(await caddy.iniciar(), isFalse);
      expect(avisos.join(), contains('sigue en ws://'));
    });
  });
}
