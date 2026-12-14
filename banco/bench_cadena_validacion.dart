/// Costo en el hilo principal de los validadores "donde
/// aparezca" que `_procesar` (handlers/evento_handler.dart)
/// corre por cada EVENT sea cual sea el kind: tag zap (57),
/// goal (75), client (89), imeta (92), i/k (73), t/r (24),
/// emoji (30), content-warning (36), L/l (32), protegido
/// (70), expiration (40), payto (A3), q (18), proxy (48) y
/// subject (14, solo kind 1). Cada uno escaneaba la lista de
/// tags entera aunque el tag buscado no estuviera: con el
/// tope de 2.000 tags eran ~12 pasadas completas por evento
/// en el hilo que también atiende WS, SQLite y difusión.
/// Ahora Evento arma una vez el conjunto de nombres de tag
/// (`nombresTags`) y cada validador sale enseguida si su tag
/// no está (el kind propio sigue validando entero). Medido
/// (mediana de 9 rondas x 2.000, evento nuevo por vuelta):
/// 100 tags 11,76 → 2,6-4,0 µs/evento y 2.000 tags
/// 185 → 34-42 µs/evento; la nota de 3 tags queda en
/// ~5 µs, dentro del ruido de la VM compartida (ahí manda
/// el escaneo t/r de NIP-24, que sí tiene tag que mirar;
/// de paso su RegExp de espacios dejó de crearse por tag).
/// Los validadores agregados después (payto A3 y q NIP-18)
/// habían quedado sin puerta y volvieron a escanear: con la
/// cadena completa, 2.000 tags 49,7 → 33,5-36,6 µs/evento
/// al darles la misma salida por nombre (proxy NIP-48 y
/// subject NIP-14 ya la tenían y van en la cadena igual).
/// Por WS: banco/bench_cadena_tags.py.
/// Uso: dart run banco/bench_cadena_validacion.dart
library;

import 'package:relay_nostr/asunto.dart';
import 'package:relay_nostr/aviso_contenido.dart';
import 'package:relay_nostr/destino_pago.dart';
import 'package:relay_nostr/contenido_externo.dart';
import 'package:relay_nostr/emoji.dart';
import 'package:relay_nostr/etiqueta.dart';
import 'package:relay_nostr/evento.dart';
import 'package:relay_nostr/expiracion.dart';
import 'package:relay_nostr/imeta.dart';
import 'package:relay_nostr/manejador_app.dart';
import 'package:relay_nostr/objetivo_zap.dart';
import 'package:relay_nostr/perfil.dart';
import 'package:relay_nostr/protegido.dart';
import 'package:relay_nostr/puenteado.dart';
import 'package:relay_nostr/repost.dart';
import 'package:relay_nostr/zap.dart';

final _hex = 'a' * 64;

Evento _nota(List<List<String>> tags) => Evento(
      id: _hex,
      pubkey: _hex,
      createdAt: 1700000000,
      kind: 1,
      tags: tags,
      content: 'hola',
      sig: 'b' * 128,
    );

/// La cadena tal como la corre _procesar para un kind 1 (los
/// validadores de kind propio salen por kind, no escanean).
Object? _cadena(Evento e) {
  final motivos = <String?>[
    motivoZapInvalido(e),
    motivoObjetivoZapInvalido(e),
    motivoManejadorAppInvalido(e),
    motivoImetaInvalido(e),
    motivoContenidoExternoInvalido(e),
    motivoPerfilInvalido(e),
    motivoEmojiInvalido(e),
    motivoAvisoContenidoInvalido(e),
    motivoEtiquetaInvalida(e),
    motivoDestinoPagoInvalido(e),
    motivoRepostInvalido(e),
    motivoPuenteadoInvalido(e),
    motivoAsuntoInvalido(e),
    Expiracion.desdeEvento(e).error,
  ];
  if (esProtegido(e)) return 'protegido';
  return motivos.where((m) => m != null).firstOrNull;
}

double _mediana(List<double> valores) {
  final ordenados = [...valores]..sort();
  return ordenados[ordenados.length ~/ 2];
}

void _escenario(String nombre, List<List<String>> tags) {
  final motivo = _cadena(_nota(tags));
  if (motivo != null) throw StateError('$nombre: rechazado: $motivo');
  const n = 2000;
  // Evento nuevo por vuelta, como en el relay: el conjunto de
  // nombres se arma una vez por evento, no se reusa entre EVENT.
  for (var i = 0; i < 200; i++) {
    _cadena(_nota(tags));
  }
  final tiempos = <double>[];
  for (var ronda = 0; ronda < 9; ronda++) {
    final reloj = Stopwatch()..start();
    for (var i = 0; i < n; i++) {
      _cadena(_nota(tags));
    }
    reloj.stop();
    tiempos.add(reloj.elapsedMicroseconds / n);
  }
  print('$nombre: ${_mediana(tiempos).toStringAsFixed(2)} µs/evento '
      '(mediana de 9 rondas x $n)');
}

void main() {
  _escenario('nota kind 1, 3 tags', [
    ['e', _hex],
    ['p', _hex],
    ['t', 'tema'],
  ]);
  _escenario('nota kind 1, 100 tags e', [
    for (var i = 0; i < 100; i++) ['e', _hex],
  ]);
  _escenario('nota kind 1, 2.000 tags e (tope)', [
    for (var i = 0; i < 2000; i++) ['e', _hex],
  ]);
}
