/// Vigilante de red + re-mapeo UPnP (Emanuel 2026-12-14: el
/// router se apaga y al encender no trae el mapeo; al
/// reconectar hay que re-pedirlo sin reiniciar el relay).
/// Todo con fakes: IPs locales y abridor de mentira, reloj
/// falso, sin red ni router real.
import 'package:relay_nostr/abrir_puerto.dart';
import 'package:relay_nostr/vigilante_red.dart';
import 'package:test/test.dart';

class _AbridorFake implements AbridorPuerto {
  ResultadoAbrirPuerto resultado = ResultadoAbrirPuerto.abierto;
  final eventos = <String>[];

  @override
  Future<ResultadoAbrirPuerto> abrir(int puerto) async {
    eventos.add('abrir:$puerto');
    return resultado;
  }

  @override
  void olvidarDescubrimiento() => eventos.add('olvidar');

  @override
  Future<void> cerrar() async => eventos.add('cerrar');
}

void main() {
  group('VigilanteRed', () {
    late DateTime ahora;
    late Set<String> ips;
    late List<MotivoReapertura> pedidos;
    late ResultadoReapertura respuesta;
    late List<String> avisos;
    late VigilanteRed vigilante;

    setUp(() async {
      ahora = DateTime(2026, 12, 14, 23, 41);
      ips = {'192.168.1.50'};
      pedidos = [];
      respuesta = ResultadoReapertura.ok;
      avisos = [];
      vigilante = VigilanteRed(
        consultarIps: () async => Set.of(ips),
        reloj: () => ahora,
        avisar: avisos.add,
        reabrir: (motivo) async {
          pedidos.add(motivo);
          return respuesta;
        },
      );
      await vigilante.iniciar();
      vigilante.detener();
    });

    test('sin cambios no re-pide nada', () async {
      ahora = ahora.add(const Duration(minutes: 1));
      await vigilante.chequear();
      await vigilante.chequear();
      expect(pedidos, isEmpty);
    });

    test('pierde el wifi y al reconectar re-pide el mapeo', () async {
      ips = {};
      ahora = ahora.add(const Duration(seconds: 15));
      await vigilante.chequear();
      expect(pedidos, isEmpty, reason: 'sin red no se pide nada');
      expect(avisos.single, contains('se perdió la conexión'));
      // Sigue sin red: no avisa de nuevo ni pide.
      ahora = ahora.add(const Duration(seconds: 15));
      await vigilante.chequear();
      expect(avisos, hasLength(1));
      expect(pedidos, isEmpty);
      // Vuelve el wifi (misma IP): re-pide en el acto.
      ips = {'192.168.1.50'};
      ahora = ahora.add(const Duration(seconds: 15));
      await vigilante.chequear();
      expect(pedidos, [MotivoReapertura.reconexion]);
      expect(avisos.last, contains('volvió la conexión'));
    });

    test('cambio de IP local re-pide el mapeo', () async {
      ips = {'192.168.1.77'};
      ahora = ahora.add(const Duration(seconds: 15));
      await vigilante.chequear();
      expect(pedidos, [MotivoReapertura.cambioIp]);
      expect(avisos.single, contains('192.168.1.50 -> 192.168.1.77'));
    });

    test('refresco periódico: router reiniciado, misma IP', () async {
      ahora = ahora.add(const Duration(minutes: 4, seconds: 59));
      await vigilante.chequear();
      expect(pedidos, isEmpty);
      ahora = ahora.add(const Duration(seconds: 1));
      await vigilante.chequear();
      expect(pedidos, [MotivoReapertura.refresco]);
      // Y no de nuevo hasta el próximo refresco.
      ahora = ahora.add(const Duration(minutes: 1));
      await vigilante.chequear();
      expect(pedidos, hasLength(1));
    });

    test('si falla reintenta con espera, no en bucle', () async {
      respuesta = ResultadoReapertura.fallo;
      ips = {};
      await vigilante.chequear();
      ips = {'192.168.1.50'};
      ahora = ahora.add(const Duration(seconds: 15));
      await vigilante.chequear();
      expect(pedidos, [MotivoReapertura.reconexion]);
      // Chequeos seguidos sin esperar el minuto: nada.
      for (var i = 0; i < 3; i++) {
        ahora = ahora.add(const Duration(seconds: 15));
        await vigilante.chequear();
      }
      expect(pedidos, hasLength(1));
      // Pasado el minuto de espera: reintento.
      ahora = ahora.add(const Duration(seconds: 16));
      await vigilante.chequear();
      expect(
          pedidos, [MotivoReapertura.reconexion, MotivoReapertura.reintento]);
      // Si ahora anda, deja de reintentar.
      respuesta = ResultadoReapertura.ok;
      ahora = ahora.add(const Duration(minutes: 1));
      await vigilante.chequear();
      ahora = ahora.add(const Duration(minutes: 1));
      await vigilante.chequear();
      expect(pedidos, hasLength(3));
    });

    test('conflicto con otra máquina no se reintenta seguido', () async {
      respuesta = ResultadoReapertura.conflicto;
      ips = {'192.168.1.77'};
      ahora = ahora.add(const Duration(seconds: 15));
      await vigilante.chequear();
      expect(pedidos, [MotivoReapertura.cambioIp]);
      for (var i = 0; i < 4; i++) {
        ahora = ahora.add(const Duration(minutes: 1));
        await vigilante.chequear();
      }
      expect(pedidos, hasLength(1),
          reason: 'recién al refresco de los 5 min se vuelve a mirar');
      ahora = ahora.add(const Duration(minutes: 1));
      await vigilante.chequear();
      expect(pedidos, [MotivoReapertura.cambioIp, MotivoReapertura.refresco]);
    });

    test('error al mirar la red no inventa un cambio', () async {
      var falla = false;
      final v = VigilanteRed(
        consultarIps: () async {
          if (falla) throw StateError('sin permiso');
          return {'192.168.1.50'};
        },
        reloj: () => ahora,
        reabrir: (motivo) async {
          pedidos.add(motivo);
          return ResultadoReapertura.ok;
        },
      );
      await v.iniciar();
      v.detener();
      falla = true;
      ahora = ahora.add(const Duration(seconds: 15));
      await v.chequear();
      falla = false;
      ahora = ahora.add(const Duration(seconds: 15));
      await v.chequear();
      expect(pedidos, isEmpty);
    });
  });

  group('PuertoRouter.reabrir', () {
    test('re-pide solo los puertos configurados y re-descubre', () async {
      final abridor = _AbridorFake();
      final puerto = PuertoRouter(abridor, activado: true);
      await puerto.iniciar([8443]);
      abridor.eventos.clear();
      expect(await puerto.reabrir(), ResultadoReapertura.ok);
      expect(abridor.eventos, ['olvidar', 'abrir:8443'],
          reason: 'solo el 8443 configurado; el 443 ajeno no se toca');
    });

    test('conflicto y fallo se distinguen para el reintento', () async {
      final abridor = _AbridorFake();
      final puerto = PuertoRouter(abridor, activado: true);
      await puerto.iniciar([8443, 80]);
      abridor.resultado = ResultadoAbrirPuerto.conflicto;
      expect(await puerto.reabrir(), ResultadoReapertura.conflicto);
      abridor.resultado = ResultadoAbrirPuerto.fallo;
      expect(await puerto.reabrir(), ResultadoReapertura.fallo);
    });

    test('desactivado no pide nada', () async {
      final abridor = _AbridorFake();
      final puerto = PuertoRouter(abridor, activado: false);
      await puerto.iniciar([8443]);
      expect(await puerto.reabrir(), ResultadoReapertura.ok);
      expect(abridor.eventos, isEmpty);
    });
  });
}
