# Línea base SQL (para restar de los tests del relay completo)

Medida 2026-12-13 en esta VM con `dart run banco/bench_sql.dart`:
SQLite solo, sin red, sin WS, sin firma. Eventos sintéticos
(100 autores, kinds 1/7/6, 2 tags `t`, contenido ~120 caracteres).
Repetir el bench antes de comparar en otra máquina.

## Camino real del relay (`AlmacenSqlite.guardar` / `consultar`)

| Operación | Tabla | ops/s | ms/op |
|---|---|---|---|
| guardar (lote a 1.000) | 0→1k | 2.829 | 0,354 |
| guardar (lote a 10.000) | 1k→10k | 5.313 | 0,188 |
| guardar (lote a 50.000) | 10k→50k | 6.066 | 0,165 |
| consultar kinds[1] limit100 | 1k | 125 | 7,99 |
| consultar authors[1] | 1k | 233 | 4,30 |
| consultar ids[1] | 1k | 289 | 3,46 |
| consultar #t=tema7 | 1k | 276 | 3,62 |
| consultar kinds[1] limit100 | 10k | 24 | 41,6 |
| consultar authors[1] | 10k | 23,6 | 42,5 |
| consultar ids[1] | 10k | 23,7 | 42,2 |
| consultar #t=tema7 | 10k | 23,5 | 42,6 |
| consultar kinds[1] limit100 | 50k | 3,2 | 309 |
| consultar authors[1] | 50k | 3,3 | 307 |
| consultar ids[1] | 50k | 3,2 | 314 |
| consultar #t=tema7 | 50k | 3,1 | 319 |

**Lectura:** insertar es barato (~0,17–0,35 ms). `consultar` hoy
hace `SELECT *` de toda la tabla y filtra en Dart: cuesta lo mismo
pida 1 fila o 30.000, y crece lineal con la tabla (~4 ms cada
1.000 filas). Ese es el lag SQL dominante en cada `REQ`.

## Variantes de insert crudo (10.000 eventos)

| Variante | ops/s | ms/op |
|---|---|---|
| defecto (journal delete, índices) | 7.594 | 0,132 |
| WAL + synchronous NORMAL | 16.264 | 0,061 |
| WAL + synchronous FULL | 18.200 | 0,055 |
| sin índices | 10.310 | 0,097 |
| una transacción, defecto | 107.070 | 0,009 |
| una transacción, WAL+NORMAL | 84.063 | 0,012 |
| en memoria | 69.344 | 0,014 |

## Consulta indexada cruda de referencia (tabla 10.000)

`SELECT * FROM events WHERE pubkey = ?` (100 filas): **0,26 ms/op**
(3.831 ops/s) con índice; 3,08 ms/op sin índice. O sea: SQLite
responde el filtro en ~0,3 ms; los ~42 ms de `consultar` a 10k
son el escaneo completo + filtrado en Dart, no el motor SQL.

## Después: filtro en SQL (2026-12-13, misma VM y bench)

`consultar` ya no escanea: una SELECT indexada por filtro
(`lib/consulta_sql.dart`), tags `#x` por tabla `event_tags`
(name, value, event_id), índices compuestos
(pubkey/kind, created_at DESC, id ASC). Antes de esta corrida el
mismo bench dio 60–87 ms/op a 10k y 300–344 ms/op a 50k.

| Operación | Tabla | antes ms/op | después ms/op |
|---|---|---|---|
| consultar kinds[1] limit100 | 10k | 69,5 | 0,73 |
| consultar authors[1] (100 filas) | 10k | 59,4 | 0,82 |
| consultar ids[1] (1 fila) | 10k | 87,1 | 0,18 |
| consultar #t=tema7 (500 filas) | 10k | 60,5 | 4,65 |
| consultar kinds[1] limit100 | 50k | 323 | 0,51 |
| consultar authors[1] (500 filas) | 50k | 301 | 3,47 |
| consultar ids[1] (1 fila) | 50k | 309 | 0,10 |
| consultar #t=tema7 (2.500 filas) | 50k | 344 | 21,9 |
| consultar kinds[1] sin limit (30.000) | 50k | 343 | 187 |

Lo que queda es proporcional a filas devueltas (materializar
eventos en Dart), no al tamaño de la tabla. Costo: `guardar`
subió de ~0,20 a ~0,38 ms/op por indexar tags e índices
compuestos; sigue siendo chico contra la verificación Schnorr.

## Cómo restarla

- Publicar un evento: SQL ≈ 0,2 ms. Todo lo que la latencia OK
  supere eso es firma/verificación, WS, difusión y banco.
- `REQ` inicial: con el filtro en SQL, ~0,1–0,8 ms para
  consultas con limit/pocas filas, sin importar el tamaño de la
  tabla; si devuelve miles de filas, crece con las devueltas.
- Firma del banco Python (pura, sin librerías): ~80 ms/evento,
  se pre-firma antes de medir y no cuenta como relay.

## Ejemplo restado (escenario 20 usuarios × 10, 2026-12-13)

Relay completo: 200 eventos en 4,32 s = **46 ev/s**, latencia OK
media 2.185 ms (cola de la ráfaga). SQL de esos 200 inserts:
200 × 0,2 ms = 0,04 s, el 1% del total. El resto (~21 ms/evento
en serie) es verificación Schnorr en Dart + difusión WS, no SQL.
El lag SQL que sí importa es `consultar` en cada `REQ` (arriba).

## Pragmas y transacción (2026-12-13, docu sqlite.org + paquete sqlite3)

Aplicado en `lib/sqlite_pragmas.dart` + `lib/almacen_sqlite.dart`:
`journal_mode=WAL`, `synchronous=NORMAL` (en WAL sincroniza en
checkpoint, no por commit; corte de luz puede perder las últimas
transacciones, no corrompe), `busy_timeout=5000`, `guardar` en una
sola transacción, prepared statements persistentes en insert/existe,
`purgarExpirados` con chequeo previo (sin DELETE por REQ si no hay
expirados), `PRAGMA optimize` al cerrar.

Medido misma VM, antes/después (`dart run banco/bench_sql.dart`,
VM cargada por relojes concurrentes, números con ruido):

| Operación | antes ms/op | después ms/op |
|---|---|---|
| guardar lote a 1k | 2,195 | 0,887 |
| guardar lote a 10k | 1,289 | 0,564 |
| guardar lote a 50k | 1,096 | 0,584 |
| consultar ids[1] 10k | 0,118 | 0,053 |
| insert crudo defecto | 0,413 | — |
| insert crudo WAL+NORMAL | — | 0,079 |
| insert crudo WAL+FULL | — | 0,158 |

Probados sin mejora medible a 50k (`banco/bench_cache.dart`), no
aplicados: `cache_size=-64000`, `mmap_size=256MiB`,
`temp_store=MEMORY` (la base entra en cache del SO). `page_size`
no se tocó: solo aplica a bases nuevas o con VACUUM.

Escenario Python 20×10 tras el cambio: 200 eventos, 20/20, 0
errores, 2,67 s hasta recibir todos con la VM cargada (firma previa
del banco 29 s contra 14,8 s de la línea base). SQL restado:
200 × ~0,56 ms ≈ 0,11 s, ~4% del total; el resto es Schnorr/cola.
