/// Pedido de borrado NIP-09: evento kind 5 con tags `e` (ids) y
/// `a` (coordenadas kind:pubkey:d de reemplazables/direccionables).
/// Solo parsea; aplicar el borrado es del almacén.
library;

import 'evento.dart';

class Coordenada {
  const Coordenada(this.kind, this.pubkey, this.d);
  final int kind;
  final String pubkey;
  final String d;

  bool get esReemplazable =>
      kind == 0 || kind == 3 || (kind >= 10000 && kind < 20000);
  bool get esDireccionable => kind >= 30000 && kind < 40000;

  /// En reemplazables el `d` no identifica: se normaliza a vacío.
  String get dNormalizado => esDireccionable ? d : '';
}

class Borrado {
  Borrado(this.ids, this.coordenadas);
  final List<String> ids;
  final List<Coordenada> coordenadas;

  static final _hex64 = RegExp(r'^[0-9a-f]{64}$');

  /// Tags mal formados se ignoran, como en rust-nostr.
  factory Borrado.desdeEvento(Evento e) {
    final ids = <String>[];
    final coordenadas = <Coordenada>[];
    for (final t in e.tags) {
      if (t.length < 2) continue;
      if (t[0] == 'e' && _hex64.hasMatch(t[1]) && t[1] != e.id) {
        ids.add(t[1]);
      } else if (t[0] == 'a') {
        final c = _coordenada(t[1]);
        if (c != null) coordenadas.add(c);
      }
    }
    return Borrado(ids, coordenadas);
  }

  static Coordenada? _coordenada(String valor) {
    final i1 = valor.indexOf(':');
    if (i1 <= 0) return null;
    final i2 = valor.indexOf(':', i1 + 1);
    if (i2 < 0) return null;
    final kind = int.tryParse(valor.substring(0, i1));
    final pubkey = valor.substring(i1 + 1, i2);
    if (kind == null || kind < 0 || kind > 65535) return null;
    if (!_hex64.hasMatch(pubkey)) return null;
    // El d puede contener ':'; todo lo que sigue es suyo.
    return Coordenada(kind, pubkey, valor.substring(i2 + 1));
  }
}
