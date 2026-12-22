# banco — usuarios simulados en Python

Python es el banco de pruebas de usuarios; el relay Dart es el
router a programar. Solo stdlib: cliente WebSocket propio sobre
socket y firma Schnorr BIP-340 en Python puro.

## Correr

Los tests levantan el relay con `NDART_ENGINE=dart`: miden la
conformidad completa del motor Dart. El ejecutable corre
nostr+c por defecto; para probar un NIP contra el motor C,
`NDART_ENGINE=nostr+c python3 banco/nipXX.py`.

```sh
python3 banco/escenario.py                 # levanta el relay Dart solo
python3 banco/escenario.py --usuarios 50 --mensajes 20
python3 banco/escenario.py --url ws://127.0.0.1:7777   # relay ya corriendo
python3 banco/nip02.py                      # seguir/dejar de seguir NIP-02, 2 usuarios
python3 banco/nip09.py                      # borrado NIP-09, 2 usuarios
python3 banco/nip10.py                      # hilo kind 1 root/reply + cita q, 4 usuarios
python3 banco/nip13.py                      # PoW NIP-13, defecto + RELAY_MIN_POW=12
python3 banco/nip40.py                      # expiración NIP-40, 2 usuarios
python3 banco/nip45.py                      # conteo NIP-45, 3 usuarios
python3 banco/nip50.py                      # búsqueda NIP-50
python3 banco/nip42.py                      # auth NIP-42
python3 banco/nip17.py                      # 1059 solo destinatario (NIP-17)
python3 banco/nipc7.py                      # chat kind 9, 4 usuarios (NIP-C7)
python3 banco/nipc0.py                      # fragmentos de código 1337 (NIP-C0)
python3 banco/limites.py                    # abuso: tamaño/subs/filtros
python3 banco/escenario10.py                # 10 usuarios: notas+NIP-50/45/42/17+benchmark
python3 banco/benchmark_todo.py             # benchmark por todo: notas/chat/artículos/grupo/DM/búsqueda/conteo/auth
python3 banco/nip22.py                      # comentarios kind 1111 raíz/padre, 4 usuarios
python3 banco/nip23.py                      # artículos kind 30023/30024, 3 usuarios
python3 banco/nip29.py                      # grupo privado/invitación/moderator, 3 usuarios
python3 banco/nip44.py                      # vectores oficiales NIP-44 v2
python3 banco/nip92.py                      # adjuntos imeta NIP-92, 3 usuarios
python3 banco/nip71.py                      # video NIP-71, 3 usuarios
python3 banco/correr_todos.py               # todos, uno por NIP, en orden
python3 banco/nip62.py                      # vanish NIP-62
python3 banco/nip67.py                      # pista EOSE NIP-67
python3 banco/nip43.py                      # acceso NIP-43 (invite/join/leave)
python3 banco/nip77.py                      # negentropy NIP-77 have/need
python3 banco/nip86.py                      # gestión NIP-86 JSON-RPC NIP-98
python3 banco/nip98.py                      # autorización HTTP 27235: válido/401s, no se publica por WS
python3 banco/nip56.py                      # reportes kind 1984 NIP-56, 3 usuarios
python3 banco/nip58.py                      # insignias NIP-58, 4 usuarios
python3 banco/nip57.py                      # zaps NIP-57: receipt 9735 BOLT11, splits, 5 usuarios
python3 banco/nip59.py                      # gift wrap NIP-59: 1059/21059, sello 13, borrado
python3 banco/nip38.py                      # estados NIP-38, 3 usuarios
python3 banco/nip53.py                      # actividades en vivo NIP-53, 4 usuarios
python3 banco/nip84.py                      # destacados NIP-84, 4 usuarios
python3 banco/nip99.py                      # clasificados NIP-99, 3 usuarios
python3 banco/nip75.py                      # objetivos de zap NIP-75, 3 usuarios
python3 banco/nip89.py                      # manejadores de app NIP-89, 4 usuarios
python3 banco/nip39.py                      # identidades externas NIP-39, 3 usuarios
python3 banco/nip12.py                      # tag genérico #<letra> NIP-12, 3 usuarios
python3 banco/nip37.py                      # borradores 31234/1234/10013 solo dueño NIP-37, 3 usuarios
python3 banco/nip36.py                      # content-warning NIP-36, 3 usuarios
python3 banco/nip31.py                      # resumen alt NIP-31, 3 usuarios
python3 banco/nip34.py                      # git NIP-34: repo/patch/PR/issue/estados, 3 usuarios
python3 banco/nip85.py                      # aserciones de confianza NIP-85, 4 usuarios
python3 banco/nip46.py                      # firma remota NIP-46, 4 usuarios
python3 banco/nip47.py                      # Wallet Connect NIP-47, 4 usuarios
python3 banco/nip33.py                      # direccionables NIP-33 por coordenada, 3 usuarios
dart run banco/bench_sql.dart              # línea base SQLite sola
dart run banco/bench_difusion.dart         # difusión: coincide × suscripciones
dart run banco/bench_difusion_subids.dart  # difusión: jsonEncode por subId vs prefijo
dart run banco/bench_serializar.dart       # serializar p/ id: camino rápido vs runa por runa
dart run banco/bench_difusion_abusiva.dart # difusión abusiva: filtros de 1.000 valores/search
dart run banco/bench_difusion_search.dart  # search términos distintos x200/x2000: índice n-gramas
dart run banco/bench_indice_trigramas.dart # contains vs armar bitset de n-gramas por evento
dart run banco/bench_schnorr_vs.dart       # Schnorr propia vs bip340/dostr (dev)
dart run banco/bench_borrado_masivo.dart   # kind 5 con 1.000 ids: borrado NIP-09 por lote
dart run banco/bench_neg_open.dart         # perfil NEG-OPEN 50k: SQL vs hex vs sesión vs reconcile
dart run banco/bench_validar.dart          # validarSinFirma: escaneo hex manual vs RegExp por EVENT
dart run banco/bench_transaccion.dart      # BEGIN/COMMIT + INSERT tags preparados vs execute por evento
dart run banco/bench_cadena_validacion.dart # validadores "donde aparezca": guarda por nombre de tag vs ~12 escaneos/EVENT
python3 banco/difusion_ws.py               # difusión WS: 40 subs × eventos, entregas/s
python3 banco/bench_consumidor_lento.py    # consumidor lento: cola de salida acotada, RSS
python3 banco/bench_req_memoria.py         # REQ limit=1000 de eventos de 90 KB sin leer: RSS
python3 banco/bench_filtro_crudo.py        # relleno en clave desconocida de filtro: no retener el crudo, RSS
python3 banco/bench_filtros_repetidos.py   # mismo filtro x10 en REQ/COUNT: deduplicar entre filtros
python3 banco/bench_difusion_kinds.py      # difusión indexada por kind: 18.000 filtros ajenos, ráfaga kind 1
dart run banco/bench_req_tandas.dart       # REQ limit=1000: materializar textos vs ids+tandas
dart run banco/bench_verificar.dart        # verificarFirma sola: costo dominante de aceptar un EVENT
python3 banco/bench_cola_utf8.py           # cola de salida en bytes UTF-8, no caracteres (CJK)
python3 banco/bench_busqueda.py            # search NIP-50: índice FTS5 trigramas vs escaneo
python3 banco/bench_invitaciones.py        # acuñación 28935 anónima: una viva/conexión + techo claims
python3 banco/bench_auth_muchas.py         # AUTH NIP-42: tope de pubkeys autenticadas por conexión
python3 banco/bench_http_ips.py            # HTTP rotando IP: poda de cubetas amortizada, REQ honesto
python3 banco/bench_embebido.py            # duplicado de repost kind 6: firma embebida cacheada vs re-verificar
```

