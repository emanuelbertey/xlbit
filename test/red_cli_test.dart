/// Red en casa + CLI (Emanuel 2026-12-14): asistente
/// config_cli (pregunta, guarda en relay.toml, no re-pregunta),
/// actualizador DuckDNS contra mock local (URL correcta, sin
/// token en logs, intervalo), abridor de puerto mock (abre al
/// arrancar, cierra al salir, fallo no tumba) y pausa de
/// ventana solo en consola interactiva.
import 'dart:async';
import 'dart:io';

import 'package:relay_nostr/abrir_puerto.dart';
import 'package:relay_nostr/asistente_cli.dart';
import 'package:relay_nostr/caddy.dart';
import 'package:relay_nostr/config_relay.dart';
import 'package:relay_nostr/duckdns.dart';
import 'package:relay_nostr/pausa_cli.dart';
import 'package:test/test.dart';

class _AbridorMock implements AbridorPuerto {
  _AbridorMock({this.falla = false});
  final bool falla;
  final eventos = <String>[];

  @override
  Future<bool> abrir(int puerto) async {
    eventos.add('abrir:$puerto');
    if (falla) throw StateError('router mudo');
    return true;
  }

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
      final nueva = asistente.correr(const ConfigRelay(configCli: true));
      expect(nueva.configCli, isFalse);
      expect(nueva.duckdnsSubdominio, 'minombre');
      expect(nueva.duckdnsToken, 'token-secreto-de-prueba');
      expect(nueva.autoPush, isTrue);
      expect(nueva.relaysPublicacion,
          ['wss://relay.ejemplo.com', 'wss://otro.ejemplo.com']);
      expect(nueva.upnp, isTrue);
      // Guardado: recargar del archivo da lo mismo, conserva lo
      // que ya había y config_cli quedó false (no re-pregunta).
      final (recargada, avisos) =
          ConfigRelay.cargar(ruta: ruta, entorno: {});
      expect(avisos, isEmpty);
      expect(recargada.configCli, isFalse);
      expect(recargada.duckdnsSubdominio, 'minombre');
      expect(recargada.duckdnsToken, 'token-secreto-de-prueba');
      expect(recargada.autoPush, isTrue);
      expect(recargada.cacheGruposMb, 64);
      expect(recargada.wssCaddy, isTrue);
      expect(recargada.urlDuckdns(7777),
          'wss://minombre.duckdns.org');
      // El asistente generó el Caddyfile junto al relay.toml.
      final caddyfile = await File('${dir.path}/Caddyfile').readAsString();
      expect(caddyfile, contains('minombre.duckdns.org'));
      expect(caddyfile, contains('reverse_proxy localhost:7777'));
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
      final nueva = asistente.correr(const ConfigRelay(configCli: true));
      expect(nueva.duckdnsSubdominio, isNull);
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
      expect(const ConfigRelay().duckdnsIntervaloMinutos, 30);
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
      final (c, avisos) = ConfigRelay.cargar(ruta: f.path, entorno: {});
      expect(avisos, isEmpty);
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
      expect(generarCaddyfile('minombre', 7777),
          'minombre.duckdns.org {\n\treverse_proxy localhost:7777\n}\n');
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
