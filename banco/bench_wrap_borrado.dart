/// Costo en el hilo principal de `estaBorrado` para un gift
/// wrap 1059 con muchos destinatarios `p`: la tumba NIP-59 es
/// del destinatario, así que hay que probar cada `p` contra
/// `borrados_id`. Con un SELECT preparado por `p`, un wrap con
/// ~1.800 `p` (lo que entra en el mensaje de 128 KiB) pagaba
/// ~1.800 selects en el handler, repetible con el duplicado
/// exacto que saltea Schnorr. Ahora se traen las tumbas de ese
/// id por la PK (tope 65; normalmente cero o una) y se cruzan
/// con los `p` en Dart — solo con más de 64 tumbas sembradas
/// para el mismo id se prueba por lotes `IN` de 500.
/// Uso: dart run banco/bench_wrap_borrado.dart
library;

import 'dart:io';

import 'package:relay_nostr/almacen_sqlite.dart';
import 'package:relay_nostr/evento.dart';

import 'bench_sql.dart' show hexDe, medirMs;

Evento wrap(int destinatarios, {String? ultimo}) => Evento(
      id: hexDe('wrap-$destinatarios-${ultimo ?? 'sin-tumba'}'),
      pubkey: hexDe('clave-descartable'),
      createdAt: 1700000000,
      kind: 1059,
      tags: [
        for (var i = 0; i < destinatarios - 1; i++)
          ['p', hexDe('destinatario-$i')],
        ['p', ultimo ?? hexDe('destinatario-ultimo')],
      ],
      content: 'payload',
      sig: hexDe('sig-w') + hexDe('sig2-w'),
    );

Future<void> main() async {
  final dir = await Directory.systemTemp.createTemp('bench_wrap_borrado');
  final almacen = AlmacenSqlite.abrir('${dir.path}/relay.db');
  // Base con algo de historia, como un relay en uso.
  for (var i = 0; i < 20000; i++) {
    almacen.guardar(Evento(
      id: hexDe('evento-$i'),
      pubkey: hexDe('autor-${i % 100}'),
      createdAt: 1700000000 + i,
      kind: 1,
      tags: const [
        ['t', 'nostr'],
      ],
      content: 'contenido $i',
      sig: hexDe('sig-$i') + hexDe('sig2-$i'),
    ));
  }

  for (final n in [1, 100, 1800]) {
    final w = wrap(n);
    for (var i = 0; i < 200; i++) {
      almacen.estaBorrado(w);
    }
    final ms = medirMs(() => almacen.estaBorrado(w), 2000);
    print('estaBorrado wrap $n p sin tumba: '
        '${(ms * 1000).toStringAsFixed(1)} µs/op');
  }

  // Corrección: tumba del último destinatario (el peor lugar
  // para el escaneo) bloquea; tumba de un ajeno no.
  final destinatario = hexDe('destinatario-que-borro');
  final w = wrap(1800, ultimo: destinatario);
  almacen.guardar(w);
  final motivo = almacen.aplicarBorrado(Evento(
    id: hexDe('borrado-wrap'),
    pubkey: destinatario,
    createdAt: 1700001000,
    kind: 5,
    tags: [
      ['e', w.id],
    ],
    content: '',
    sig: hexDe('sig-b') + hexDe('sig2-b'),
  ));
  final bloqueado = almacen.estaBorrado(w) && !almacen.guardar(w);
  final ajeno = wrap(1800, ultimo: hexDe('otro-destinatario'));
  // Mismo id que w pero p distintos no se puede: el id es hash
  // de los tags. El ajeno es otro wrap sin tumba alguna.
  final libre = !almacen.estaBorrado(ajeno);
  print('corrección: borrado=$motivo tumba-último-p bloquea=$bloqueado '
      'sin tumba libre=$libre');
  await dir.delete(recursive: true);
}