Escenario: N usuarios en paralelo, cada uno con clave propia, se
suscribe (`REQ` kinds[1]), todos publican a la vez (eventos
pre-firmados, la firma del banco no cuenta como relay) y cada uno
debe recibir los eventos de todos. Reporta latencia OK
(media/p50/p95/max), throughput y errores.

## Archivos

| Archivo | Qué hace |
|---|---|
| `claves.py` | claves Nostr + firma BIP-340 pura |
| `evento.py` | evento NIP-01 firmado |
| `ws_cliente.py` | cliente WS stdlib (handshake + frames) |
| `usuario.py` | usuario simulado: suscribe, publica, mide |
| `escenario.py` | escenario concurrente + reporte |
| `escenario10.py` | 10 usuarios: notas, NIP-50/45/42, DM NIP-17, benchmark |
| `benchmark_todo.py` | benchmark integral: notas/chat/artículos/grupo/DM/búsqueda/conteo/auth, SQL restada |
| `nip44.py` | NIP-44 v2 puro (ECDH+HKDF+ChaCha20+HMAC), vectores oficiales |
| `dm.py` | DM NIP-17/59: rumor 14 + sello 13 + gift wrap 1059 |
| `bench_sql.dart` | línea base SQLite sin red ni firma |
| `bench_difusion.dart` | difusión en vivo: 50 clientes × 20 subs, ms/evento |
| `bench_difusion_subids.dart` | difusión con 1.000 subIds distintos: jsonEncode entero vs prefijo |
| `bench_serializar.dart` | serialización p/ id (hilo principal): actual vs anterior runa por runa |
| `bench_difusion_abusiva.dart` | difusión abusiva: 200 filtros × 1.000 valores, search 32 KiB |
| `bench_difusion_search.dart` | difusión search: términos distintos x200/x2000, ms/evento |
| `bench_indice_trigramas.dart` | escaneo contains vs bitset uni/bi/trigramas por evento |
| `bench_schnorr_vs.dart` | verificar BIP-340: propia vs bip340 0.3.1 y dostr_secp256k1 0.1.0 (dev, Dart puro) |
| `limites.py` | cliente abusivo vs topes del relay, con tiempos |
| `bench_futuro.py` | created_at año 9999: pin de feed y perfil envenenado vs tope 900 s |
| `LINEA_BASE_SQL.md` | números SQL para restar de los tests |
| `correr_todos.py` | runner: un test por NIP, de a uno, resumen y exit |
| `relay_local.py` | levanta relay Dart temporal + cliente base |
| `negentropy_proto.py` | espejo Python del núcleo Negentropy V1 |
| `nipXX.py` | un test por NIP, sin mezclar (01,02,09,10,13,17,18,19,22,23,24,25,28,29,30,34,35,36,37,38,39,40,42,43,44,45,46,47,50,32,51,52,53,54,56,58,59,38,62,67,68,70,71,77,78,84,85,86,88,94,92,98,99,75,c7) |
