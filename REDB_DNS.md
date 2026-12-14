# redb para el DNS/router — idea para más adelante

Anotado 2026-12-13 por Emanuel: redb queda para más adelante, en el
DNS/router firmado, no en el relay Nostr.

## Por qué ahí sí

- El registro del router es clave-valor natural: clave = identidad
  (pubkey / nombre), valor = registro firmado (A/AAAA/TXT estilo pkarr).
- redb (cberner/redb, Rust puro): B-trees copy-on-write, API tipo
  BTreeMap, claves ordenadas, `get`, `range(desde..hasta)`, iteración
  ordenada/reversa, `first`/`last`. Sin SQL: buscar por otro campo
  exige tabla índice con clave compuesta `(campo, id)` y range scan.
- Prefijos: `range()` y cortar cuando termina el prefijo.

## Por qué no en el relay

- SQLite con índices ya resuelve autor/kind/tiempo/tags; medido en
  `banco/LINEA_BASE_SQL.md`.
- Un clave-valor solo aportaría caché de eventos calientes o
  contadores, a costa de otra base que mantener consistente.

## Estado

- Idea parqueada. No implementar sin orden expresa de Emanuel.
- Relacionado: NIP-65/66 también apartados por criticidad, solo con
  orden expresa.

## Para después (orden de Emanuel 2026-12-13 23:23 -03)

- NIP-65: lista de relays del usuario (kind 10002).
- NIP-66: descubrimiento/monitoreo de relays (kind 30166).
- NIP-0A pakrr (PR nostr-protocol/nips#2582, abierto): pkarr adaptado a
  resolver registros k265, DHT + gateway HTTP.

Los tres se desarrollan aparte solo con orden expresa de Emanuel, por
criticidad de identidad/llave y publicación. No implementar ni publicar
nada afuera hasta esa orden.
