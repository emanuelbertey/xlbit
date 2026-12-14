# Conformidad NIP-01 — relay_nostr

Spec: `referencia/nips/01.md` (repo oficial nostr-protocol/nips,
102 archivos bajados en `referencia/nips/`, fuera de git).
SDK de referencia: rust-nostr MIT en `referencia/`.
Chequeado 2026-12-13 contra código + tests. Incluye lo fusionado
de NIP-12/16/20/33 (tags indexados, rangos de kinds, OK/CLOSED).

| Requisito (relay) | Estado | Evidencia |
|---|---|---|
| Evento: id/pubkey hex64 minúscula, sig hex128, kind 0..65535 | Cumple | `lib/evento.dart` validar(); test ws_test firma rota |
| Serialización id: escapes solo \n \" \\ \r \t \b \f, resto verbatim | Corregido 2026-12-13 (antes jsonEncode escapaba controles \uXXXX) | `Evento._escapar`; test/nip01_test.dart |
| Tags: array de uno o más strings | Corregido (tag vacío entraba) | validar(); nip01_test |
| Tags e/p/a convencionales; tags de una letra indexados, solo primer valor | Cumple | tabla event_tags (name,value,event_id); consulta_sql_test |
| Kinds regulares se guardan; reemplazables (0,3,10000-19999) solo el último; direccionables (30000-39999) por kind+pubkey+d; efímeros (20000-29999) no se guardan | Cumple | `AlmacenSqlite.guardar`; banco nip09 |
| Empate reemplazable: queda menor id | Cumple | guardar() ganaOtro; nip09_test |
| REQ reemplazable devuelve solo el último (SHOULD) | Cumple (los viejos se borran al guardar) | guardar() |
| Un solo endpoint WS, path no cambia comportamiento | Cumple | relay.dart upgrade en cualquier path |
| subscription_id no vacío, máx 64, independiente por conexión | Cumple | req_handler; sesion.clientes por ws |
| Filtros: AND entre condiciones, OR entre filtros, OR en listas | Cumple | consulta_sql + coincide; consulta_sql_test |
| Lista vacía no matchea nada (MUST) | Cumple | SQL `0` / coincide false; nip01_test + banco/nip01.py |
| ids/authors/#e/#p hex64 exacto (MUST) | Corregido (antes aceptaba prefijos) | limites.motivoFiltroInvalido; nip01_test, banco/nip01.py |
| Filtro #<una letra a-zA-Z> | Corregido (#ee se ignoraba y matcheaba todo) | limites.dart unsupported; nip01_test |
| kinds enteros 0..65535, since/until/limit enteros | Corregido (antes num truncado) | limites.dart |
| since <= created_at <= until | Cumple | consulta_sql, filtro.coincide |
| limit solo consulta inicial, últimos n, created_at DESC, id ASC en empate | Cumple (tope propio 1000 declarado NIP-11) | almacen.consultar |
| limit 0: sin guardados, EOSE, suscripción viva (MUST) | Cumple | nip01_test, banco/nip01.py |
| REQ nuevo mismo id reemplaza suscripción | Cumple; corregido: si el nuevo se rechaza, la vieja se baja | req_handler rechazar(); nip01_test |
| EVENT solo con subscription_id iniciado por el cliente (MUST) | Cumple | difusión solo a subs vivas |
| OK MUST en respuesta a EVENT, 4º parámetro siempre, prefijo máquina si false | Corregido (mal formado con id daba NOTICE) | evento_handler; nip01_test, banco/nip01.py |
| OK duplicate true si ya estaba | Cumple | guardar() false -> duplicate: |
| CLOSED MUST al rechazar REQ, con prefijo | Corregido (REQ sin filtros daba NOTICE) | req_handler; nip01_test |
| Prefijos estándar OK/CLOSED | Cumple salvo extensiones de otros NIP: auth-required (42/70), info (43) | handlers |
| EOSE tras guardados | Cumple (+ pista NIP-67 como 3er parámetro) | req_handler |
| NOTICE sin reglas | Cumple | relay.dart |
| Límites propios (mensaje, subs, filtros, limit, tags) | Permitido (MAY limitar), declarados en NIP-11 | limites.dart, relay.dart limitation |

## Sin cumplir / observaciones honestas

- `created_at` negativo se rechaza como invalid; la spec no lo
  prohíbe explícitamente, es decisión propia del relay.
- Efímero duplicado se difunde de nuevo con OK true sin prefijo
  `mute:` (la spec lo sugiere como ejemplo, no lo exige).
- Claves de filtro desconocidas se ignoran en vez de responder
  `unsupported:`; la spec lo muestra como ejemplo de CLOSED, no
  como MUST. Los #xx sí se rechazan desde esta corrección.
- No hay suite de conformidad externa; evidencia = tests propios
  Dart + banco Python por NIP.
