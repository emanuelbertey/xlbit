/// CLI cliente con dart_nostr (nostr_nips) contra relay ndart.
/// Uso: dart run bin/cliente_cli.dart [ws://127.0.0.1:7777]
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:nostr_nips/nostr_nips.dart';

final _oks = <String, Completer<OkMessage>>{};
final _eventos = <String, List<Event>>{};
final _eoses = <String, Completer<void>>{};
Completer<String>? _auth;

Future<OkMessage> publicar(Relay relay, Event e, String etiqueta) async {
  final c = Completer<OkMessage>();
  _oks[e.id] = c;
  relay.sendEvent(e);
  final ok = await c.future.timeout(const Duration(seconds: 10));
  print('$etiqueta kind=${e.kind} id=${e.id.substring(0, 12)} '
      'OK=${ok.accepted} ${ok.message}');
  return ok;
}

Future<List<Event>> pedir(Relay relay, String sub, List<Filter> filtros,
    {Map<String, dynamic>? filtroCrudo}) async {
  _eventos[sub] = [];
  final c = Completer<void>();
  _eoses[sub] = c;
  if (filtroCrudo != null) {
    relay.sendRaw(jsonEncode(['REQ', sub, filtroCrudo]));
  } else {
    relay.subscribe(filtros, subscriptionId: sub);
  }
  await c.future.timeout(const Duration(seconds: 10));
  final lista = _eventos[sub]!;
  print('REQ $sub -> ${lista.length} eventos');
  for (final e in lista) {
    print('  kind=${e.kind} autor=${e.pubkey.substring(0, 8)} '
        '${e.content.length > 70 ? e.content.substring(0, 70) : e.content}');
  }
  return lista;
}

Future<void> main(List<String> args) async {
  final url = args.isNotEmpty ? args[0] : 'ws://127.0.0.1:7777';
  final ana = KeyPair.generate();
  final beto = KeyPair.generate();
  print('ana  pub=${ana.publicKey}');
  print('ana  npub=${Nip19.npubEncode(ana.publicKey)}');
  print('beto pub=${beto.publicKey}');
  print('beto npub=${Nip19.npubEncode(beto.publicKey)}');

  final relay = Relay(url);
  await relay.connect();
  print('conectado a $url');
  relay.messages.listen((m) {
    switch (m) {
      case OkMessage():
        _oks.remove(m.eventId)?.complete(m);
      case EventMessage():
        (_eventos[m.subscriptionId] ??= []).add(m.event);
      case EoseMessage():
        _eoses.remove(m.subscriptionId)?.complete();
      case AuthMessage():
        print('AUTH challenge recibido');
        if (_auth != null && !_auth!.isCompleted) _auth!.complete(m.challenge);
      case ClosedMessage():
        print('CLOSED ${m.subscriptionId}: ${m.message}');
        _eoses.remove(m.subscriptionId)?.complete();
      case NoticeMessage():
        print('NOTICE ${m.message}');
      default:
        print('mensaje ${m.runtimeType}');
    }
  }, onError: (Object e) => print('ERROR stream: $e'));

  // Perfil kind 0 + nota kind 1 de Ana, perfil de Beto.
  await publicar(
      relay,
      Event.sign(
          kind: 0,
          content: jsonEncode(
              {'name': 'ana-cli', 'about': 'cliente dart_nostr contra ndart'}),
          privateKey: ana.privateKey),
      'perfil ana');
  await publicar(
      relay,
      Event.sign(
          kind: 0,
          content: jsonEncode({'name': 'beto-cli'}),
          privateKey: beto.privateKey),
      'perfil beto');
  final nota = Event.sign(
      kind: 1,
      content: 'hola ndart, mate amargo desde dart_nostr',
      privateKey: ana.privateKey);
  await publicar(relay, nota, 'nota ana');

  // Suscribirse: historial de Ana.
  final historial = await pedir(relay, 'historial-ana',
      [Filter(authors: [ana.publicKey], kinds: [0, 1])]);
  print('historial trae la nota: '
      '${historial.any((e) => e.id == nota.id)}');

  // En vivo: suscripción abierta y Beto publica.
  _eventos['vivo'] = [];
  relay.subscribe([Filter(kinds: [1])], subscriptionId: 'vivo');
  await Future<void>.delayed(const Duration(milliseconds: 300));
  await publicar(
      relay,
      Event.sign(
          kind: 1,
          content: 'nota en vivo de beto',
          privateKey: beto.privateKey),
      'nota beto');
  await Future<void>.delayed(const Duration(milliseconds: 500));
  print('en vivo recibidas: ${_eventos['vivo']!.map((e) => e.content).toList()}');
  relay.closeSubscription('vivo');

  // Seguir kind 3: Ana sigue a Beto.
  await publicar(
      relay,
      Nip02.createFollowList(privateKey: ana.privateKey, follows: [
        FollowEntry(pubkey: beto.publicKey, relayUrl: url, petname: 'beto'),
      ]),
      'seguir ana->beto');
  final seguidos = await pedir(relay, 'seguidos',
      [Filter(authors: [ana.publicKey], kinds: [3])]);
  print('kind3 tags: ${seguidos.isEmpty ? [] : seguidos.first.tags}');

  // Búsqueda NIP-50 (el Filter del cliente no trae search: filtro crudo
  // armado con Nip50.createSearchFilter y sendRaw).
  final hallados = await pedir(relay, 'busqueda', const [],
      filtroCrudo: Nip50.searchTextNotes('MATE'));
  print('busqueda MATE hallo la nota: '
      '${hallados.any((e) => e.id == nota.id)}');

  // DM NIP-17: Ana -> Beto. Pedir 1059 sin auth dispara AUTH (NIP-42).
  final wrap = Nip17.createDirectMessage(
      senderPrivateKey: ana.privateKey,
      recipientPubkey: beto.publicKey,
      content: 'dm secreto de ana para beto');
  print('gift wrap kind=${wrap.kind} tags=${wrap.tags}');
  await publicar(relay, wrap, 'dm ana->beto');

  _auth = Completer<String>();
  _eventos['dm-beto'] = [];
  final c1 = Completer<void>();
  _eoses['dm-beto'] = c1;
  relay.subscribe([Nip17.dmFilter(beto.publicKey)],
      subscriptionId: 'dm-beto');
  final challenge =
      await _auth!.future.timeout(const Duration(seconds: 10));
  await c1.future.timeout(const Duration(seconds: 10));
  print('dm sin auth recibidos: ${_eventos['dm-beto']!.length}');

  final authEvento = Nip42.createAuthEvent(
      privateKey: beto.privateKey, challenge: challenge, relayUrl: url);
  final cAuth = Completer<OkMessage>();
  _oks[authEvento.id] = cAuth;
  relay.sendAuth(authEvento);
  final okAuth = await cAuth.future.timeout(const Duration(seconds: 10));
  print('AUTH beto OK=${okAuth.accepted} ${okAuth.message}');

  final dms = await pedir(
      relay, 'dm-beto-auth', [Nip17.dmFilter(beto.publicKey)]);
  if (dms.isNotEmpty) {
    final rumor = Nip17.unwrapDirectMessage(
        recipientPrivateKey: beto.privateKey, giftWrap: dms.first);
    print('dm descifrado kind=${rumor.kind} autor='
        '${rumor.pubkey.substring(0, 8)} contenido="${rumor.content}"');
    print('dm autor es ana: ${rumor.pubkey == ana.publicKey}');
  } else {
    print('dm descifrado: SIN DM');
  }

  await relay.disconnect();
  print('CLI dart_nostr contra ndart: FIN');
  exit(0);
}
