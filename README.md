# xlbit

Capa de casa sobre **ndart**: el motor del relay vive en el
paquete [ndart](https://github.com/emanuelbertey/ndart)
(declarado en `pubspec.yaml`, se baja de GitHub) y este repo
solo agrega lo de correrlo en casa: asistente `config_cli`
que pregunta dirección y token DuckDNS, actualización de IP
cada 30 minutos, `wss://` vía Caddy empaquetado con
certificado DNS-01 de lego, apertura de puertos UPnP con
caída 443 → 8443, y ventana CLI que no se cierra sola en
Windows. El banco Python de usuarios simulados (`banco/`)
también vive acá.

La lista de NIP de abajo es la del motor Dart de ndart. Las
mejoras del motor se hacen en ndart y llegan acá solas al
actualizar la dependencia; para desarrollo local, un
`pubspec_overrides.yaml` (fuera de Git) puede apuntar ndart
a la copia de al lado (`path: ../ndart`).

## El motor: nostr+c por defecto, Dart de respaldo

Como ndart, xlbit corre por defecto el motor **nostr+c**
(escrito en C, vía FFI): la libnostrc precompilada ya viene
incluida en el build de Windows (verificada por sha256 al
compilar; en la máquina no se compila ni se descarga nada) y
guarda sus datos en `<ruta_sqlite>.nostrc/`. Se elige con
`[engine] name = "nostr+c" | "dart"` en `relay.toml` (o la
variable `NDART_ENGINE`). Si la libnostrc no está para la
plataforma o el cifrado ChaCha20 de la base está activo (el
motor C no cifra su almacén), cae solo al motor Dart +
SQLite con aviso en el log: nunca deja de arrancar por el
motor. El artifact de Windows trae solo dos DLL con nombre
claro: `libnostrc.dll` junto al exe y `sqlite3mc.dll` en
`lib/`; sin DLLs con nombre hash ni la lib nativa de
secp256k1/yyjson del motor Dart (sin ella ese motor usa su
implementación Dart pura, más lenta pero con el mismo
comportamiento). Los dos motores guardan datos separados y no leen
los eventos del otro. La consola interactiva y la
publicación propia NIP-65/66 (`auto_push`) son del motor
Dart: con nostr+c no corren y el log lo avisa. La capa de
casa (DuckDNS, Caddy, lego, UPnP, asistente) corre igual
con los dos motores, y la identidad y los datos de
`[servidor]` (nombre/descripción solo si están escritos en
el TOML) pasan al motor C.

## El motor Dart (ndart)

Software `spacebit`, versión `0.0.1` (así se declara en NIP-11:
`name: ndart`, `software: spacebit`, `version: 0.0.1`; el nombre
visible se puede cambiar por NIP-86).

Relay Nostr mínimo pero real en Dart:

- **NIP-01** por WebSocket
  (`EVENT`/`REQ`/`CLOSE` → `OK`/`EVENT`/`EOSE`/`NOTICE`)
- **NIP-20** (resultados de comando, hoy texto de NIP-01: todo
  `EVENT` recibe `OK` de 4 parámetros —`true` con mensaje vacío
  o `duplicate:`, `false` con prefijo máquina estandarizado
  `duplicate|pow|blocked|rate-limited|invalid|restricted|mute|
  error`, más `auth-required` de NIP-42— y el `REQ` rechazado
  recibe `CLOSED` con el mismo formato, `unsupported:`/`error:`;
  en `test/nip20_test.dart` y `banco/nip20.py`)
- **NIP-02** (lista de seguidos kind 3 reemplazable: tag `p` hex64
  sin repetir, relay hint ws/wss y petname opcionales, `content`
  vacío o JSON histórico de relays read/write; forma inválida se
  rechaza y no pisa la lista válida, filtro `#p`)
- **NIP-03** (atestación OpenTimestamps kind 1040: `e` único con el
  id sellado y relay hint ws(s) opcional, `k` único con su kind y
  `content` con el `.ots` completo en base64 canónico, parseado
  entero en el relay —magia, versión 1, digest sha256 igual al id
  del `e`, árbol de operaciones sin bytes sobrantes y al menos una
  atestación de Bitcoin con su altura; solo pendientes no alcanza,
  con pendientes además de la de Bitcoin entra porque sin
  pendientes es SHOULD—; verificar el compromiso contra la cadena
  de Bitcoin es del cliente con su nodo, el relay no descarga
  nada; forma inválida se rechaza y no se guarda, se sirve por
  `#e`/`#k`)
- **NIP-04** (DM cifrado legacy kind 4, deprecado en favor de
  NIP-17: un solo `p` destinatario, `e` anterior opcional,
  `content` `<base64 cifrado>?iv=<base64 iv>` validado sin
  descifrar, sin tags que filtren metadatos; se guarda pero
  solo se sirve —en vivo, REQ, COUNT y NEG— a autor o
  destinatario autenticados NIP-42, como pide el aviso de
  seguridad de la spec; pedirlo sin auth es auth-required)
- **NIP-05** (identificador DNS `nip05` en kind 0 y en la ficha
  31990: `<local-part>@<domain>` con local-part solo
  `a-z0-9-_.` sin punto al borde ni doble, dominio hostname
  real sin puerto/ruta/IP, raíz `_@domain`, vacío retira;
  verificar el `.well-known/nostr.json` es del cliente, el
  relay no descarga nada; forma inválida se rechaza y no pisa
  el perfil válido)
- **NIP-06** (derivación de clave desde frase mnemónica BIP39 +
  BIP32 `m/44'/1237'/<cuenta>'/0/0` en `lib/nip06.dart` +
  `lib/palabras_bip39.dart`, solo lista inglesa, checksum y
  cantidad validados, ida y vuelta entropía↔frase; es librería
  de cliente para recuperar una clave derivada así —la spec lo
  marca `unrecommended`, preferir un `nsec` suelto—, el relay
  nunca ve la frase y por eso no se declara en `supported_nips`;
  vectores oficiales en `test/nip06_test.dart` y `banco/nip06.py`)
- **NIP-07** (capacidad `window.nostr` de navegador como interfaz
  `VentanaNostr` en `lib/nip07.dart`: `getPublicKey` hex y
  `signEvent` que agrega id/pubkey/sig BIP-340 sin exponer la
  privada, `nip44` encrypt/decrypt opcional con el v2 del
  proyecto y `nip04` ausente —opcional y deprecado, sin AES en
  Dart no se finge—; es librería de cliente/firmante, el relay
  recibe el evento ya firmado por WebSocket; en
  `test/nip07_test.dart` y `banco/nip07.py`)
- **NIP-55** (firmante Android en `lib/nip55.dart`: solicitud/
  resultado validados por la tabla de métodos —`get_public_key`
  con `permissions`, `sign_event`, `nip44` encrypt/decrypt,
  `decrypt_zap_event`—, los tres transportes (Intent
  `nostrsigner:` + extras, Content Resolver
  `content://<package>.<TYPE>` solo con permiso recordado,
  web con `callbackUrl` y gzip `Signer1`), rechazo del usuario
  distinto de fallo del firmante, y firmante local que firma
  BIP-340/cifra NIP-44 sin exponer la privada; `nip04` y el
  `anon` del zap no se fingen —sin AES en Dart—; es librería de
  cliente/firmante, el relay recibe el evento ya firmado por
  WebSocket; en `test/nip55_test.dart` y `banco/nip55.py`)
- **NIP-25** (reacciones kind 7 `+`/`-`/emoji/`:shortcode:` con tag
  `emoji`, `e` obligatorio + `p`/`a`/`k`; externa kind 17 con
  `k`+`i`; forma inválida se rechaza y no se guarda)
- **NIP-18** (reposts kind 6 de notas kind 1 y genérico kind 16 con
  `k`/`a`; el JSON embebido tiene que verificar firma y coincidir
  con el tag `e`/`p`/`k`, quote repost con tag `q` validado en
  cualquier kind; forma inválida se rechaza y no se guarda)
- **NIP-22** (comentarios kind 1111: raíz en mayúsculas `E`/`A`/`I`
  con `K`/`P`, padre en minúsculas `e`/`a`/`i` con `k`/`p`,
  primer nivel raíz=padre, respuesta padre k=1111, externo
  `I`/`K=web`, nunca sobre kind 1 —eso es NIP-10—; forma
  inválida se rechaza y no se guarda, hilo por `#A`/`#E`/`#I`)
- **NIP-23** (artículos kind 30023 direccionables con `d` editable,
  `title`/`summary`/`image`/`published_at`/`t` validados, borrador
  30024; reemplazo por autor+`d`, filtros `#d`/`#t`)
- **NIP-29** (grupos gestionados: create 9007 —creador admin—,
  put/remove 9000/9001, edit-metadata 9002, delete-event 9005,
  create-invite 9009 de un solo uso con el código guardado solo
  como hash y nunca difundido, pins 9010, join/leave 9021/9022;
  el relay firma metadata 39000/39001/39002/39003 y pins 39005;
  roles `admin`/`moderator`; privado/restringido/oculto/cerrado y
  `supported_kinds` enforced en REQ/COUNT/negentropy/difusión;
  sin subgrupos ni LiveKit, opcionales en la spec; un `h` sin
  grupo creado sigue siendo canal abierto NIP-C7)
- **NIP-10** (notas kind 1 e hilos: `e` marcado root/reply, `p` de
  involucrados, cita `q`; el relay guarda/difunde/filtra por
  `#e`/`#q`/`#p`)
- **NIP-09**
  (borrado kind 5 por tags `e`/`a`, solo el autor, con tumbas en
  SQLite para que lo borrado no resucite)
- **NIP-11** (info + CORS)
- **NIP-12** (consulta por tag genérico `#<una letra>`, mayúscula
  incluida: OR entre valores, AND entre letras, valor exacto en
  SQLite indexado y en difusión en vivo y COUNT; `#xx` se rechaza
  con `CLOSED unsupported`)
- **NIP-40** (tag `expiration`: lo vencido no entra, deja de servirse
  y se purga de SQLite)
- **NIP-45** (`COUNT` exacto en SQLite, OR
  entre filtros sin duplicar, `approximate: false`, rechazo con
  `CLOSED`; no es suscripción)
- **NIP-50** (`search` por contenido,
  todos los términos, orden por relevancia)
- **NIP-42** (auth con
  desafío, kind 22242)
- **NIP-17** (kind 1059 solo se sirve a su
  destinatario autenticado: REQ, COUNT y difusión en vivo)
- **NIP-44** (cifrado v2 completo en Dart propio, `lib/nip44.dart` +
  `lib/chacha20.dart`: ECDH + HKDF + padding + ChaCha20 + HMAC,
  prefijo extendido de 6 bytes desde 65536; es librería de
  cliente para cifrar antes de publicar, el relay no descifra DM
  ajenos; vectores oficiales en `test/nip44_test.dart` y
  `banco/nip44.py`)
- **NIP-49** (clave privada cifrada con contraseña `ncryptsec`
  en `lib/nip49.dart`: contraseña normalizada NFKC propia
  —`lib/normalizacion_nfkc.dart` + tablas Unicode 15.0
  generadas por `banco/generar_nfkc.py`, verificada contra
  Python en todos los codepoints—, clave simétrica scrypt
  propio `lib/scrypt.dart` (logN 16 por defecto, tope 20 =
  1 GiB también al descifrar, un logN inflado no tumba el
  proceso) y XChaCha20-Poly1305 propio
  `lib/xchacha20_poly1305.dart` con el byte de seguridad como
  AAD; es librería de cliente, el relay nunca ve clave ni
  contraseña y el ncryptsec no se publica; vector oficial y
  ejemplo NFKC de la spec en `test/nip49_test.dart` y
  `banco/nip49.py`)
- **NIP-19** (entidades bech32 completas en `lib/nip19.dart` +
  `lib/bech32.dart`: codificar/decodificar npub, nsec, note y
  nprofile/nevent/naddr/nrelay con TLV, TLV desconocido ignorado;
  es librería de cliente para mostrar/compartir, en el protocolo
  van hex; vectores oficiales en `test/nip19_test.dart` y
  `banco/nip19.py`)
- **NIP-21** (URI `nostr:` en `lib/nip21.dart` sobre NIP-19:
  armar/parsear `nostr:npub1…`/`nprofile`/`nevent`/`naddr`/
  `note` —y `nrelay` deprecado— con checksum y forma validados,
  normalizada a minúsculas, sin `//` ni ruta/query/fragmento;
  `nsec` se rechaza siempre, una clave privada nunca va en un
  enlace compartible; es librería de cliente para enlazar desde
  páginas/apps —`rel="alternate"`/`rel="me"` de la spec—, el
  relay no la exige en el `content` y una mención inválida en
  una nota es texto libre, tratarla es del cliente lector
  NIP-27; ejemplos de la spec en `test/nip21_test.dart` y
  `banco/nip21.py`)
- **NIP-27** (referencias en el texto, `lib/referencias_texto.dart`
  sobre NIP-21: extraer las URI `nostr:` válidas del `content`
  legible —kind 1, 30023— con su posición, tags sugeridos sin
  repetir para notificar (`p` perfil, `q` NIP-18 evento/
  coordenada `naddr`, `nrelay` sin tag) y reemplazo para el
  cliente lector; código pelado sin `nostr:`, checksum tocado,
  `nsec` o letra pegada no es referencia y queda texto libre;
  los tags son opcionales —sin ellos la mención vale y no
  notifica— y el relay no rechaza menciones inválidas: guarda/
  difunde y sirve por `#p`/`#q`; ejemplo de la spec en
  `test/nip27_test.dart` y `banco/nip27.py`)
- **NIP-08** (menciones legadas `#[index]`, deprecado en favor
  de NIP-27, `lib/menciones_legadas.dart`: extraer/reemplazar
  solo si el index apunta a un tag `e`/`p` hex64 —fuera de
  rango, otro tag, ceros a la izquierda o index enorme quedan
  texto normal, sin reemplazo— y creador que reusa el tag igual
  sin duplicar; es librería de cliente, el relay no rechaza
  menciones inválidas: guarda/difunde y sirve por `#p`/`#e`;
  en `test/nip08_test.dart` y `banco/nip08.py`)
- **NIP-70** (protegido tag `["-"]`: solo lo publica su autor
  autenticado vía NIP-42, si no `AUTH` + `auth-required`; un
  repost kind 6/16 no puede embeberlo)
- **NIP-62** (vanish kind 62: `ALL_RELAYS` o URL propia borra todo lo
  del autor hasta su `created_at` + gift wraps 1059 dirigidos, con
  tumba anti-rebroadcast)
- **NIP-65** (lista de relays kind 10002 reemplazable: tags
  `r` URL ws(s) sin repetir con marcador `read`/`write`
  opcional —sin marcador, ambos— y content vacío; forma
  inválida se rechaza y no pisa la válida. Servir/validar
  siempre; la publicación de la lista propia del relay
  hacia afuera solo con `[publicacion] auto_push = true`)
- **NIP-66** (monitoreo: descubrimiento 30166 direccionable
  con `d` = URL del relay o pubkey hex64, `rtt-open/read/
  write` en ms, `n` clearnet/tor/i2p/loki, `T` tipo, `N`
  NIPs, `R` requisitos con `!` para falsos, `t`/`k`/`g`/`l`,
  content vacío o JSON NIP-11; anuncio de monitor 10166 con
  `frequency`, `timeout` por chequeo, `c` en minúscula y
  `g`; forma inválida se rechaza. El auto-monitoreo propio
  solo se publica con `auto_push = true`)
- **NIP-67** (pista EOSE `finish`/`more`/`auth`,
  con `AUTH` antes del EOSE si hay 1059 ocultos)
- **NIP-43** (acceso:
  invitación 28935 —una viva por conexión y techo de 1.000 claims
  pendientes, `RELAY_MAX_CLAIMS_PENDIENTES`—, join 28934 con claim,
  leave 28936; el relay firma
  lista 13534, alta 8000, baja 8001 y roles 33534 con tag `-`, `self`
  en NIP-11)
- **NIP-77** (negentropy: `NEG-OPEN`/`NEG-MSG`/`NEG-CLOSE`/
  `NEG-ERR`, reconciliación have/need, tope 50.000 registros)
- **NIP-86** (gestión JSON-RPC HTTP en la misma URI, 32 métodos,
  autorización NIP-98 de admin — identidad del relay o `RELAY_ADMINS` —,
  401 sin admin; bans, allowlist, kinds, claims, roles, nombre/icono,
  blockip)
- **NIP-98** (autorización HTTP kind 27235 en `lib/autorizacion_http.dart`,
  usada por el RPC NIP-86: `content` vacío, un solo `u`/`method`/
  `payload`, `u` = URL del pedido con path y query —variantes ws/http
  del relay—, `method` exacto en mayúsculas, `payload` SHA-256 del
  cuerpo obligatorio, ±60 s; publicar el 27235 por WebSocket se
  rechaza para no difundir un token válido)
- **NIP-13** (prueba de trabajo: dificultad = bits cero iniciales
  del id, tag `nonce` con dificultad comprometida; el relay
  exige mínima solo si se configura `RELAY_MIN_POW`, por defecto
  0 = no exige, rechazo `OK pow:`, `min_pow_difficulty` en
  NIP-11)
- **NIP-14** (asunto de nota kind 1: un solo tag `subject` con
  valor de una sola línea, para listas de hilos tipo correo;
  replicarlo con `Re:` al responder es del cliente y que mida
  menos de 80 caracteres es recomendación, no límite —más
  largo entra—; el `subject` de otros kinds, p. ej. NIP-34,
  no se toca; forma inválida se rechaza y no se guarda)
- **NIP-15** (mercado: puesto 30017/producto 30018/subasta 30020
  direccionables con `d` = `id` del JSON —name/currency,
  zonas de envío con id único/costo ≥0/regiones, precio ≥0,
  `quantity` int o null=ilimitado, imágenes http(s), specs
  pares, categorías `t` sin repetir, `starting_bid` int y
  `duration` >0—, vidriera 30019 con `ui`/`merchants` hex64,
  oferta 1021 con un `e` y monto en sats entero positivo y
  confirmación 1022 con dos `e` —oferta y subasta— y status
  accepted/rejected/pending/winner; el checkout cifrado
  kind 4 no lo puede leer el relay y zona elegida/no editar
  tras ofertas/firma del comerciante son del cliente;
  forma inválida se rechaza y no se guarda)
- **NIP-16** (tratamiento por rango, hoy texto de NIP-01: regular
  se guarda, reemplazable 10000–19999 y 0/3 pisa al anterior del
  mismo autor+kind, efímero 20000–29999 se difunde en vivo y no
  se guarda, direccionable 30000–39999 reemplaza por autor+kind+`d`;
  probado por WebSocket/SQLite en `test/nip16_test.dart` y
  `banco/nip16.py`)
- **NIP-51** (listas: estándar reemplazables mute 10000/pinned
  10001/bookmarks 10003/DM relays 10050/etc. y sets
  direccionables follow 30000/relay 30002/bookmark 30003/
  curation/mute 30029/kind-mute 30007 con `d`=kind/starter
  packs 39089; ítems públicos validados por kind, privados
  cifrados en `content` —en texto plano se rechaza—; kind
  10002 es NIP-65 y lo valida `lib/lista_relays.dart`)
- **NIP-56** (reportes kind 1984: `p` obligatorio + tipo
  nudity/malware/profanity/illegal/spam/impersonation/other como
  3.er elemento de `e`/`p`/`x`, blob `x` exige su `e` y admite
  `server`, `L`/`l` NIP-32; forma inválida se rechaza y no se
  guarda, sin moderación automática —decide un admin, NIP-86—)
- **NIP-32** (etiquetas kind 1985: `l` con marca del namespace `L`
  declarado —sin `L`, `ugc` implícito— y objetivo obligatorio
  `e`/`p`/`a`/`r`/`t` validado por forma; auto-reporte `L`/`l`
  en otros kinds con la misma regla de marca; filtros
  `#L`/`#l`/`#e`/`#a`/`#r`/`#t`, forma inválida se rechaza)
- **NIP-58** (insignias: definición 30009 con `d` único y
  `name`/`description`/`image`/`thumb` validados, premio kind 8
  con un solo `a` 30009 firmado solo por el emisor y `p` sin
  repetir, perfil 10008 y set 30008 con pares ordenados `a`/`e`
  —en el perfil también `a` suelto a un set—; forma inválida se
  rechaza y no se guarda)
- **NIP-59** (gift wrap: sello kind 13 con tags vacíos es capa
  interna y no se publica suelto —revelaría al autor real—;
  wrap 1059 y efímero 21059 con content de forma NIP-44 v2
  validada sin descifrar y `p` destinatario hex64 sin repetir
  con hint ws(s); 1059 solo a su destinatario autenticado en
  REQ/COUNT/negentropy/difusión, 21059 solo en vivo a su
  destinatario autenticado y nunca guardado, pedir/contar
  21059 sin auth = auth-required; el destinatario borra su
  wrap con kind 5 y la tumba impide que resucite; forma
  inválida se rechaza y no se guarda)
- **NIP-38** (estados kind 30315 direccionables: `d` de tipo
  `general`/`music`/otro sin espacios, content vacío limpia,
  a lo sumo un enlace `r` URI absoluta/`p`/`e`/`a` validado,
  emoji custom con forma NIP-30 sin repetir, expiración por
  NIP-40; reemplazo por autor+`d`, filtros `#d`/`#p`/`#r`;
  forma inválida se rechaza y no se guarda)
- **NIP-39** (identidades externas kind 10011 reemplazable: tags
  `i` plataforma:identidad + prueba, forma por plataforma de
  la spec —github gist hex, twitter/mastodon id numérico,
  telegram canal/mensaje, bluesky handle+record key, discord
  guild/canal/mensaje— y genérica para plataformas nuevas,
  valores extra aceptados, reclamo repetido rechazado, lista
  vacía retira los reclamos, content vacío; verificar la
  prueba es del cliente, el tag `i` en otros kinds es NIP-73
  y no se toca; forma inválida se rechaza y no pisa la lista
  válida)
- **NIP-88** (encuestas kind 1068: pregunta en content, ≥2 tags
  `option` id alfanumérico+etiqueta sin repetir, `relay` ws(s),
  `polltype` singlechoice/multiplechoice —sin tag vale
  singlechoice—, `endsAt` posterior al created_at; respuestas
  kind 1018 con un solo `e` hex64 y ≥1 `response`; el conteo
  —un voto por pubkey, límite endsAt— es del cliente, el relay
  solo valida forma, guarda y difunde; forma inválida se
  rechaza y no se guarda)
- **NIP-94** (metadata de archivos kind 1063: `url` http(s)/`m`
  MIME en minúscula/`x` y `ox` SHA-256 hex64 obligatorios,
  `size`/`dim`/`magnet` con `xt=urn:btih:`/`i` infohash/
  `blurhash`/`thumb`/`image` con hash opcional/`summary`/`alt`/
  `fallback` sin repetir ni igual a `url`/`service` opcionales;
  filtros `#x`/`#m`/`#i`; el relay no descarga ni verifica el
  hash contra el archivo, eso es del cliente; forma inválida se
  rechaza y no se guarda)
- **NIP-96** (archivos HTTP, deprecado a favor de NIP-B7:
  lista reemplazable kind 10096 de servidores en orden de
  preferencia, `server` http(s) base sin repetir ni
  disfrazado —barra final/mayúsculas—, sin credenciales/
  query/fragmento; helpers de cliente en
  `lib/archivos_http.dart`: URL y parseo validado del
  `/.well-known/nostr/nip96.json` —delegación de relay con
  `api_url` vacío y sin campos de más—, URLs de bajada por
  `download_url`/`api_url`, borrado y listado, y respuesta
  de subida con `nip94_event` `url`/`ox`; el relay guarda
  la lista, NO es servidor de archivos ni descarga nada;
  forma inválida se rechaza y no se guarda)
- **NIP-92** (adjuntos `imeta` en cualquier kind: entradas
  `clave valor`, `url` + al menos otro campo MUST, campos
  NIP-94 validados con su forma, `fallback`/`image`/`thumb`
  como copias sin repetir, `duration`/`bitrate`/`waveform`
  de NIP-71/A0 validados, desconocidos
  pasan, un solo `imeta` por URL; que la URL esté en el
  content es SHOULD —en kind 0 matchea `picture`/`banner`—
  y el relay no lo exige; forma inválida se rechaza)
- **NIP-71** (video kind 21 normal / 22 corto y direccionables
  34235/34236 con `d` editable: `title` requerido, al menos una
  variante `imeta` de video o HLS —incluido el MIME
  `application/x-mpegURL` del ejemplo de la spec— y pistas de
  audio con `l` idioma/`ov` y `waveform` solo en audio,
  `published_at`/`duration`/`alt`/`content-warning`,
  `text-track` WebVTT, `segment` HH:MM:SS.sss con fin
  posterior, participantes `p`, `origin` de importado; sin
  exigir orientación ni duración por kind, eso es estilo del
  cliente; forma inválida se rechaza y no se guarda)
- **NIP-68** (fotos kind 20: `title` requerido, al menos un
  `imeta` con `m` de imagen aceptado —solo
  apng/avif/gif/jpeg/png/webp—, `annotate-user`
  pubkey:posX:posY 0..1 y `thumbhash` en el `imeta`, tags
  sueltos `m`/`x` espejo exacto de los `imeta` para filtrar
  por `#m`/`#x`, etiquetados `p`, `content-warning`,
  `location`, `g` geohash, idioma `L`/`l`; el relay no
  descarga la foto ni verifica el hash; forma inválida se
  rechaza y no se guarda)
- **NIP-73** (contenido externo: tag `i` con identificador
  normalizado de la tabla —URL web sin fragmento, `isbn:` sin
  guiones, `geo:` minúscula, `osm:node/way/relation:`,
  `iso3166:` mayúscula, `isan:` sin versión, `doi:` minúscula,
  `#topic`, `podcast:guid:`/`item:guid:`/`publisher:guid:`,
  `<cadena>:[chainId:]tx/address:`— y tag `k` con su tipo,
  hint http(s) opcional; raíz `I`/`K` de comentarios NIP-22
  con la misma regla, reacción 17 y destacado 9802 —ahí la
  fuente `i` no exige `k`, NIP-84—; el `i` de 10011 (NIP-39),
  1063 (infohash NIP-94) y 2003 (catálogo NIP-35) no se toca,
  `k` numérico es de
  otros NIP; filtros `#i`/`#k`/`#I`, forma inválida o par
  `i`/`k` que no coincide se rechaza y no se guarda)
- **NIP-34** (git: anuncio de repo 30617 direccionable con `d`,
  `name`/`description`, `web`/`clone` —https/git/ssh/nostr o
  scp `git@host:path`—/`relays` ws(s)/`maintainers` multivalor
  sin repetir, `r` earliest-unique-commit marcado `euc`, `u` de
  fork subordinado y etiquetas `t` libres; estado 30618 con
  `refs/heads|tags/<nombre>` a commit hex40/64 y `HEAD`;
  patch 1617 con content `git format-patch`, `a` a la
  coordenada 30617, `r` commits, `t` root/root-revision,
  `commit`/`parent-commit`/`committer`/`commit-pgp-sig`; PR
  1618 con `c` tip + `clone` + `branch-name`/`merge-base` y
  actualización 1619 con `E`/`P` del PR; issue 1621; estados
  1630/1631/1632/1633 con `e` root —`q`/`merge-commit`/
  `applied-as-commits` solo en 1631—; lista grasp 10317 con
  `g` ws(s), vacía retira; en estos kinds `r` es commit y `t`
  etiqueta libre, no el `r`/`t` genéricos de NIP-24; el relay
  no clona ni aplica patches ni decide el estado válido, eso
  es del cliente; filtros `#a`/`#d`/`#r`/`#e`, forma inválida
  se rechaza y no se guarda)
- **NIP-35** (torrents: índice kind 2003 con `title` único y `x`
  único info hash v1 SHA-1 hex40 —con eso el cliente arma el
  magnet—, al menos un `file` con path relativo limpio y
  tamaño en bytes canónico sin repetir path, `tracker`
  udp/http/https sin repetir, categorías `t` de una palabra
  —`HD`/`UHD` en mayúscula como sugiere la spec, ahí no manda
  el hashtag minúscula de NIP-24— y referencias `i` de
  catálogo `tcat:`/`newznab:`/`imdb:tt…`/`tmdb:`/`ttvdb:`/
  `mal:`/`anilist:` con segundo nivel de tipo opcional, que
  no son el `i` de NIP-73; comentario kind 2004 como kind 1
  con tags NIP-10: contenido y `e` root al torrent, a lo sumo
  un `reply`, o forma posicional vieja; filtros `#x`/`#t`/`#i`/
  `#e`; el relay no aloja archivos ni verifica el torrent,
  forma inválida se rechaza y no se guarda)
- **NIP-36** (contenido sensible: tag `content-warning` con
  motivo opcional en cualquier kind —a lo sumo uno, sin
  elementos de más ni motivo vacío—; la calificación fina
  va con `L`/`l` de NIP-32 filtrable por `#L`/`#l`, el
  relay guarda y difunde tal cual y esconder hasta que el
  lector apruebe es del cliente; forma inválida se rechaza
  y no se guarda)
- **NIP-37** (borradores: 31234 direccionable con `d` único y `k`
  requerido con el kind del borrador, `content` NIP-44 a la
  propia pubkey —vacío señala borrado y reemplaza por `d`—,
  `expiration` recomendado; checkpoint 1234 con un solo `a` a
  la coordenada 31234 propia; relays privados 10013 con la
  lista cifrada en `content` y sin tags públicos que la
  filtren —ya no es ítem de lista NIP-51—; los tres solo los
  publica y los lee su autor autenticado NIP-42 en REQ/COUNT/
  negentropy/difusión, como recomienda la spec para
  almacenamiento privado; forma inválida o en texto plano se
  rechaza y no se guarda)
- **NIP-28** (chat público: canal kind 40 y metadata 41 con JSON
  `name`/`about`/`picture` —41 con un solo `e` a la creación—,
  mensaje 42 con `e` root al canal y a lo sumo un `e` reply,
  ocultar 43 con `e` al mensaje y silenciar 44 con `p`, `reason`
  JSON opcional en 43/44; quién renombra/oculta/silencia con
  efecto lo decide el cliente, el relay valida forma, guarda y
  difunde por `#e`/`#p`; forma inválida se rechaza y no se
  guarda)
- **NIP-52** (calendario: evento por fecha kind 31922 con
  `start`/`end` ISO reales, end exclusivo; por hora kind 31923
  con `start`/`end` unix, `start_tzid`/`end_tzid` IANA y tag
  `D` de día que cubre el inicio y no sale del tramo, para
  consultar por `#D`; calendario kind 31924 con `a` solo a
  31922/31923 —un evento pide entrar con un `a` a 31924—; RSVP
  kind 31925 con un `a` al evento, `status`
  accepted/declined/tentative, `fb` free/busy y `p` solo el
  autor de la coordenada; `d`+`title` requeridos —`name`
  deprecado vale si falta title—, participantes `p` sin
  repetir, `location`/`g`/`t`/`r` validados; los cuatro
  direccionables, reemplazo por autor+`d`; quién asiste lo
  decide el cliente, forma inválida se rechaza y no se guarda)
- **NIP-53** (actividades en vivo: evento kind 30311, espacio
  30312 y sala 30313 direccionables con `d` editable,
  `title`/`summary`/`room`/`image`/`streaming`/`recording`/
  `service`/`endpoint` únicos con su forma, `starts`/`ends`
  unix con fin no anterior, `status` planned/live/ended
  —open/closed además en espacio/sala—, conteos de
  participantes sin que el actual supere al total, `relays`
  ws(s) sin repetir, `pinned` hex64 y participantes `p` con
  rol y prueba de acuerdo opcional hex128 sin repetir
  pubkey; sala con `a` a su espacio 30312; chat kind 1311
  con contenido y un solo `a` a la actividad, presencia
  kind 10312 reemplazable con `a` y banderas
  `hand`/`publishing`/`muted`/`onstage` 0/1; qué significa
  el estado y si la prueba es del participante lo decide el
  cliente, forma inválida se rechaza y no se guarda)
- **NIP-99** (clasificados kind 30402 direccionables con `d`
  editable y descripción Markdown: `title` exigido,
  `summary`/`location` únicos, `published_at` unix no
  posterior al evento, `price` único monto numérico + moneda
  de 3 letras ISO o tipo btc/eth + frecuencia opcional de una
  palabra, `status` active/sold —editar a sold con el mismo
  `d` reemplaza—, `image` http(s) con dimensión `WxH`
  opcional sin repetir, `g` geohash y referencias `e`/`a` con
  hint ws(s); borrador/inactivo kind 30403 con la misma forma
  pero puede ir incompleto; tags desconocidos de extensiones
  de e-commerce pasan, forma inválida se rechaza y no se
  guarda)
- **NIP-54** (wiki: artículo kind 30818 direccionable con `d`
  normalizado —minúsculas, espacios a `-`, puntuación fuera,
  guiones colapsados, no ASCII preservado— y contenido Djot
  no vacío, `title`/`summary` únicos, referencia `a`/`e` al
  original con marcador `fork`/`defer` en ambas o en ninguna;
  varios autores sobre el mismo tema coexisten y qué versión
  mostrar lo decide el cliente; merge kind 818 con `a`+`p` al
  destino coherentes, `e` base opcional y `e` `source`
  obligatorio; redirect kind 30819 con `a` a un 30818 de otro
  tema; forma inválida se rechaza y no se guarda)
- **NIP-84** (destacados kind 9802: fragmento en `content` —vacío
  solo si la fuente `e`/`a`/`i`/`r` identifica media no
  textual—, fuente `e`/`a` Nostr, `i` externo NIP-73 o `r`
  URL/texto libre; la fuente es SHOULD, así que texto pelado
  sin fuente entra, pero con `comment` se exige; atribución
  `p` con rol final `author`/`editor`, `context` único, y en
  quote highlight los MUST de la spec: `p` con rol
  `author`/`editor`/`mention`, `r` con marca `source` —a lo
  sumo uno— o `mention`, y `mention` sin `comment` no va;
  filtros `#e`/`#a`/`#i`/`#r`/`#p`, forma inválida se
  rechaza y no se guarda)
- **NIP-85** (aserciones de confianza: proveedor firma 30382
  usuario/30383 evento/30384 direccionable/30385 externo
  NIP-73 con `d` = sujeto y `k` de tipo en 30385, resultados
  de la tabla por kind —rank 0-100, conteos, horas activas
  0-24, temas comunes `t` libres en 30382—, hint `p`/`e`/`a`
  con el mismo sujeto y relay ws(s); sin resultado o con
  resultado de otro kind se rechaza; proveedores 10040 con
  tags `<kind>:<tag>` + pubkey + relay ws(s), lista privada
  cifrada NIP-44 en `content` —en texto plano se rechaza—;
  reemplazo por proveedor+kind+`d`, filtros `#d`/`#p`/`#k`)
- **NIP-46** (firma remota/bunker: pedidos y respuestas kind 24133
  efímeros entre cliente y firmante, un solo tag `p` al
  destinatario distinto del autor y `content` con forma NIP-44
  v2 sin descifrar; sin tags que filtren metadatos, solo ruteo
  `expiration`/`nonce`/`-`; el relay no es firmante ni guarda
  nada —REQ posterior vacío, COUNT 0— y difunde en vivo solo al
  destinatario autenticado NIP-42, como el gift wrap efímero
  21059: pedir 24133 sin auth es auth-required en REQ/COUNT/
  negentropy y un suscripto amplio sin autenticar no lo recibe;
  publicar no exige auth)
- **NIP-47** (Wallet Connect: info 13194 público reemplazable con
  capacidades separadas por espacio y tags `encryption`
  nip44_v2/nip04 + `extensions`, con `notifications` legacy
  aceptado; pedido 23194/respuesta 23195 —con tag `e` a su
  pedido— y notificaciones 23196/23197 efímeros cifrados, forma
  del payload según el esquema declarado sin descifrar —sin tag
  en el pedido vale NIP-04 legacy, la respuesta sin tag acepta
  cualquiera de los dos—, un solo `p` destinatario distinto del
  autor; el relay no es la billetera, no guarda nada y difunde
  en vivo solo al destinatario autenticado NIP-42, pedirlos sin
  auth es auth-required en REQ/COUNT/negentropy)
- **NIP-57** (zaps Lightning: el request kind 9734 va al callback
  LNURL y publicarlo en el relay se rechaza; el receipt kind
  9735 se valida entero —content vacío, un solo `bolt11`/
  `description`/`p`, `P`/`e`/`a`/`preimage` opcionales— con la
  factura BOLT11 parseada en el relay: bech32 con checksum,
  campo `h` = SHA-256 del `description` exacto, `preimage`
  con SHA-256 = payment_hash, monto HRP = tag `amount` del
  request embebido, que tiene que ser un 9734 firmado con
  `p`/`relays` ws(s)/`lnurl` bech32 y `e`/`a` coherentes con
  el receipt; tag `zap` de splits validado donde aparezca
  —pubkey, relay ws(s), peso positivo, sin repetir—; que el
  firmante sea el `nostrPubkey` del LNURL y el pago real lo
  decide el cliente; forma inválida se rechaza y no se
  guarda)
- **NIP-75** (objetivos de zap kind 9041: descripción en `content`,
  un solo `amount` en millisats positivos y un solo `relays`
  ws(s) sin repetir —ahí se cuentan los receipts 9735 con `#e`
  al objetivo—; opcionales `closed_at` unix, `image` http(s),
  `summary`, `r` http(s) y `a` a direccionable 30000-39999 sin
  repetir, beneficiarios en tags `zap` de NIP-57, y tag `goal`
  id+hint validado donde aparezca; forma inválida se rechaza y
  no se guarda)
- **NIP-89** (manejadores de app: recomendación kind 31989
  direccionable con `d` = kind recomendado en decimal
  canónico y tags `a` a fichas 31990 con relay hint ws(s) y
  plataforma opcionales —sin tags `a` retira la recomendación
  anterior—; ficha kind 31990 direccionable con `d` id, al
  menos un tag `k` por kind que maneja, plantillas
  `web`/`ios`/`android` con placeholder `<bech32>` y entidad
  NIP-19 opcional sin repetir plataforma+entidad, `latest`/
  `next` a manifiestos de sitio 35128 con hint opcional, y
  `content` vacío o metadata tipo kind 0 validada; tag
  `client` nombre + coordenada 31990 + hint validado donde
  aparezca, a lo sumo uno; qué app es confiable lo decide el
  cliente con su red, forma inválida se rechaza y no se
  guarda)
- **NIP-90** (Data Vending Machines: pedido kind 5000-5999 con
  entradas `i` de tipo MUST url/event/job/text, `output` MIME
  único, `param` clave/valor, `bid` máximo en millisats,
  `relays` ws(s) sin repetir y `p` proveedores; resultado
  6000-6999 = pedido+1000 con payload, un solo `e`/`p` y
  `request` opcional firmado y coherente con e/p/kind,
  `amount` millisats + bolt11 opcional; feedback 7000 con
  `status` payment-required/processing/error/success/partial
  —payment-required exige `amount`—; cifrado con tag
  `encrypted` y payload NIP-04/NIP-44 sin filtrar `i`/`param`
  en claro; la spec está marcada `unrecommended` pero el
  tráfico 5000-7000 existe: el relay no ejecuta trabajos ni
  cobra, valida forma, guarda y difunde; el `i` DVM no es el
  de NIP-73)
- **NIP-87** (descubrimiento de mints ecash: anuncio Cashu 38172
  con `d` único, `u` http(s) sin repetir, `nuts` CSV sin
  repetir y `n` mainnet/testnet/signet/regtest; anuncio
  Fedimint 38173 con invitaciones `fed11…` en `u` y `modules`
  CSV —`nuts`/`modules` del otro tipo se rechaza—; `content`
  vacío o metadata JSON tipo kind 0; recomendación 38000 con
  `k` 38172/38173, `d` del mint, `u` de conexión y `a` a la
  coordenada `<k>:<pubkey>:<d>` con hint ws(s) y marca
  cashu/fedimint coherentes, reseña libre en `content`; el
  ejemplo final de la spec sin `d`/`k` contradice su definición
  y no se acepta; el relay no se conecta al mint ni avala su
  honestidad, valida forma, guarda, difunde y filtra
  `#k`/`#d`/`#u`)
- **NIP-60** (billetera Cashu: 17375 reemplazable con `privkey` de
  billetera + `mint`s cifrados NIP-44 a uno mismo, token 7375
  con proofs/`del` cifrados, historial 7376 con
  `direction`/`amount`/`unit` y `e` created/destroyed cifrados
  —público solo `e` `redeemed` con hint ws(s) y el `p` del
  emisor del nutzap, NIP-61—, quote 7374 con
  quote-id cifrado y tags públicos `mint` http(s) único +
  `expiration` NIP-40; texto plano o tag público que filtre
  privkey/mint/proofs/historial se rechaza y no se guarda; se
  sirve por `authors`+`kinds` sin AUTH como manda la spec —el
  contenido ya va cifrado—, gastar borra el 7375 con kind 5 +
  `k` `7375`; el relay no descifra ni valida proofs contra el
  mint, eso es del cliente)
- **NIP-61** (nutzaps: info kind 10019 reemplazable con `relay`
  ws(s) y `mint` http(s) —unidades base como marcas— sin
  repetir y exactamente un `pubkey` P2PK de la billetera
  NIP-60, nunca la identidad del autor, hex64 o ya con `02`;
  nutzap kind 9321 con uno o más `proof` Cashu en JSON
  —`amount` positivo, `id` de keyset, `C` comprimido, `secret`
  P2PK NUT-11 con `data` `02<hex64>`, `dleq` opcional bien
  formado— todos lockeados a la misma clave y sin repetir,
  exactamente un `u` del mint y un `p` destinatario, `unit`
  opcional —sin tag `sat`—, `e`/`a` al evento nutzapeado con
  `k` coherente; recepción por `#p`+`#u` como manda la spec y
  cobro en historial 7376 con `e` `redeemed` + `p` del emisor;
  que el mint y el lock sean los del 10019 del destinatario y
  verificar DLEQ contra el mint es del cliente observador, el
  relay valida forma, guarda y difunde; forma inválida se
  rechaza y no se guarda)
- **NIP-69** (orden P2P kind 38383 direccionable, `content` vacío:
  obligatorios `d`/`k` sell-buy/`f` ISO 4217/`s` estado/`amt`
  satoshis/`fa` fiat o rango/`pm` métodos —elementos extra o
  coma, la spec se contradice y van las dos—/`premium`/
  `network`/`layer`/`expires_at`/`expiration` NIP-40 no
  anterior/`y` plataforma/`z` order, opcionales `source`/
  `rating` JSON/`name`/`g`/`bond`; el `k` sell/buy no es tipo
  NIP-73; reemplazo por autor+kind+`d` al cambiar estado,
  filtros `#f`/`#k`/`#s`/`#y`/`#z`; forma inválida se rechaza
  y no se guarda)
- **NIP-72** (comunidades moderadas: definición 34550
  direccionable con `d` único, `name`/`description`/`rules`
  únicos, `image` http(s) con dimensiones opcionales,
  moderadores `p` hex64 sin repetir con marca `moderator` y
  relays `relay` ws(s) con marca `author`/`requests`/
  `approvals`; post 1111 NIP-22 con raíz `A`/`K=34550`;
  aprobación 4550 con uno o más `a` de comunidad, `e` o `a`
  del post, `p` de su autor y `k` coherente —con `e` el post
  va embebido en `content` y tiene que verificar firma y
  coincidir con `e`/`a`/`p`/`k`, sin `e` el embebido es
  opcional—; cualquiera puede aprobar y el cliente decide
  qué aprobaciones honra, como manda la spec, y una
  aprobación no puede embeber un protegido NIP-70; reemplazo
  por autor+`d`, filtros `#a`/`#e`/`#p`/`#k`/`#d`; forma
  inválida se rechaza y no se guarda)
- **NIP-82** (software: ficha 32267 direccionable con `d` id de
  la app, `name`, plataformas `f` del Apéndice A,
  `summary`/`icon`/`image`/`t`/`url`/`repository` clonable/
  `a` a repo 30617/`license` SPDX; release 30063 con `i` +
  `version` unidos en el `d` con `@`, canal `c`, `f` y
  assets `e`; asset 3063 con `i`/`x` SHA-256/`version`/`m`
  MIME instalable del Apéndice C/`f` —Android exige
  `version_code` y un APK `apk_certificate_hash`—; set de
  curaduría 30267 con un `f` y `a` solo a fichas 32267;
  prueba de certificado 30509 con `d` hash DER, `signature`
  base64 y `expiry` posterior; catálogo de relays 10067 con
  `r` ws(s) read/write y privados cifrados —en texto plano
  se rechaza—; verificar certificado/hash contra el archivo
  es del cliente que instala, filtros `#f`/`#i`/`#d`, forma
  inválida se rechaza y no se guarda)
- **NIP-24** (metadata kind 0: objeto JSON con
  `display_name`/`website`/`banner`/`bot`/`birthday` validados
  —URL http(s), booleano, fecha real o parcial— y campos base
  con su tipo; deprecados `displayName`/`username` se aceptan
  porque el relay no reescribe firmados, desconocidos pasan;
  tag `t` hashtag MUST minúscula y tag `r` URL web http(s) en
  cualquier kind, salvo el `r` enlace URI de NIP-38 en 30315 y el `r`
  URL/texto libre de NIP-84 en 9802;
  forma inválida se rechaza y no pisa el perfil válido)
- **NIP-30** (emoji custom: tag `emoji` con shortcode
  alfanumérico/-/_ , URL de imagen http(s) con host y dirección
  opcional del set `30030:<pubkey>:<d>`, sin shortcode repetido;
  se valida donde aparezca —kind 0/1/1111/7/30315 de la spec,
  ítems 10030/30030 y demás kinds que lo usan— y un
  `:shortcode:` sin tag es texto común y entra)
- **NIP-31** (resumen `alt` para kinds desconocidos: un solo tag
  `["alt", <resumen en texto plano no vacío>]` donde aparezca,
  para que un cliente kind 1 muestre de qué trata un kind
  custom referenciado; sin `alt` entra igual —es SHOULD del
  cliente y la spec está marcada `unrecommended`— y resumen
  largo también, "corto" no tiene número; forma inválida se
  rechaza y no se guarda)
- **NIP-C7** (chat kind 9, respuesta citando al padre con tag `q`,
  canal por tag `h`; como `supported_nips` de NIP-11 es lista de
  números y C7 no entra, se declara aparte en
  `supported_nip_extensions: ["5A", "7D", "A0", "A3", "A4", "B0", "C0", "C7"]`)
- **NIP-C0** (fragmentos de código kind 1337: código en content,
  `l` lenguaje en minúscula —no etiqueta NIP-32—, `name` sin
  ruta, `extension` sin punto, `description`/`runtime`
  únicos, `license` SPDX repetible con referencia opcional,
  `dep` repetible y `repo` URL estándar o coordenada
  `30617:<pubkey>:<d>` NIP-34 con hint ws(s); forma inválida
  se rechaza y no se guarda)
- **NIP-A0** (mensajes de voz kind 1222 raíz / 1244 respuesta:
  content URL http(s) directa al audio —formato y duración
  ≤60 s son SHOULD del cliente, el relay no descarga ni mide—,
  `imeta` opcional de ese mismo audio con `m` de audio y
  `waveform`/`duration` NIP-92, respuesta con estructura
  NIP-22 raíz `E`/`A`/`I`+`K`/`P` y padre `e`/`a`/`i`+`k`/`p`,
  anidada solo sobre otra voz o comentario 1111; se declara
  en `supported_nip_extensions` junto a C0/C7, forma inválida
  se rechaza y no se guarda)
- **NIP-B0** (marcadores web kind 39701 direccionables: `d` = URI
  canónica —https sin esquema ni `//`, solo desde el hostname;
  otros esquemas con URI completa—, host en minúscula sin
  credenciales, `title`/`published_at` únicos y `t` sin
  repetir, content descripción que puede ir vacío, respuestas
  por comentario 1111 raíz `A`/`K=39701`; se declara en
  `supported_nip_extensions`, forma inválida se rechaza y no
  se guarda ni pisa el marcador válido)
- **NIP-A4** (mensajes públicos kind 24: texto plano en content
  para uno o más destinatarios `p` hex64 sin repetir con
  relay hint ws(s), sin tag `e` —no hay hilos, citar va con
  `q` NIP-18 y expiración NIP-40 recomendada—, público sin
  expectativa de privacidad y distinto del rumor kind 14
  de NIP-17; a qué relays mandarlo es ruteo del cliente
  (NIP-65), acá se valida la
  forma, se guarda y se sirve por `#p`; se declara en
  `supported_nip_extensions`, forma inválida se rechaza y
  no se guarda)
- **NIP-A3** (destinos de pago `payto` kind 10133 reemplazable:
  tags `["payto", <tipo>, <dirección>]` con tipo en
  minúscula —`bitcoin`/`lightning`/`bip352`/`cashme` o
  desconocido, que el cliente rinde `payto://<tipo>/…`
  RFC 8905— y dirección sin blancos, con su esquema propio
  si lo trae, p. ej. `bitcoincash:`; mismo tipo con varias
  direcciones convive, par exacto repetido no, un 10133
  sin `payto` vacía la lista y el tag se valida donde
  aparezca; validar la dirección de cada red es del
  cliente, se declara en `supported_nip_extensions`,
  forma inválida se rechaza y no pisa la lista válida)
- **NIP-7D** (hilos de foro kind 11: texto en content y tag
  `title` único de una línea si viene —sin title entra,
  es SHOULD de la spec, no MUST—; las respuestas son
  comentarios NIP-22 kind 1111 con raíz `E`/`K=11`/`P`,
  siempre contra la raíz, y el hilo se pide por `#E` y se
  lista por `kinds: [11]`/`#t`; se declara en
  `supported_nip_extensions`, forma inválida se rechaza y
  no se guarda)
- **NIP-5A** (sitios estáticos nsites desde blobs Blossom: raíz
  kind 15128 reemplazable sin `d`, nombrado kind 35128 con
  `d` de 1-13 `[a-z0-9-]` sin `-` final y snapshot kind 5128
  regular —cae en el rango DVM 5000-5999 pero no es pedido
  NIP-90—; uno o más tags `path` ruta absoluta con archivo y
  extensión → SHA-256 hex64 sin repetir ruta, `x` aggregate
  SHOULD en raíz/nombrado y MUST en snapshot, recomputado en
  el relay como SHA-256 de las líneas `<hash> <ruta>`
  ordenadas y rechazado si no coincide; copia con exactamente
  un `a` padre y un `A` origen 15128/35128 o ninguno, nunca a
  sí misma, snapshot con `a` obligatorio y `A` opcional;
  `server` Blossom http(s) sin repetir, `title`/`description`
  únicos, `source` https o git `nostr://`, `app` coordenada
  direccionable + relay ws(s) sin repetir; el relay no hostea
  el sitio ni descarga blobs, guarda/difunde/filtra
  manifiestos por `#d`/`#x`/`#a`; se declara en
  `supported_nip_extensions`, forma inválida se rechaza y
  no se guarda ni pisa el manifiesto válido)
- **NIP-F4** (podcasts: cada podcast es su propio par de claves;
  metadata 10154 reemplazable con `title`/`image`/
  `description` únicos, `website` http(s) sin repetir y
  autores `p` hex64 con rol host/cohost/editor sin repetir,
  content vacío; episodio kind 54 con `title`, `image`/
  `description` opcionales y al menos un `audio` http(s)
  sin repetir con media type `audio/*` opcional; authored
  10064 solo ítems `p` y favoritos 10054 ítems `p`/`url`,
  sin repetir —la forma de ítem la valida NIP-51—; cruzar
  el autor de 10154 contra su 10064 es del cliente, como
  pide la spec, y el relay no descarga audio ni imagen;
  se declara en `supported_nip_extensions`, forma inválida
  se rechaza y no se guarda ni pisa la metadata válida)
- **NIP-CD** (comandos slash: definición direccionable 31992 con
  `d`, `command` sin `/`/blancos/`@`, `title`/`description`
  únicos, `arg` posicionales tipados —requeridos primero, un
  solo opcional no-texto y un `text` último, `enum` con
  opciones— y alcances `s` `kind:`/`relay:`/`author:`/`tag:`
  sin repetir; instalados 10992 NIP-51 con `a` solo a
  definiciones 31992 e hint ws(s), sin repetir; la invocación
  es texto plano al principio del content de cualquier evento,
  sin tags, y el relay no ejecuta nada —ejecutar es del
  servicio, con la librería de `lib/comando_slash.dart` para
  parsear calificador `@nostr:npub…`, argumentos tipados y
  alcance—; se declara en `supported_nip_extensions`, forma
  inválida se rechaza y no se guarda ni pisa la definición
  válida)
- **NIP-CC** (geocaching: tesoro direccionable 37516 con
  `d`/`name`, geohashes `g` de 3 a 9 en cadena de prefijos
  para buscar por `#g`, `D`/`T` de 1 a 5, `S`, tipo `t`
  opcional de cliente, modificadores `n` —desconocidos
  pasan—, `hint`, `mission` única, `image` http(s),
  relays preferidos `r` ws(s) y clave `verification`;
  `first-to-find` exige verification y el `F` del ganador
  solo vale con ese modificador; log encontrado 7516 con
  un `a` al tesoro y prueba 7517 embebida opcional —evento
  firmado válido, finder = autor del log y `naddr` = el
  tesoro, que la firma sea de la clave de la ficha lo
  cruza el cliente lector—; prueba 7517 suelta con
  content exacto y `a` `<finder>:<naddr>`; logs
  dnf/note/maintenance 1111 NIP-22 sobre el tesoro y
  `archived` solo del dueño; colección 37517 con `a`
  ordenados a tesoros, `g` de centro 3 a 6 y
  `theme`/`map` de la spec; se declara en
  `supported_nip_extensions`, forma inválida se rechaza y
  no se guarda ni pisa la ficha válida)

persistencia SQLite,
firma Schnorr BIP-340 verificada de verdad (vectores oficiales
índices 0 y 1: pública, firma exacta con `aux_rand` y
verificación, `test/firma_bip340_test.dart`). Límites propios
declarados en NIP-11 (`limitation`): mensaje ≤128 KiB, 20
suscripciones/conexión, 10 filtros/REQ, 1.000 valores/filtro,
`limit` ≤1.000 y 2.000 tags/evento (`lib/limites.dart`).

Rate limit por conexión (cubeta de tokens, ráfaga 60 + 20
mensajes/s, rechazo `rate-limited` antes de parsear): sin él,
300 EVENT inundados se procesaban en 0,97 s y un usuario
normal esperaba 926 ms su OK; con él, 65 procesados + 235
rechazados y el normal en 260 ms. El aviso `rate-limited`
también tiene tope (1/s por conexión, texto pre-codificado):
sin él, 20.000 mensajes inundados generaban 19.929 NOTICE
—un cliente que no lee los acumula sin límite en el buffer
de salida—; con él, 1 aviso y el resto cae en silencio.

El cuerpo del RPC NIP-86 también tiene tope (128 KiB, `413`
antes de acumular/autenticar): sin él, un POST sin auth de
32 MiB se leía entero en memoria antes del `401` (2.238 ms,
RSS 259→758 MB medido con `banco/limites.py`).

Tope de conexiones WS: 100 por IP y 1.000 en total (`429`
antes del upgrade, reserva sincrónica en `lib/sesion.dart`):
rate limit y suscripciones son por conexión, así que sin tope
se multiplicaban abriendo conexiones (250/250 de una IP
aceptadas en 313 ms; con tope, 100 aceptadas + 150 rechazadas,
y cerrar una libera el lugar; `banco/limites.py`).

Verificación Schnorr en pool de isolates
(`lib/pool_verificacion.dart`): la firma es lo caro (~2,3 ms)
y corría en el mismo hilo que WebSocket, SQLite y difusión,
serializando todo en ráfaga. Ahora un isolate por núcleo
menos el principal verifica en paralelo (calentados al
arrancar, para que el JIT no se pague con los primeros
eventos); el hilo principal atiende WS/SQLite/difusión y cada
evento verificado se procesa en orden de llegada, así
duplicados, reemplazables y borrados no cambian de semántica.

Cola de verificación acotada (512, `RELAY_COLA_VERIFICACION`):
llena, el EVENT se rechaza `rate-limited` sin verificar
(backpressure). Si un isolate muere se reemplaza y su trabajo
se verifica local; `RELAY_ISOLATES_VERIFICACION=0` desactiva
el pool y vuelve a la verificación sincrónica de antes.

Medido en esta VM (cuota ~1,5 CPU, así que el techo es bajo;
en hardware con núcleos libres rinde más): escenario 20×10
230→277 ev/s y latencia OK media 505→400 ms;
`banco/benchmark_todo.py` 140–165→180 ev/s y latencia media
319–349→282–293 ms, 0 errores en ambos modos.

Duplicado exacto ya guardado (mismo id y misma firma) no
re-verifica Schnorr: esa firma ya verificó al entrar, y
re-publicar el mismo evento es lo común entre relays/clientes;
se saltea solo la firma, el resto de las reglas y el orden de
procesamiento quedan igual, y una firma distinta para el mismo
id se verifica como siempre. Medido con
`banco/bench_duplicado.py` (10 conexiones Python × 50
duplicados): 699→4.340 duplicados/s.

Ping WS cada 30 s (`RELAY_PING_SEGUNDOS`): una conexión muerta
sin FIN retenía cupo y suscripciones para siempre y la difusión
le seguía encolando eventos; sin pong en el intervalo se corta
y el cupo se libera (cliente mudo medido en `banco/limites.py`:
antes seguía conectado a los 8 s sin recibir ni un ping; con
ping de 1 s en el banco, cortado a los 2,02 s).

Idle HTTP de 15 s (`RELAY_HTTP_IDLE_SEGUNDOS`): el tope de
conexiones es solo WS, así que una conexión TCP con media
cabecera HTTP (slowloris) nunca llegaba al handler ni contaba
para ningún tope, y dart:io la dejaba viva hasta 2 × su
`idleTimeout` por defecto de 120 s. Sin tope de cantidad en la
API de `HttpServer`, acortar el idle acota la ventana a 15-30 s;
el WS upgradeado es socket detached y no lo toca. Medido con
`banco/bench_slowloris_http.py` (300 sockets a medio abrir):
300/300 abiertos a los 8 s antes, 0/300 con idle de 2 s en el
banco, GET honesto ~1-2 ms en ambos casos.

Rate limit HTTP por IP (ráfaga 60 + 20 pedidos/s, `429` con
`Retry-After` y sin keep-alive; el upgrade WS no pasa por acá,
tiene su propio ritmo abajo): el rate limit de mensajes es por conexión
WS, así que la info NIP-11 y el RPC NIP-86 quedaban sin tope
compitiendo por el hilo principal. Medido antes/después con
usuarios Python: GET de info inundado desde una IP
4.084/s servidos → 40/s (120 aceptados en 3 s = ráfaga +
recarga, 1.858 rechazados; `banco/bench_nip11_http.py`) y POST
RPC con firma basura forzando verificación Schnorr en el pool
276/s → 74/s en la ventana de medición (sostenido 20/s;
`banco/bench_rpc_firma.py`). La latencia del REQ honesto
durante la inundación no mejoró de forma medible en esta VM
compartida (~3-4 ms de mediana en ambos casos: manda el churn
de conexiones y la CPU del cliente Python), lo que queda
acotado es el trabajo caro por IP. Las cubetas por IP se podan
al recargar para que el mapa no crezca rotando IPs, con la poda
amortizada a un escaneo por segundo: sin amortizar, cada GET
rotando IP escaneaba el mapa entero (~10.000 cubetas en régimen
a 3.563 GET/s, REQ honesto de 0,49 a 1,74 ms de mediana);
amortizada, 4.352–4.585 GET/s y el honesto a 0,67–0,72 ms
(`banco/bench_http_ips.py`, rotando por 127.0.0.0/8).

Ritmo de upgrades WS por IP (ráfaga 120 + 20/s,
`RELAY_RAFAGA_UPGRADE`/`RELAY_UPGRADES_POR_SEGUNDO`) y global
(ráfaga 1.000 + 100/s), `429` antes de reservar cupo: el tope
de conexiones es de concurrentes, así que conectar/cerrar en
bucle liberaba el cupo al instante y una IP forzaba 2.036
handshakes/s en el hilo principal (REQ honesto de 0,35 a
2,43 ms de mediana); con ritmo, 239 aceptados en 6 s (ráfaga +
recarga exactos), 21.419 rechazados y el honesto a 0,96 ms
durante el churn — lo que queda es el parseo HTTP del rechazo.

La ráfaga por IP supera el cupo concurrente (100) para que
llenarlo de una vez siga andando (difusión con 90 subs OK) y
la global acota el churn rotando IPs
(`banco/bench_churn_ws.py`, `test/churn_ws_test.dart`).

REQ con `limit` chico ya no paga O(total): el ORDER BY llevaba
un término constante de relevancia (`0 * 1`, pensado para
NIP-50) que impedía ordenar por el índice (kind, created_at) y
SQLite ordenaba todas las filas que matcheaban antes del LIMIT,
y la pista `more` de NIP-67 se decidía con un COUNT(*) sobre
todas las coincidencias en cada REQ. Ahora sin `search` se
ordena solo por fecha y la pista sale de pedir `limit + 1`
filas por filtro (el conteo exacto queda solo para solape
entre filtros o `limit: 0`). Medido con
`banco/bench_req_count.py` (60.000 kind 1 sembrados, usuario
Python por WS): REQ `limit=1` 86,5→43,9 ms con el mismo banco
y 0,93 ms al sacarle al cliente el freno Nagle de ~40 ms;
SQL suelto: la consulta 19,83→0,01 ms y el COUNT de 7,51 ms
desaparece del camino común.

`search` NIP-50 ya no escanea la tabla: índice FTS5 de
trigramas sobre `content` (contenido externo + triggers, una
base vieja se indexa con `rebuild` al abrir) trae los
candidatos de los términos de 3+ caracteres, el LIKE verifica
exacto solo esos (misma semántica de subcadena literal) y el
orden es por `bm25`; COUNT, registros NIP-77 y la pista `auth`
usan el mismo índice como prefiltro. Medido con
`banco/bench_busqueda.py` (60.000 kind 1 sembrados, usuario
Python por WS, mediana): término raro 42,1→1,7 ms,
inexistente 41,6→0,8 ms, común (60.000 coincidencias)
179,6→125,3 ms, COUNT raro 21,8→1,0 ms. El costo va a la
escritura: guardar un evento nuevo 187→257 µs
(`banco/bench_guardar.dart`) por indexar trigramas.

NEG-OPEN (NIP-77) sobre un set mayor que el tope de 50.000 ya
no carga todas las filas para recién ahí rechazar: la SELECT de
registros lleva `LIMIT 50001` y la fila extra prueba que sobra.

Medido con `banco/bench_neg_limite.py` (400.000 kind 1
sembrados, NEG-OPEN bloqueado x10 por WS): mediana
668→81 ms por rechazo.

Servir un REQ ya no parsea ni re-codifica cada evento en Dart:
SQLite arma el JSON (`json_object` + `json(tags)`, los tags se
guardan como texto JSON y se empotran sin parsear) y el handler
lo manda tal cual (`consultarTextosConMas` en
`lib/almacen_sqlite.dart`; equivalencia con el camino `Evento`
en `test/req_textos_test.dart`, escapes incluidos). Medido A/B
con `banco/bench_req_json.py` (60.000 kind 1 con tags, usuario
Python por WS, mediana de 15): REQ `limit=1000`
31,2/32,3→23,0/25,3 ms; `limit=100` 3,12→2,69 ms.

La allowlist NIP-86 ya no se carga entera en cada `EVENT`: el
handler solo necesita saber si existe alguna pubkey permitida y
lo hacía con `claves('allowpubkey').isNotEmpty`, o sea SELECT +
ordenar + armar la lista completa por evento. Ahora es una
existencia `LIMIT 1` sobre la PK (`hayAlguno` en
`lib/gestion.dart`). Medido con `banco/bench_allowlist.py`
(50.000 pubkeys en la allowlist, usuario Python autorizado por
WS, mediana de 90): OK de kind 1 en 164,9→2,79 ms.

Los chequeos de gestión de cada `EVENT` (banpubkey, banevent,
disallowkind, allowpubkey y vanish NIP-62) ya no van a SQLite:
eran 5 `_db.select` sin preparar en el hilo principal, ~42 µs
por evento medidos con `banco/bench_gestion.dart` (~18 % del
costo de un duplicado). Ahora `Gestion` cachea las listas y el
vanish en memoria (carga perezosa por tipo, actualización en
cada `poner`/`quitar`/`registrarVanish` del RPC NIP-86; SQLite
sigue persistiendo y una base sembrada se carga al primer uso):
los 5 chequeos bajan a ~0,9 µs/EVENT. Coherencia del cache en
`test/gestion_test.dart`.

Guardar un direccionable ya no carga todos los eventos
autor+kind para buscar el de igual `d`: los candidatos salen
del JOIN por el índice `event_tags(name, value)` y solo esos se
parsean (sin tag `d` y `d` vacío comparten coordenada, con
varios `d` manda el primero; el mismo camino usa el borrado
NIP-09 por coordenada). Medido con
`banco/bench_direccionable.py` (20.000 kind 30023 del mismo
autor, cada uno con su `d`, usuario Python por WS, mediana de
90): OK de artículo nuevo 112,7→3,01 ms. Ojo: con
`id IN (SELECT ...)` SQLite escaneaba el índice kind entero
(10,9 ms/consulta); el JOIN entra por tags (0,019 ms).

Los grupos privados/ocultos ya no cobran O(grupos) a cada
REQ/COUNT/NEG-OPEN: `gruposOcultos()` hacía 2 SELECT DISTINCT
de ids + recorrer todos los grupos por pedido, y el portón SQL
armaba un `IN (?, ?, ...)` con un parámetro por grupo privado
y otro por grupo oculto en cada consulta (con ~16.000 grupos
además se pasaba el límite de variables de SQLite). Ahora el
resultado se cachea por conjunto de autenticados (se invalida
con el cache de estado de grupo: moderación, join/leave,
metadata, borrado, vanish y banevent NIP-86) y los ids van a
una tabla temporal materializada una vez por conjunto, con
portón `NOT EXISTS` correlacionado por fila candidata.

Medido con `banco/bench_grupos.py` (5.000 grupos
privados+ocultos sembrados, usuario Python anónimo por WS,
mediana de 90): REQ `kinds[1] limit=1` 48,13→0,57 ms y COUNT
`kinds[1]` 27,40→0,39 ms. Coherencia del cache en
`test/grupos_ocultos_test.dart`.

Guardar un duplicado ya no abre transacción de escritura:
`guardar` hacía `BEGIN IMMEDIATE` + `estaBorrado` (selects sin
preparar) + `COMMIT` vacío para descartar lo ya guardado, el
caso común de re-publicación entre relays. Ahora duplicado y
borrado se descartan antes del `BEGIN` (el `_existe` se repite
adentro por si otro proceso escribió la misma base) y
`estaBorrado` usa prepared statements. Medido con
`banco/bench_guardar.dart` (20.000 eventos sembrados):
duplicado 14–22→8,7–10 µs y `estaBorrado` ~9→5,7–6,6 µs en el
hilo principal.

El portón NIP-29 de la difusión en vivo se resuelve una vez por
evento (`portonGrupo` en `lib/porton_grupo.dart`), no por cliente
conectado: antes cada cliente re-escaneaba los tags del evento
(`_tag1` armaba la lista de esa letra) y tocaba el LRU de estado
de grupo, O(clientes × tags) en el hilo principal aunque el
evento no fuera de grupo. Ahora por cliente queda solo probar
membresía, `_tag1` corta en el primer tag sin asignar, y la
difusión de grupo (NIP-29) y de acceso (NIP-43) codifica el
texto `EVENT` una vez por subId como ya hacía el handler
principal. Medido con `banco/bench_porton_grupo.dart` (100
clientes, 1.000 eventos): kind 1 con ~2.000 tags
2,4–3,2 ms→13–18 µs/evento solo en el portón (sin `h`, con `h`
abierto y con `h` privado al final); grupo privado con pocos
tags 18–21→3,3–3,9 µs/evento. Regla intacta en
`test/porton_grupo_test.dart`.

La cola de salida por conexión cuenta bytes UTF-8 reales, no
caracteres: contaba con `String.length` (code units UTF-16) y
un carácter CJK ocupa 3 bytes, así que un consumidor lento con
contenido CJK acumulaba ~3x el tope antes del corte (emoji
~2x). Ahora `largoUtf8` (`lib/cola_salida.dart`) cuenta sin
codificar (~1,6 ns/carácter, contra ~5,4 de `utf8.encode` en
ASCII) una vez por texto y la difusión reusa el número por
subId para cada suscripto; la tanda del REQ suma los mismos
bytes. Medido con `banco/bench_cola_utf8.py` (tope 4 MiB,
lento con 20 subs, 6 efímeros de 30.000 caracteres CJK =
10,3 MB difundidos): antes seguía conectado con los 10,3 MB
encolados; ahora se corta y al drenar solo salen 2,6 MB del
buffer del socket. Coherencia en `test/cola_salida_test.dart`.

El borrado NIP-09 se aplica por lote: un kind 5 puede traer
~1.000 ids en un mensaje (tope 128 KiB) y `aplicarBorrado`
corría tres sentencias sin preparar por id (dueño, tumba,
borrable), bloqueando el hilo principal 36,2 ms de mediana por
mensaje, repetible 20 veces/s por conexión. Ahora valida los
objetivos con un `IN` por lote de 500 (el wrap 1059 ajeno
p-tagueado a quien borra sigue pasando, cualquier otro ajeno
rechaza todo sin dejar tumbas), inserta tumbas de id y de
coordenada multi-fila y borra eventos/tags con dos DELETE por
lote; el vanish NIP-62 usa el mismo borrado por lote en una
transacción. Medido con `banco/bench_borrado_masivo.dart`
(kind 5 con 1.000 ids nuevos): 36,2→12,5 ms de mediana en el
hilo principal (lo que queda es insertar las 1.000 tumbas), y
por WebSocket con usuario Python 66,5→42,0 ms por OK (el resto
es serializar/enmascarar el mensaje en el cliente). Coherencia
en `test/borrado_masivo_test.dart`.

La conversión hex↔bytes (`lib/hex.dart`) va por tabla de
nibbles y char codes directos: `hexABytes` alocaba la lista
`codeUnits` entera y ramificaba por carácter, y corre por cada
id de un NEG-OPEN (50.000 en el hilo principal) y en cada
verificación de firma; `bytesAHex` era map + `toRadixString` +
`padLeft` + join por byte, y corre x50.000 (x2 con el contains)
cuando un NEG-MSG IdList sobre el rango entero arma el set hex
de los ids propios. Medido A/B en la misma corrida con
`banco/bench_neg_open.dart` (perfil del NEG-OPEN máximo: SELECT
de registros + armar sesión + primer reconcile): `hexABytes`
x50.000 43,7→6,5 ms y `bytesAHex` x50.000 293,8→23,6 ms.

`unhex(id)` en SQLite no convenía una vez abaratado el hex en
Dart: el blob ahorra la conversión pero la SELECT sale más cara
que el string + tabla. Semántica intacta en
`test/hex_test.dart` (256 bytes ida y vuelta, impar descarta el
último carácter, no-hex y no-ASCII `FormatException`).

Validar el formato hex de un evento ya no crea un `RegExp` por
llamada: `validarSinFirma` lo construía y lo aplicaba a
id/pubkey/sig de cada `EVENT` en el hilo principal, y
`motivoFiltroInvalido` hacía lo mismo por filtro `REQ`/`COUNT`
(con hasta 1.000 valores hex64 por filtro). Ahora es
`esHexMinuscula` (`lib/hex.dart`), escaneo manual con largo
exacto y solo `0-9a-f` (mayúsculas siguen rechazadas), y el
`#<letra>` del filtro se chequea igual sin regex. Medido A/B en
la misma corrida con `banco/bench_validar.dart` (rondas
alternadas, mediana): nota corta 15,5→7,3 µs/op en
`validarSinFirma` (la mitad era el regex; lo que queda es
serializar + SHA-256) y rechazo por sig no-hex 3,18→0,19 µs/op,
así inundar con firmas basura cuesta ~17x menos antes del
rechazo. Semántica en `test/hex_test.dart`.

La transacción de `guardar` y el INSERT de tags van preparados:
`BEGIN IMMEDIATE`/`COMMIT`/`ROLLBACK` se corrían con
`_db.execute` (re-parseo SQL por evento nuevo) y el INSERT
multi-fila de `event_tags` se armaba y parseaba por evento.

Ahora BEGIN/COMMIT/ROLLBACK y los DELETE de `_borrarEvento` son
statements preparados una vez, y el INSERT de tags se cachea
por cantidad de tags útiles (acotado a 64 formas, como las
SELECTs). Medido A/B en la misma corrida con
`banco/bench_transaccion.dart` (rondas alternadas): BEGIN+COMMIT
vacíos 6,3-6,6→4,9-5,1 µs y transacción+tags(2) 43,9-51,4→
37,8-43,8 µs; en `guardar` completo (~257 µs, manda el índice
FTS de trigramas) el ahorro de ~6 µs queda dentro del ruido de
esta VM compartida.

Servir un REQ ya no materializa todos los textos antes de
mandar: el handler consultaba `consultarTextosConMas` entero
(10 filtros x 1.000 eventos) y retenía la lista mientras el
cliente drenaba por tandas, así que la cola de salida acotada
no acotaba la memoria del REQ. Ahora primero van los ids
(`consultarIdsConMas`, index-only sin tamaño por evento, que
rompía el índice) y los textos se traen por tandas adaptativas
(`textosPorIds`, apunta a tope/8 bytes según los bytes reales
de la tanda anterior, arranque acotado por el evento máximo)
entre drenajes. Medido con `banco/bench_req_memoria.py`
(1.000 kind 1 de 90 KB sembrados, usuario Python que pide
limit=1000 y no lee): RSS del relay +111 MB → +9-13 MB, REQ
honesto en 2 ms durante, y al drenar 1.000 EVENT + EOSE
`finish`. El costo en el camino común, A/B en el almacén con
`banco/bench_req_tandas.dart` (60.000 kind 1, limit=1000):
2,77→4,84 ms/op, el precio de la segunda consulta por ids.

Equivalencia ids/textos en `test/req_textos_test.dart` y el
REQ grande con tope de cola chico en `test/limites_test.dart`.

La reducción módulo p de la curva va por pliegue
pseudo-Mersenne (`_reducir` en `lib/curva.dart`): p =
2^256 − 2^32 − 977, así 2^256 ≡ 2^32 + 977 y cada producto se
reduce partiendo en mitades de 256 bits dos veces en vez de la
división de `x % p` de BigInt. Verificar una firma hace
~2.300 reducciones (256 duplicaciones + sumas wNAF, 7-10 por
operación), así que es el costo dominante del pool. Dominio
acotado y documentado (|x| < 16·p² cubre todos los usos,
incluidos los y3 negativos; fuera de eso queda `% p`).

Medido A/B alternando el archivo en la misma corrida:
mul+reducción 385-390→283-297 ns/op y `verificarFirma`
1,81-2,01→1,52-1,95 ms/op en 4 rondas, mediana 1,87→1,72 ms
(~8 % menos CPU por firma, `banco/bench_verificar.dart` 300);
`banco/benchmark_todo.py` OK, 247 ev/s, 0 errores. Semántica
en `test/curva_test.dart` y vectores BIP-340.

Validar el hex de un mensaje NEG-OPEN/NEG-MSG ya no crea un
`RegExp` por llamada: el mensaje puede traer ~120.000
caracteres hex (tope 128 KiB) y el regex costaba 734 µs en el
hilo principal con hex válido y 1,65 ms con un carácter
inválido al final (reintentos del `$`), repetible 20 veces/s
por conexión antes de cargar registros o reconciliar. Ahora
es el escaneo manual `esHexMinuscula` (`lib/handlers/neg_handler.dart`),
~133-144 µs en ambos casos, misma semántica (largo par, solo
0-9a-f, vacío válido). Medido A/B en la misma corrida con
`banco/bench_neg_hex.dart` (rondas alternadas, mediana);
semántica en `test/hex_test.dart` y banco `banco/nip77.py` OK.

Las sesiones Negentropy vivas de una conexión comparten un
presupuesto de 50.000 registros retenidos en total
(`maxRegistrosNegPorConexion`, `RELAY_MAX_REGISTROS_NEG`): el
tope por reconciliación (50.000) y el de sesiones (20) no
acotaban el producto, y cada sesión copia el set entero de la
base. Medido con `banco/bench_neg_sesiones.py` (50.000 kind 1
sembrados, 20 NEG-OPEN con el mismo filtro amplio por
conexión): antes entraban las 20 y el RSS subía +109 MiB por
conexión (+115 la segunda); ahora entra 1, las otras 19 dan
`NEG-ERR blocked` sin cargar registros, y el RSS sube
+28/+13 MiB. Reemplazar una sesión libera sus registros y
varias sesiones chicas pueden sumar el presupuesto; semántica
en `test/neg_sesiones_test.dart`.

Tope de futuro para `created_at`: máximo 900 s de adelanto
sobre el reloj del relay (`maxAdelantoCreatedAtSegundos`,
declarado en NIP-11 como `created_at_upper_limit`), rechazado
antes de hashear/verificar firma y sin tope inferior
(historia vieja y gift wrap aleatorizado hacia atrás son
legítimos). Sin tope, una nota del año 9999 quedaba primera
en todo REQ `created_at DESC` para siempre y un reemplazable
futuro bloqueaba las actualizaciones de su autor. Medido con
`banco/bench_futuro.py` (20 notas honestas + 20 futuras,
REQ limit=20): antes 20/20 futuras y 0 honestas, perfil
kind 0 futuro servido con la actualización honesta en
`duplicate`; ahora 0/20 futuras aceptadas, 20/20 honestas y
el perfil actual. Semántica en `test/limites_test.dart`.

Los valores de un filtro se deduplican al construirlo
(`lib/filtro.dart`, términos `search` en `lib/busqueda.dart`) y
un id/author hex64 exacto va a SQL por `IN`, no por rango OR
(`lib/consulta_sql.dart`; el rango queda para prefijos cortos
internos): la semántica es de conjunto, pero el SQL cobraba por
copia y por rango. Medido con
`banco/bench_filtro_duplicados.py` (20.000 kind 1 sembrados,
usuario Python por WS, mediana): REQ con 1.000 copias del mismo
id 2.312,75→8,08 ms (lo que queda es parsear/validar el mensaje
de 65 KB), 1.000 ids distintos con `limit=1` 1.149,98→11,98 ms,
1.000 authors distintos 152,13→10,52 ms, authors duplicado
146,06→8,99 ms y `search` con el término repetido 51 veces
3,19→1,13 ms. Semántica en `test/filtro_test.dart`.

El filtro tampoco retiene el mapa crudo ya parseado: el relleno
de una clave desconocida (NIP-01 manda ignorarla) y las copias
deduplicadas quedaban vivos mientras viviera la suscripción.

Medido con `banco/bench_filtro_crudo.py` (30 conexiones x 20
subs x 10 filtros con 12 KB de clave desconocida, 72 MB que no
filtran nada): RSS del relay +94 MB con las suscripciones vivas
antes, +4 MB después; REQ honesto 1,5 ms en ambos.

La difusión en vivo ya no prueba cada evento contra todas las
suscripciones vivas: se indexan por kind (`candidatas` en
`lib/sesion.dart`, alta/baja/reemplazo/CLOSE/desconexión en el
mismo paso que `clientes`) y solo se prueban las del kind del
evento más las que tienen algún filtro sin `kinds` (un filtro
con `kinds: []` nunca coincide y no indexa). Antes eran
O(conexiones x 20 subs x 10 filtros) por evento en el hilo
principal — 200.000 filtros al tope de 1.000 conexiones — aunque
pidieran kinds ajenos; los tres sitios de difusión (EVENT,
NIP-43, NIP-29) usan el índice y los portones por conexión se
resuelven una vez por conexión candidata. Medido A/B con
`banco/bench_difusion_kinds.py` (90 conexiones x 20 subs x 10
filtros de kinds ajenos = 18.000 filtros vivos, ráfaga de 10
publicadores Python x 30 kind 1 pre-firmados): 730 ms
escaneando todo → 516 ms con índice, sin suscriptores
552-582 ms en ambas corridas (el ruido de la VM); el OK suelto
de un kind 1 con esos filtros había subido de 3,83 a 4,92 ms de
mediana. Semántica en `test/difusion_kinds_test.dart` (comodín,
mixta sin duplicar, `kinds: []`, reemplazo, CLOSE y REQ
rechazado bajan del índice).

La firma de un evento embebido ya verificado no se re-verifica:
repost NIP-18, zap request NIP-57, pedido DVM NIP-90 y
aprobación NIP-72 validan el evento embebido en el hilo
principal en cada publicación que lo trae, así que el duplicado
exacto de un repost —que ya salteaba la firma de afuera—
re-pagaba la Schnorr embebida (~1,7 ms sincrónicos). Ahora
`Evento.validar` cachea el resultado por id+sig (acotado a
1.024, se vacía entero al llenarse), consultado recién tras
`validarSinFirma`: el id ya es el hash de
pubkey/created_at/kind/tags/content, así que mismo id+sig es la
misma verificación y un contenido tocado cae en el hash antes
del cache. Medido con `banco/bench_embebido.py` (10 conexiones
Python x 50 duplicados de un repost kind 6): 692 →
1.930-2.711 duplicados/s en dos corridas. Semántica en
`test/validar_cache_test.dart`.

El token de delegación NIP-26 tampoco se re-verifica: el mismo
tag `delegation` viaja en cada nota del delegado y en cada
re-publicación del duplicado exacto, y la Schnorr del token
corría sincrónica en el hilo principal en cada `EVENT`. Ahora
`motivoDelegacionInvalida` cachea el resultado por
delegante+resumen+token (acotado a 1.024, clave de tamaño fijo:
las condiciones crudas no quedan retenidas), con las
condiciones contra kind/created_at probadas fuera del cache.

Medido con `banco/bench_delegacion.py` (10 conexiones Python x
50 duplicados de una nota kind 1 delegada, VM compartida con
otros tests): 147 → 1.024-1.239 duplicados/s. Semántica en
`test/nip26_test.dart`.

El mismo COUNT exacto repetido no re-escanea: `contar`
cachea el resultado por consulta+portones+grupos ocultos
(acotado a 64) y lo invalida con la generación de SQLite
(`total_changes` de esta conexión + `data_version` de las
demás), así guardar, borrado, vanish, purga NIP-40, RPC
NIP-86, moderación NIP-29 u otra conexión sobre la misma
base se refleja en el conteo siguiente sin acordarse en
cada camino. El COUNT amplio escaneaba el índice entero
por pedido, repetible 20 veces/s por conexión. Medido con
`banco/bench_count_cache.py` (200.000 kind 1 sembrados,
usuario Python por WS, mediana): kinds[1] 83,17→0,39 ms,
authors 301,92→0,59 ms y todo 93,16→0,51 ms, mismo conteo
exacto. Semántica en `test/count_cache_test.dart`.

Armar las candidatas de la difusión ya no hashea cada
suscripción por evento: `candidatas` deduplicaba con un Set
de vistas nuevo en cada difusión, aunque no hubiera ninguna
suscripción mixta (sin `kinds` y con kinds) que pudiera
salir dos veces — el caso común. Ahora sin mixtas se itera
el conjunto por kind tal cual (o se concatena con el de sin
`kinds` sin hashear) y solo con mixtas se paga el `contains`
por candidata. Medido A/B en la misma corrida con
`banco/bench_candidatas.dart` (1.800 candidatas kinds[1],
ninguna sin kinds): 1.878→8 µs/evento solo en armarlas; por
WS con usuarios Python (`banco/bench_candidatas.py`, 90
conexiones x 20 subs kinds[1] de autor ajeno, ráfaga de 100
kind 1, mediana de 3): 345 ms con candidatas contra 174 sin
suscriptores antes, 189 contra 232 después (el overhead
queda dentro del ruido). Semántica en
`test/difusion_kinds_test.dart`.

La huella Negentropy de un rango ya no suma todos sus ids:
es suma mód 2^256 + cantidad, así que la sesión guarda las
sumas prefijo por registro (32 bytes c/u, acotado por el tope
de registros por conexión) y cualquier rango sale O(1) por
resta de limbs. Antes cada NEG-MSG sobre el set máximo
re-sumaba 50.000 ids en el hilo principal — y variar el bound
en cada mensaje evadía cualquier cache por rango, sumando
además las cubetas al partir. Medido con
`banco/bench_neg_huella.py` (50.000 kind 1 sembrados, usuario
Python por WS, mediana): NEG-MSG repetido 11,6→0,7-0,9 ms y
con bound variable (~40.000 ids) 9,1→0,7 ms; el NEG-OPEN
queda igual dentro del ruido (la pasada O(n) se paga una vez
al crear la sesión en vez de dos huellas). Equivalencia con
desborde/borrow en `test/negentropy_test.dart`.

Los validadores "donde aparezca" nuevos también salen por
nombre de tag: `payto` (NIP-A3, `lib/destino_pago.dart`) y
`q` de quote repost (NIP-18, `lib/repost.dart`) escaneaban
la lista entera en cada EVENT aunque su tag no estuviera,
quedando fuera de la puerta `nombresTags` que ya tenían
zap/goal/client/imeta/i-k/t-r/emoji/content-warning/L-l/
proxy/subject/protegido/expiration; de paso el RegExp de
blancos de `payto` dejó de crearse por tag. Medido con
`banco/bench_cadena_validacion.dart` (cadena completa,
mediana de 9 rondas, evento nuevo por vuelta): nota kind 1
con 2.000 tags `e` 49,7→33,5-36,6 µs/evento en el hilo
principal (lo que queda es armar `nombresTags` una vez);
por WS con usuarios Python (`banco/bench_cadena_tags.py`,
10 conexiones x 50 duplicados de esa nota): 187→199
duplicados/s de mediana, dentro del ruido de la VM
compartida. Semántica en `test/nip18_test.dart` y
`test/nipa3_test.dart`.

La tumba del destinatario de un gift wrap 1059 ya no se
prueba con un SELECT por tag `p`: un wrap puede traer ~1.800
destinatarios en el mensaje de 128 KiB y `estaBorrado` pagaba
~1.800 selects en el hilo principal por EVENT, repetible con
el duplicado exacto que saltea Schnorr. Ahora se traen las
tumbas de ese id por la PK (tope 65; normalmente cero o una)
y se cruzan con los `p` en Dart, y solo con más de 64 tumbas
sembradas para el mismo id se prueba por lotes `IN` de 500.

Medido con `banco/bench_wrap_borrado.dart` (20.000 eventos
sembrados): `estaBorrado` de un wrap de 1.800 `p` sin tumba
17.091→9,5 µs/op; por WS con usuario Python
(`banco/bench_wrap_borrado.py`, duplicado de un wrap de 1.700
`p`, mensaje de 128.000 caracteres): OK `duplicate` mediano
84,65→22,56 ms (lo que queda es enmascarar/parsear/hash del
mensaje gigante). Semántica en `test/borrado_masivo_test.dart`.

Reabrir una base ya migrada ya no escanea `events`: el
backfill de `expiration` NIP-40 corría en cada arranque con
`expiration IS NULL AND tags LIKE '%"expiration"%'`, y casi
toda fila no expira y queda en NULL para siempre, así que el
arranque crecía linealmente con la historia. Ahora es
migración única (`user_version` 2, después del 1 del backfill
de tags; si el proceso muere a mitad, la versión no subió y se
repite), porque lo que entra por `guardar` ya trae la columna
poblada desde el tag; la purga de vencidos sigue corriendo
siempre por el índice. Medido con `banco/bench_apertura.dart`
(100.000 kind 1 sembrados, mediana de 7 reaperturas):
75,3→2,1 ms, y la fila vieja vencida con columna NULL en una
base `user_version` 1 igual se backfillea y se purga al abrir.

Semántica en `test/apertura_test.dart`.

El desafío AUTH NIP-42 se genera una vez por conexión y se
re-manda el mismo: cada REQ/COUNT/NEG-OPEN/EVENT que exige
auth volvía a generarlo (`Random.secure` + 32 bytes a hex,
~60-90 µs en el hilo principal) y pisaba el anterior, así un
cliente sin autenticar cobraba ese costo 20 veces/s por
conexión pidiendo kinds[1059] (x100 conexiones por IP) y el
AUTH que un cliente honesto ya estaba firmando con el primer
desafío quedaba inválido si otra suscripción suya disparaba
un segundo desafío en el medio. Medido con
`banco/bench_desafio_auth.py`: 50 REQ kinds[1059] en una
conexión daban 50 desafíos distintos y el AUTH con el primero
se rechazaba (mediana 0,64 ms/REQ); ahora 1 desafío, el AUTH
con el primero autentica (0,35 ms/REQ, VM compartida con el
otro reloj) y en inundación 10x60 REQ auth-required el EOSE
honesto esperó 212 ms con drenaje total de 369 ms. Semántica
en `test/desafio_auth_test.dart`.

## Configuración (relay.toml)

Todo lo ajustable vive en `relay.toml` (ruta por `RELAY_CONFIG` o
`./relay.toml` si existe; ejemplo completo y comentado en
`relay.ejemplo.toml`). Se lee **al inicio**, al arrancar, y los
cambios quedan aplicados desde ahí; sin hot-reload: para cambiar
algo se edita y se reinicia. Precedencia: variables de entorno >
`relay.toml` > defaults. Archivo inválido o clave desconocida =
aviso al arrancar y defaults, nunca crash.

- `[servidor]`: `nombre`, `software`, `version`, `descripcion`,
  `icono_url` (URL de perfil, NIP-11 `icon`; p. ej.
  `https://ejemplo.com/icono.png`), `banner_url`, `contacto`,
  `url`, `admins` (pubkeys), `pow_minimo`. Nombre/descripción/
  icono son el valor inicial: NIP-86 en runtime los pisa
  mientras el relay corre. Icono/banner vacíos no se declaran;
  URL que no sea http(s) se ignora con aviso.
- `[cache]`: **cada cache con su MB** y desalojo LRU por bytes
  estimados (se va el más viejo; llenar uno no desaloja de
  otro): `verificacion_mb` (firmas/tokens/puntos),
  `grupos_mb` (estados de grupo + conjuntos ocultos, cache
  **global** compartido entre sesiones, no por conexión),
  `conteos_mb`, `preparadas_mb`, `cola_salida_mb` (por
  conexión) y `sqlite_mb` (cache de páginas). Defaults suman
  464 MB de caches compartidos; bajar todo a ~128 MB o subir a
  GB es editar los números. `RELAY_RAM_MB` queda como atajo que
  reparte ese total en la proporción de los defaults.
- `[limites]`: `max_mensaje` (131072 = 128 KiB),
  `max_suscripciones`, `max_filtros`, `max_valores_filtro`,
  `max_limit`, `max_tags`, `max_autenticados_por_conexion`,
  `max_conexiones_por_ip`, `max_conexiones`, rate limit
  (`rafaga_mensajes`, `mensajes_por_segundo`) y
  `reconexion_espera_segundos`: enfriamiento de reconexión por
  IP tras desconexión por **abuso** (cola de salida llena,
  exceso de conexiones, rate-limit sostenido) — durante la
  espera el upgrade se rechaza 429 con `Retry-After`. Una
  desconexión normal no enfría: el honesto reconecta al
  instante. Default 0 (desactivado); el ejemplo muestra 5.
- `[publicacion]`: publicación propia NIP-65/66 hacia
  afuera. `auto_push = false` (**default**) = 65/66 de
  publicación propia **apagados**: el relay no publica nada
  afuera, cero conexiones salientes. `auto_push = true` los
  enciende: firma con su identidad su lista 10002, su
  auto-monitoreo 30166 y su anuncio 10166, y los manda por
  WebSocket a los `relays` semilla al arrancar y cada
  `intervalo_segundos`. Encenderlo publica la identidad y
  la URL del relay (`[servidor] url`, obligatoria para
  publicar; sin URL o sin semillas no publica y avisa) en
  esas semillas.

- `[database]`: cifrado opcional de la base SQLite.
  `encryption = "chacha20"` la guarda cifrada
  (ChaCha20-Poly1305) y al arrancar se pide la contraseña
  por consola, sin eco y dos veces si la base es nueva o
  todavía está plana (una base plana existente se detecta
  y se cifra sola en el lugar, conservando los eventos);
  si la variable de `key_env` (default `NDART_DB_KEY`) está
  en el entorno, se usa esa y no se pregunta. La contraseña
  nunca va en el TOML. Sin cifrado (`"none"`, default) no
  se pide nada. Costo medido: guardar ~10% más lento
  cifrado (plano 333-436 ev/s, cifrado 302-385 ev/s);
  consultas sin pérdida medible; abrir tarda 80-210 ms
  más, una sola vez, por derivar la clave.
- `[cli]` / `[red]`: correr en una laptop en casa.
  `config_cli = true` hace que al arrancar el asistente
  pregunte por consola la dirección DuckDNS, el token y si
  activar publicar en otros relays (`auto_push`, con sus
  semillas); lo respondido se guarda en `relay.toml` y
  `config_cli` queda en `false` (no pregunta de nuevo). El
  token DuckDNS es secreto: queda en tu `relay.toml` local
  (fuera de git) y nunca se imprime en logs. Con subdominio y
  token, la IP de DuckDNS se actualiza al arrancar y cada
  `duckdns_intervalo_minutos` (default 30). `upnp = true` pide
  al router abrir el puerto del relay (UPnP/NAT-PMP/NAT-PCP,
  paquete `port_forwarder`) y lo cierra al salir limpio; si el
  router no soporta, avisa y el relay anda igual. Si el router
  se apaga y vuelve o se pierde y recupera el wifi, el mapeo
  se re-pide solo sin reiniciar el relay (chequeo de IP local
  cada 15 s, refresco del mapeo cada 5 min por si el router
  reinició con la misma IP, reintento cada 1 min si el router
  todavía está arrancando; un mapeo de otra máquina nunca se
  toca). Con
  subdominio y sin `[servidor] url`, la URL pública queda
  `ws://<subdominio>.duckdns.org:<puerto>`: sin TLS es `ws://`
  y algunos clientes web exigen `wss://`. Con
  `wss_caddy = true`, Caddy (empaquetado junto al exe en
  Windows, Apache-2.0) saca el certificado Let's Encrypt solo
  y la dirección pasa a `wss://<subdominio>.duckdns.org`; en
  el router se abren 443 (wss) y 80 (certificado), y el
  puerto del relay solo si Caddy no anda (fallback `ws://`,
  con aviso claro). Y si tu proveedor te tiene en CGNAT,
  puede no entrar nadie de afuera pese a UPnP + DuckDNS.

## Windows (laptop, doble clic)

El workflow `.github/workflows/windows.yml` compila
`ndart.exe` en Windows (a mano con *Run workflow* o en cada
push a `main`) y lo sube como artifact `ndart-windows` junto
a `relay.ejemplo.toml`, un `relay.toml` listo para editar y
`caddy.exe` oficial (verificado por checksum) para wss.
Con doble clic la ventana **no se cierra sola**: al terminar
o fallar muestra el estado/error y espera Enter
(`--sin-pausa` o `RELAY_SIN_PAUSA=1` lo desactivan, para
servicio/headless). Para la primera vez, poné
`config_cli = true` en `[cli]` del `relay.toml`: pregunta
dirección y token DuckDNS y si publicar en otros relays, y
queda todo guardado.

Prueba de fuerza del límite por IP (`banco/bench_max_ip.py`,
`max_conexiones_por_ip = 10` en el TOML, 20 conexiones WS
simultáneas desde la misma IP): entraron 10, rechazadas 10 con
429 antes del upgrade, el honesto adentro publicó 10 EVENT OK
(latencia mediana 5,5 ms) y pidió REQ durante el intento, y al
cerrar una entró una nueva.


## Correr

```sh
dart pub get
dart run bin/relay_nostr.dart 7777 relay.db
# RELAY_ADMINS=<pubkey hex>[,...] admins NIP-86 extra
# RELAY_URL=ws://mi.relay         URL pública (NIP-62/86/98)
# RELAY_MIN_POW=12                dificultad PoW mínima NIP-13 (defecto 0)
# RELAY_PING_SEGUNDOS=30          ping WS; sin pong se corta (defecto 30)
# RELAY_HTTP_IDLE_SEGUNDOS=15     idle HTTP anti-slowloris (defecto 15)
# RELAY_ISOLATES_VERIFICACION=3   isolates Schnorr (defecto núcleos-1; 0 = sin pool)
# RELAY_COLA_VERIFICACION=512     cola de verificación acotada (defecto 512)
# RELAY_MAX_REGISTROS_NEG=50000   registros negentropy retenidos por conexión
# ws://0.0.0.0:7777   (GET / devuelve info NIP-11)
# Identidad propia: genera relay_identidad.key si no existe
# (600 en POSIX; en Windows icacls sin herencia, solo el
# usuario actual);
# imprime y expone en NIP-11 solo la pública (hex + npub).
```

## Test

```sh
dart test
```

- `test/ws_test.dart`: levanta el relay en puerto efímero, publica un
  evento firmado por WebSocket, lo pide con `REQ`, verifica
  `EVENT` + `EOSE`, rechaza un evento roto y comprueba que persiste
  en SQLite reabriendo la base.
- `test/interop_test.dart`: un evento de ejemplo de rust-nostr
  valida con nuestro id + firma propios.
- `test/nip09_test.dart`: borrado NIP-09 por WebSocket (tags `e`
  y `a`, rechazo a borrar lo ajeno y a re-publicar lo borrado).
  Lo mismo con usuarios Python: `python3 banco/nip09.py`.
- `test/limites_test.dart`: abuso rechazado por WS (mensaje
  gigante, tags, filtros, suscripciones) y `limit` acotado.
  Lo mismo con usuarios Python: `python3 banco/limites.py`.
- `test/nip40_test.dart`: expiración NIP-40 por WebSocket (vencido
  y tag mal formado rechazados, vencimiento en vivo purgado de
  SQLite, NIP-11 declara `[1, 9, 11, 40]`).
  Lo mismo con usuarios Python: `python3 banco/nip40.py`.
- `test/nip45_test.dart`: conteo NIP-45 por WebSocket (kind,
  autor, tags `#e`/`#t`, OR sin duplicar, `limit` no recorta,
  `CLOSED` ante filtro inválido, sin difusión en vivo,
  NIP-11 declara `[1, 9, 11, 40, 45]`).
  Lo mismo con usuarios Python: `python3 banco/nip45.py`.
- `test/nip50_test.dart`: búsqueda NIP-50 (`search` AND sin
  mayúsculas, relevancia, difusión en vivo, `CLOSED` si mal
  tipado). Python: `python3 banco/nip50.py`.
- `test/nip42_test.dart`: auth NIP-42 (desafío al pedir 1059,
  challenge falso/vencido rechazados). Python: `banco/nip42.py`.
- `test/nip17_test.dart`: 1059 solo al destinatario autenticado
  (anónimo y tercero autenticado no lo ven, ni en vivo).
  Python: `python3 banco/nip17.py`.
  NIP-11 declara `[1, 9, 11, 17, 40, 42, 45, 50]`.
- `test/nipc7_test.dart`: chat NIP-C7 kind 9 (en vivo, respuesta
  tag `q`, historial `#h`, filtro `#q`, rechazos vacío/q roto,
  C7 en `supported_nip_extensions`). Python: `banco/nipc7.py`
  (4 usuarios chateando).
- `test/nip70_test.dart`: protegido NIP-70 (anónimo y tercero
  autenticado rechazados con `auth-required` y sin guardar,
  autor autenticado sí, repost con protegido embebido rechazado,
  NIP-11 declara 70). Python: `python3 banco/nip70.py`.
- `test/nip10_test.dart` / `banco/nip10.py`: hilo NIP-10
  (raíz, respuesta `e` root, anidada root/reply, cita `q`,
  REQ ids+#e hilo completo, authors/kinds, `#q`, `#p`, en vivo
  por `#e`, NIP-11 declara 10).
- `test/nip25_test.dart` / `banco/nip25.py`: reacciones NIP-25
  (like/dislike/emoji custom en vivo por `#e`, direccionable
  `#a`, externa kind 17 `#i`, rechazos sin guardar, declara 25).
- `test/nip18_test.dart` / `banco/nip18.py`: reposts NIP-18
  (kind 6 embebido/vacío en vivo por `#e`, kind 16 de artículo
  por `#a`/`#k`, quote `#q`, 9 rechazos sin guardar, declara 18).
- `test/nip22_test.dart` / `banco/nip22.py`: comentarios NIP-22
  (primer nivel sobre artículo en vivo por `#A`, respuesta
  padre k=1111, externo `#I`, REQ `#A`/`#e`, 8 rechazos).
- `test/nip23_test.dart` / `banco/nip23.py`: artículo NIP-23
  (edición reemplaza por autor+`d`, versión vieja no pisa, mismo
  `d` de otro autor coexiste, borrador 30024, `#d`/`#t`, rechazos).
- `test/nip29_test.dart` / `banco/nip29.py`: grupo NIP-29
  (privado/restringido/cerrado, invitación un solo uso sin servir
  el código, moderator solo borra, pins 39005, leave, delete-group
  purga, metadata firmada por `self`).
- `test/nip28_test.dart` / `banco/nip28.py`: chat público
  NIP-28 (canal 40 en vivo, metadata 41, mensajes 42 raíz/reply
  por `#e`, ocultar 43, silenciar 44 por `#p`, 20 rechazos Dart
  sin guardar, declara 28).
- `test/nip52_test.dart` / `banco/nip52.py`: calendario
  NIP-52 (31923 en vivo por `#D` y reemplazo por `d`, 31922
  por fecha y solo con `name`, calendario 31924 y pedido de
  inclusión por `#a`, RSVP 31925 por `#a`/`#p`, 33 rechazos
  Dart sin guardar, declara 52).
- `test/nip53_test.dart` / `banco/nip53.py`: actividades en
  vivo NIP-53 (30311 completo en vivo y cierre ended que
  reemplaza por `d`, espacio 30312 + sala 30313 por `a`,
  chat 1311 por `#a`, presencia 10312 que reemplaza,
  filtros `#a`/`#d`/`#p`/`#t`, 29 rechazos Dart / 13 Python
  sin guardar, declara 53).
- `test/nip99_test.dart` / `banco/nip99.py`: clasificados
  NIP-99 (30402 completo del ejemplo de la spec en vivo,
  edición a sold reemplaza por `d` y versión vieja no pisa,
  mínimo con price recurrente en btc, borrador 30403
  incompleto, filtros `#d`/`#t`/`#g`, 29 rechazos Dart /
  11 Python sin guardar, declara 99).
- `test/nip54_test.dart` / `banco/nip54.py`: wiki NIP-54
  (30818 del ejemplo de la spec en vivo, edición reemplaza
  por `d` y versión vieja no pisa, mismo tema de tres
  autores con fork/defer, `d` ñoño, redirect 30819
  btc->bitcoin, merge 818 por `#p`/`#a`, normalización de
  la spec, 32 rechazos Dart / 10 Python sin guardar,
  declara 54).
- `test/nip84_test.dart` / `banco/nip84.py`: destacados
  NIP-84 (fragmento de artículo en vivo por `#a`/`#e` con
  p author/editor y context, quote highlight por `#r` con
  source/mention, libro por `#i`, audio con content vacío,
  texto sin fuente entra, 26 rechazos Dart / 13 Python sin
  guardar, declara 84).
- `test/nip24_test.dart` / `banco/nip24.py`: metadata NIP-24
  (perfil completo en vivo, birthday parcial, deprecados,
  nota por `#t`, `r` spotify: de NIP-38, 18 rechazos Dart /
  7 Python sin pisar el perfil válido, declara 24).
- `test/nip94_test.dart` / `banco/nip94.py`: metadata de
  archivo NIP-94 (1063 completo en vivo, mínimo solo
  url/m/x/ox, consultas `#x`/`#m`/`#i`, 25 rechazos Dart /
  6 Python sin guardar, declara 94).
- `test/nip96_test.dart` / `banco/nip96.py`: archivos HTTP
  NIP-96 (lista 10096 en vivo que reemplaza, otra de otro
  autor convive, helpers well-known/delegación/URLs/subida,
  11 rechazos Dart / 7 Python sin guardar ni pisar la
  válida, declara 96).
- `test/nip71_test.dart` / `banco/nip71.py`: video NIP-71
  (21 completo en vivo con HLS + pista de audio, 22 mínimo,
  34235 editado reemplaza por `d`, 34236 mínimo, filtros
  `#d`/`#t`/`#p`, 30 rechazos Dart / 6 Python sin guardar,
  declara 71).
- `test/nip68_test.dart` / `banco/nip68.py`: fotos NIP-68
  (20 completo del ejemplo de la spec en vivo, mínimo webp,
  png con content-warning sin motivo, filtros
  `#m`/`#x`/`#t`/`#g`/`#p`, 26 rechazos Dart / 9 Python sin
  guardar, declara 68).
- `test/nip92_test.dart` / `banco/nip92.py`: adjuntos
  NIP-92 (nota foto+video en vivo, perfil picture/banner,
  mínimo url+m sin URL en content, 29 rechazos Dart /
  6 Python sin guardar, declara 92).
- `test/nip30_test.dart` / `banco/nip30.py`: emoji custom
  NIP-30 (set 30030, nota con dirección del set, perfil kind 0
  y comentario 1111 en vivo/REQ, `:shortcode:` sin tag entra,
  11 rechazos Dart / 6 Python sin guardar, declara 30).
- `test/nip31_test.dart` / `banco/nip31.py`: resumen NIP-31
  (kind custom 7777 con `alt` en vivo y por REQ intacto, sin
  `alt` y con `alt` largo entran igual, 6 rechazos Dart /
  6 Python sin guardar, declara 31).
- `test/nip26_test.dart` / `banco/nip26.py`: firma delegada
  NIP-26 (nota del delegado con tag `delegation` en vivo y
  por REQ, token del delegante sobre delegado+condiciones,
  varios `kind=` y sin tag entran, 11 rechazos Dart /
  11 Python sin guardar, declara 26).
- `test/nip05_test.dart` / `banco/nip05.py`: identificador
  DNS NIP-05 (perfil en vivo, raíz `_@domain`, forma completa,
  ficha 31990, vacío retira, 19 rechazos Dart / 12 Python sin
  pisar el perfil válido, declara 5).
- `test/nip04_test.dart` / `banco/nip04.py`: DM legacy
  NIP-04 (ida y vuelta tras el portón AUTH, evento kind 4
  real de rust-nostr, DM a uno mismo, espía/curioso sin verlo
  en vivo ni guardado, EOSE auth, 13 rechazos Dart / 5 Python
  sin guardar; el banco cifra/descifra de verdad con ECDH +
  AES-256-CBC puro validado FIPS-197, declara 4).
- `test/nip02_test.dart` / `banco/nip02.py`: seguidos NIP-02
  (seguir/dejar de seguir en vivo, relay hint+petname+content
  JSON, 5 rechazos Dart / 4 Python sin pisar la válida, declara 2).
- `test/nip51_test.dart` / `banco/nip51.py`: listas NIP-51
  (mute reemplazable, sets coexisten/reemplazan por `d`, en
  vivo por `#d`, 11 rechazos sin guardar, declara 51 no 65).
- `test/nip56_test.dart` / `banco/nip56.py`: reportes NIP-56
  (nota/perfil/blob en vivo por `#p`, filtros `#e`/`#x`/`#l`,
  9 rechazos sin guardar, nota reportada sigue servida).
- `test/nip32_test.dart` / `banco/nip32.py`: etiquetas NIP-32
  (licencia en vivo por `#l`, tema `#t`, objetivos `r`/`a`/`t`,
  `ugc` sin `L`, auto-reporte kind 1 por `#l`, 12 rechazos
  Dart sin guardar, declara 32).
- `test/nip58_test.dart` / `banco/nip58.py`: insignias NIP-58
  (definición/edición 30009, premio 8 en vivo por `#p`, perfil
  10008 + set 30008, filtros `#a`/`#p`/`#d`, 16 rechazos Dart
  sin guardar, declara 58).
- `test/nip59_test.dart` / `banco/nip59.py`: gift wrap
  NIP-59 (rumor 14 -> sello 13 -> wrap 1059 real abierto
  por la destinataria, 21059 en vivo solo a ella y no
  guardado, REQ/COUNT 21059 sin auth, borrado kind 5 del
  destinatario sin resurrección, 10 rechazos Dart / 4
  Python sin guardar, declara 59).
- `test/nip57_test.dart` / `banco/nip57.py`: zaps NIP-57
  (nota con splits, 9734 rechazado en relay, receipt 9735
  BOLT11 en vivo por `#p`/`#e` y de artículo por `#a`,
  24 receipts + 6 tags zap rechazados Dart / 7+1 Python
  sin guardar, declara 57).
- `test/nip75_test.dart` / `banco/nip75.py`: objetivos de
  zap NIP-75 (9041 completo del ejemplo en vivo, mínimo,
  artículo 30023 con tag `goal`, 22+3 rechazos Dart / 11
  Python sin guardar, declara 75).
- `test/nip89_test.dart` / `banco/nip89.py`: manejadores
  de app NIP-89 (ficha 31990 completa en vivo y mínima,
  recomendación 31989, nota con tag `client`, REQ `#d`/`#k`
  de la spec, edición de ficha y retiro de recomendación,
  34 rechazos Dart / 14 Python sin guardar, declara 89).
- `test/nip39_test.dart` / `banco/nip39.py`: identidades
  externas NIP-39 (reclamos del ejemplo de la spec +
  bluesky/discord/desconocida en vivo, filtro `#i`,
  reemplazo y retiro con lista vacía, mastodon con puerto,
  tag `i` NIP-73 en kind 1 intacto, 19 rechazos Dart / 8
  Python sin guardar ni pisar la válida, declara 39).
- `test/nip73_test.dart` / `banco/nip73.py`: contenido
  externo NIP-73 (18 tipos de la tabla en vivo, dos `i` con
  un `k`, reacción 17 podcast, comentario `I`/`K`, destacado
  `i` sin `k`, filtros `#i`/`#k`/`#I`, 22+1 rechazos Dart /
  10 Python sin guardar, declara 73).
- Benchmark por todo: `python3 banco/benchmark_todo.py` (10
  usuarios: notas/chat/artículos/grupo/DM/búsqueda/conteo/auth,
  ev/s + latencia OK + línea base SQL restada).
- `test/nip13_test.dart` / `banco/nip13.py`: PoW NIP-13
  (ejemplos de la spec, minado con compromiso, mínima 12
  rechaza `pow:` suerte/sin compromiso/no alcanzado).
- `test/nip14_test.dart` / `banco/nip14.py`: asunto NIP-14
  (raíz en vivo, respuesta `Re:` de otro usuario, asunto
  >80 entra, 6 rechazos Dart / 5 Python sin guardar,
  declara 14).
- `test/nip15_test.dart` / `banco/nip15.py`: mercado NIP-15
  (puesto/producto/vidriera/subasta/oferta/confirmación en
  vivo, edición reemplaza, filtros `#t`/`#d`, 17 rechazos
  Dart / 8 Python sin guardar, declara 15).
- `test/nip62_test.dart` / `banco/nip62.py`: vanish ALL_RELAYS y
  por URL propia, ajeno no aplica, anti-rebroadcast.
- `test/nip67_test.dart` / `banco/nip67.py`: EOSE finish/more/auth.
- `test/nip43_test.dart` / `banco/nip43.py`: invite/join/leave,
  13534/8000/8001 firmados por `self`.
- `test/nip78_test.dart` / `banco/nip78.py`: datos de app
  NIP-78 (30078 reemplaza por `d`, 78 coexisten por grupo;
  publicar/pedir/contar/reconciliar sin auth = auth-required,
  otro autenticado no ve ni cuenta lo ajeno ni en vivo,
  30078 sin `d`/vacío/doble rechazado, declara 78).
- `test/nip77_test.dart` + `test/negentropy_test.dart` /
  `banco/nip77.py`: reconciliación have/need exacta contra el
  relay y núcleo binario V1 (vectores compartidos Dart/Python).
- `test/nip86_test.dart` / `banco/nip86.py`: JSON-RPC NIP-98,
  401, bans, kinds, claim usable en join, rol en 13534, blockip.
- `test/nip98_test.dart` / `banco/nip98.py`: token HTTP 27235
  válido (u ws/http, con query) y 16 rechazos Dart / 12 Python
  con 401 (vencido/futuro, método, URL/query, payload, content,
  duplicados, firma, no admin), 27235 por WS rechazado sin
  difundir, declara 98.
- `test/nip36_test.dart` / `banco/nip36.py`: aviso de
  contenido NIP-36 (ejemplo de la spec con `L`/`l` en vivo,
  sin motivo, artículo 30023, nota común sin esconder,
  filtros `#L`/`#l`, 5 rechazos Dart / 5 Python sin
  guardar, declara 36).
- `test/nip34_test.dart` / `banco/nip34.py`: git NIP-34
  (repo 30617 + estado 30618 en vivo y reemplazo por `d`,
  patch 1617 root, PR 1618 + update 1619, issue 1621 con
  etiqueta libre y comentario 1111, aplicado 1631/cerrado
  1632, grasp 10317, filtros `#a`/`#d`/`#r`/`#e`,
  26 rechazos Dart / 11 Python sin guardar, declara 34).
- `test/nip85_test.dart` / `banco/nip85.py`: aserciones de
  confianza NIP-85 (30382 rank 89→91 con reemplazo, 30383,
  30384, 30385 ISBN con `k`, 10040 público con dos
  proveedores y privado NIP-44 que descifra, filtros
  `#d`/`#k`, 21 rechazos Dart / 7 Python sin guardar,
  declara 85).
- `test/nip46_test.dart` / `banco/nip46.py`: firma remota
  NIP-46 (connect/sign_event cifrados NIP-44 de verdad ida y
  vuelta con nota firmada por el bunker, espía autenticado y
  curioso amplio sin ver el 24133, REQ sin auth auth-required,
  efímero sin guardar con COUNT 0, 8 rechazos Dart / 5 Python
  sin difundir, declara 46).
- `test/nip47_test.dart` / `banco/nip47.py`: Wallet Connect
  NIP-47 (info 13194 público reemplazado, pay_invoice 23194
  cifrado NIP-44 de verdad y respuesta 23195 con `e` ida y
  vuelta, legacy NIP-04 sin tag, notificación 23197, espía y
  curioso sin ver lo privado, efímeros sin guardar con
  COUNT 0, 16 rechazos Dart / 5 Python sin difundir,
  declara 47).
- `test/nipa0_test.dart` / `banco/nipa0.py`: voz NIP-A0
  (ejemplo de la spec 1222 con imeta waveform/duration,
  simple con `t`/`g`, respuesta 1244 primer nivel y anidada,
  hilo por `#E` y directas por `#e`, 12 rechazos Dart /
  12 Python sin guardar, declara A0 en extensiones).
- `test/nip33_test.dart` / `banco/nip33.py`: direccionables
  NIP-33 (hoy texto en NIP-01) por coordenada kind:pubkey:d
  (v2 reemplaza a v1 en vivo y por `#d`, vieja tardía duplicate
  sin difundir, otra `d`/autor/kind conviven, empate gana el id
  menor, sin `d` = `d` vacío, varios `d` manda el primero,
  cita `a` por `#a`, bordes 30000/39999 reemplazan y 40000
  regular guarda todo, borrado por coordenada con tumba),
  declara 33.
- `test/nip65_test.dart` / `banco/nip65.py`: lista de relays
  NIP-65 (10002 de la spec en vivo, reemplazo, otro autor,
  `#r`, 6 rechazos Dart / 5 Python sin guardar, declara 65).
- `test/nip66_test.dart` / `banco/nip66.py`: monitoreo
  NIP-66 (30166 de la spec en vivo que reemplaza por `d`,
  otro monitor, anuncio 10166, `#d`, 15 rechazos Dart / 8
  Python sin guardar, declara 66).
- `test/publicacion_relay_test.dart`: auto_push apagado no
  manda nada a la semilla local; encendido llegan firmados
  el 10002/30166/10166 propios; sin URL no publica.
- `test/nip64_test.dart` / `banco/nip64.py`: ajedrez NIP-64
  (kind 64 con PGN en content validado por el relay como
  permite la spec: ejemplos `*`, `1. e4 *`, Fischer vs
  Spassky con `alt`, base de dos partidas, variante con
  NAG/glifo/comentarios, enroque con ceros y promoción sin
  `=`; la legalidad de jugadas es del cliente, 17 rechazos
  Dart / 11 Python sin guardar, declara 64).
- `test/nip90_test.dart` / `banco/nip90.py`: DVM NIP-90
  (pedido 5001 completo en vivo, feedback processing y
  payment-required con amount+bolt11, resultado 6001 con
  request firmado coherente, encadenado i job/event, pedido
  y resultado cifrados, REQ por `#e`/`#p`, 34 rechazos Dart
  / 12 Python sin guardar, declara 90).
- `test/nip87_test.dart` / `banco/nip87.py`: mints ecash
  NIP-87 (anuncio Cashu 38172 y Fedimint 38173 en vivo,
  recomendaciones 38000 con u/a marcados, filtros
  `#k`/`#d`/`#u`, reemplazo por autor+kind+d, 28 rechazos
  Dart / 14 Python sin guardar ni pisar lo válido, declara
  87).
- `test/nip60_test.dart` / `banco/nip60.py`: billetera Cashu
  NIP-60 (17375/7375/7376/7374 cifrados NIP-44 a uno mismo en
  vivo, REQ authors+kinds y descifrado, `#e` redeemed,
  reemplazo de billetera, gasto con kind 5 + `k` 7375 sin
  resucitar, 18 rechazos Dart / 9 Python sin guardar, declara
  60).
- `test/nip61_test.dart` / `banco/nip61.py`: nutzaps NIP-61
  (info 10019 en vivo y reemplazo con pubkey `02…`, nutzap
  9321 con dos proofs P2PK —uno con dleq— a una nota y otro
  por coordenada `a` a un artículo, recepción `#p`+`#u`,
  cobro 7376 `redeemed` + `p` emisora, 36 rechazos Dart / 10
  Python sin guardar ni pisar lo válido, declara 61).
- `test/nip69_test.dart` / `banco/nip69.py`: orden P2P
  NIP-69 (ejemplo de la spec en vivo, buy con rango `fa` y
  `pm` por comas, reemplazo a `success`, REQ
  `#f`/`#k`/`#s`/`#y`/`#z`, 24 rechazos Dart / 12 Python sin
  guardar ni pisar lo válido, declara 69).
- `test/nip48_test.dart` / `banco/nip48.py`: eventos
  puenteados NIP-48 (ejemplo activitypub de la spec,
  atproto, rss con guid, web, protocolo custom y artículo
  30023 en vivo y por REQ, nota sin proxy común, 18
  rechazos Dart / 9 Python sin guardar, declara 48).
- `test/nip72_test.dart` / `banco/nip72.py`: comunidades
  moderadas NIP-72 (definición 34550 completa en vivo y
  reemplazo por autor+`d`, post 1111 raíz `A`/`K=34550`,
  aprobación 4550 de moderador y de cualquiera con
  cross-post a dos comunidades, solo-`a` sin embebido y
  `e`+`a` con embebido, REQ `#a`/`#e`, 28 rechazos Dart /
  8 Python sin guardar, declara 72).
- `test/nip82_test.dart` / `banco/nip82.py`: software
  NIP-82 (ficha 32267 completa en vivo y reemplazo por
  autor+`d`, assets 3063 APK Android y Linux, release
  30063 con `d=i@version`, set 30267, prueba 30509,
  catálogo 10067 con reemplazo, REQ `#f`/`#i`/`#d`, 31
  rechazos Dart / 10 Python sin guardar, declara 82).
- `test/nipc0_test.dart` / `banco/nipc0.py`: fragmentos de
  código NIP-C0 (ejemplo de la spec 1337 en vivo, mínimo,
  multi-licencia con referencia + deps + repo coordenada
  30617, `c++`, filtro `#l`, 17 rechazos Dart / 7 Python
  sin guardar, declara C0 en extensiones).
- `test/nipb0_test.dart` / `banco/nipb0.py`: marcadores web
  NIP-B0 (ejemplo de la spec en vivo, http con esquema,
  mínimo, mismo `d` otro autor, comentario 1111 raíz
  `A`/`K=39701`, edición reemplaza, REQ `#d`/`#t`, 14
  rechazos Dart / 7 Python sin guardar, declara B0 en
  extensiones).
- `test/nipa4_test.dart` / `banco/nipa4.py`: mensajes
  públicos NIP-A4 (kind 24 a uno con hint y a varios con
  expiración, cita `q`, reacción con `k=24`, REQ `#p`
  por destinatario, 10 rechazos Dart / 5 Python sin
  guardar, declara A4 en extensiones).
- `test/nipa3_test.dart` / `banco/nipa3.py`: destinos de
  pago NIP-A3 (ejemplo de la spec kind 10133 en vivo,
  reemplazo por autor con tipos comunes y mismo tipo dos
  veces, otro autor convive, lista vaciada sin `payto`,
  10 rechazos Dart / 5 Python sin guardar ni pisar la
  válida, declara A3 en extensiones).
- `test/nip7d_test.dart` / `banco/nip7d.py`: hilos de
  foro NIP-7D (ejemplo de la spec kind 11 en vivo, sin
  title, con hashtag/mención, respuestas 1111 raíz
  `K=11` y anidada, REQ `kinds: [11]`/`#E`/`#t`, 9
  rechazos Dart / 5 Python sin guardar, declara 7D en
  extensiones).
- `test/nip5a_test.dart` / `banco/nip5a.py`: nsites
  NIP-5A (ejemplos raíz 15128 y nombrado 35128 de la spec
  en vivo con agregado recomputado, copia `a`+`A`,
  snapshots 5128 de raíz y de copia, reemplazo raíz y
  nombrado, REQ `#d`/`#x`/`#a`, 31 rechazos Dart / 10
  Python sin guardar ni pisar el válido, declara 5A en
  extensiones).
- `test/nip27_test.dart` / `banco/nip27.py`: referencias
  NIP-27 (ejemplo de la spec con tag `p`, cita `nevent` por
  `#q`, mención sin tags que no notifica, inválida como texto
  libre, artículo 30023 con mención; declara 27).
- `test/nipf4_test.dart` / `banco/nipf4.py`: podcasts
  NIP-F4 (metadata 10154 con autores host/editor que
  reemplaza y la vieja no pisa, episodio 54 con dos
  audios en vivo, authored 10064 y favoritos 10054 por
  `#p`, 18 rechazos Dart / 9 Python sin guardar ni pisar
  la metadata válida, declara F4 en extensiones).
- `test/nipcd_test.dart` / `banco/nipcd.py`: comandos
  slash NIP-CD (ejemplo de la spec `/ban` 31992 en vivo que
  reemplaza por `d`, otro `d` convive, instalados 10992,
  invocación kind 9 con calificador, parser/alcance de la
  librería de ejecutor, 20 rechazos Dart / 9 Python sin
  guardar, declara CD en extensiones).
- `test/nipcc_test.dart` / `banco/nipcc.py`: geocaching
  NIP-CC (tesoro 37516 de la spec en vivo que reemplaza
  por `d`, first-to-find+art con mission, log 7516
  verificado con 7517 embebido, dnf/retiro 1111,
  colección 37517 por `#a`/`#g`, 28 rechazos Dart / 10
  Python sin guardar ni pisar la ficha, declara CC en
  extensiones).
- `test/nipb7_test.dart` / `banco/nipb7.py`: Blossom
  NIP-B7 (lista 10063 de servidores en orden de
  preferencia en vivo que reemplaza, otra de otro autor
  convive, helpers BUD-03 hash última aparición de 64 hex
  y URLs alternativas con extensión, 11 rechazos Dart / 7
  Python sin guardar ni pisar la válida, declara B7 en
  extensiones).
- Banco completo, un test Python por NIP, de a uno y en orden:
  `python3 banco/correr_todos.py` (resumen pasa/falla, exit != 0
  si alguno falla). NIP-11 declara
  `[1, 2, 3, 4, 5, 9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 42, 43, 44, 45, 46, 47, 48, 50, 51, 52, 53, 54, 56, 57, 58, 59, 60, 61, 62, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 75, 77, 78, 82, 84, 85, 86, 87, 88, 89, 90, 92, 94, 98, 99]` + 5A/7D/A0/A3/A4/B0/B7/C0/C7/CC/CD/F4.
  NIP-65/66 declarados; publicación propia solo con
  `[publicacion] auto_push = true` (default apagada).

## Estructura (un archivo, una responsabilidad)

| Archivo | Qué hace |
|---|---|
| `bin/relay_nostr.dart` | arranque mínimo |
| `lib/relay.dart` | servidor HTTP/WS y despacho |
| `lib/sesion.dart` | clientes y suscripciones |
| `lib/cola_salida.dart` | cola de salida por conexión (backpressure, bytes UTF-8) |
| `lib/handlers/evento_handler.dart` | mensaje `EVENT` (flujo: firma, cadena, guardar) |
| `lib/handlers/portones_evento.dart` | portones de entrada EVENT (98/13/86/62/70/78/37) |
| `lib/handlers/validadores_contenido.dart` | cadena de forma 1/4 (C7/99/15/B0/A4/A3/7D/03/5A/54/84/57/75/89/23) |
| `lib/handlers/validadores_sociales.dart` | cadena de forma 2/4 (34/02/25/18/22/56/C0/14/32/58/38/88/64/90) |
| `lib/handlers/validadores_multimedia.dart` | cadena de forma 3/4 (94/92/71/68/F4/59/46/04/47/28/52/53/85) |
| `lib/handlers/validadores_listas.dart` | cadena de forma 4/4 (B7/65/66/51/CD/39/87/60/61/69/37/78/35/72/82/73/05/24/30/36/31/26/48/A0) |
| `lib/handlers/difusion_evento.dart` | difusión en vivo con portones por conexión |
| `lib/handlers/req_handler.dart` | mensaje `REQ` |
| `lib/handlers/close_handler.dart` | mensaje `CLOSE` |
| `lib/handlers/count_handler.dart` | mensaje `COUNT` (NIP-45) |
| `lib/handlers/auth_handler.dart` | mensaje `AUTH` (NIP-42) |
| `lib/autenticacion.dart` | validación kind 22242 (NIP-42) |
| `lib/busqueda.dart` | términos `search` (NIP-50) |
| `lib/chat_c7.dart` | validación chat kind 9 / tag `q` (NIP-C7) |
| `lib/codigo.dart` | validación fragmentos de código kind 1337 (NIP-C0) |
| `lib/marcador_web.dart` | validación marcadores web kind 39701 (NIP-B0) |
| `lib/mensaje_publico.dart` | validación mensajes públicos kind 24 (NIP-A4) |
| `lib/destino_pago.dart` | validación destinos de pago `payto` kind 10133 (NIP-A3) |
| `lib/foro.dart` | validación hilos de foro kind 11 (NIP-7D) |
| `lib/sitio_nsite.dart` | validación manifiestos nsite 15128/35128 y snapshot 5128, agregado SHA-256 (NIP-5A) |
| `lib/perfil.dart` | validación metadata kind 0 y tags `t`/`r` (NIP-24) |
| `lib/emoji.dart` | validación tag `emoji` / set 30030 (NIP-30) |
| `lib/aviso_contenido.dart` | validación tag `content-warning` (NIP-36) |
| `lib/resumen_alternativo.dart` | validación tag `alt` (NIP-31) |
| `lib/delegacion.dart` | validación tag `delegation`, token y condiciones (NIP-26) |
| `lib/referencias_texto.dart` | referencias `nostr:` en el texto: extraer, tags `p`/`q`, reemplazar (NIP-27) |
| `lib/menciones_legadas.dart` | menciones legadas `#[index]`: extraer, reemplazar, crear reusando tag (NIP-08) |
| `lib/nip06.dart` + `lib/palabras_bip39.dart` | derivación BIP39/BIP32 desde frase mnemónica, lista inglesa (NIP-06, librería, no declarado) |
| `lib/nip07.dart` | interfaz `window.nostr`: getPublicKey/signEvent/nip44 sin exponer la privada (NIP-07) |
| `lib/nip55.dart` | firmante Android: solicitud/resultado, Intent/Content Resolver/web, firmante local (NIP-55) |
| `lib/voz.dart` | validación mensajes de voz 1222/1244 (NIP-A0) |
| `lib/ajedrez.dart` | validación sintáctica PGN kind 64 (NIP-64) |
| `lib/archivo.dart` | validación metadata de archivo kind 1063 (NIP-94) |
| `lib/archivos_http.dart` | lista de servidores de archivos 10096 + well-known/URLs/subida (NIP-96) |
| `lib/imeta.dart` | validación adjuntos `imeta` (NIP-92) |
| `lib/video.dart` | validación video 21/22/34235/34236 (NIP-71) |
| `lib/foto.dart` | validación fotos kind 20 (NIP-68) |
| `lib/podcast.dart` | validación podcasts 10154/54/10064/10054 (NIP-F4) |
| `lib/comando_slash.dart` | validación comandos slash 31992/10992 + parser de invocación/alcance (NIP-CD) |
| `lib/blossom.dart` | validación lista Blossom 10063 + hash/URLs alternativas BUD-03 (NIP-B7) |
| `lib/geocaching.dart` | validación geocaching 37516/7516/7517/37517 + log 1111 (NIP-CC) |
| `lib/lista_relays.dart` | validación lista de relays 10002 (NIP-65) |
| `lib/monitoreo_relay.dart` | validación descubrimiento 30166 + anuncio 10166 (NIP-66) |
| `lib/publicacion_relay.dart` | publicación propia 65/66 a semillas, solo con auto_push |
| `lib/nips_soportados.dart` | lista NIP-11 declarada, un solo lugar |
| `lib/clasificado.dart` | validación clasificados 30402/30403 (NIP-99) |
| `lib/wiki.dart` | validación wiki 30818/818/30819 y normalización del `d` (NIP-54) |
| `lib/destacado.dart` | validación destacados 9802, quote source/mention (NIP-84) |
| `lib/aserciones.dart` | validación aserciones 30382-30385 y proveedores 10040 (NIP-85) |
| `lib/zap.dart` | validación zap receipt 9735 BOLT11 y tag zap splits (NIP-57) |
| `lib/objetivo_zap.dart` | validación objetivos de zap 9041 y tag goal (NIP-75) |
| `lib/dvm.dart` | validación DVM pedido 5000-5999 / resultado 6000-6999 / feedback 7000 (NIP-90) |
| `lib/identidades_externas.dart` | validación identidades externas kind 10011 (NIP-39) |
| `lib/mint_ecash.dart` | validación mints ecash 38000/38172/38173 (NIP-87) |
| `lib/cashu.dart` | validación billetera Cashu 17375/7375/7376/7374 cifrada (NIP-60) |
| `lib/nutzap.dart` | validación nutzaps info 10019 / nutzap 9321 P2PK (NIP-61) |
| `lib/orden_p2p.dart` | validación orden P2P kind 38383 (NIP-69) |
| `lib/puenteado.dart` | validación tag proxy de eventos puenteados (NIP-48) |
| `lib/comunidad.dart` | validación comunidades moderadas 34550/4550 (NIP-72) |
| `lib/software.dart` | validación software 32267/30063/3063/30267/30509/10067 (NIP-82) |
| `lib/contenido_externo.dart` | validación contenido externo `i`/`k` e `I`/`K` (NIP-73) |
| `lib/contactos.dart` | validación lista de seguidos kind 3 (NIP-02) |
| `lib/identificador_dns.dart` | validación identificador `nip05` kind 0 / ficha 31990 (NIP-05) |
| `lib/reaccion.dart` | validación reacciones kind 7/17 (NIP-25) |
| `lib/reporte.dart` | validación reportes kind 1984 (NIP-56) |
| `lib/etiqueta.dart` | validación etiquetas kind 1985 y `L`/`l` (NIP-32) |
| `lib/git.dart` | validación git 30617/30618/1617/1618/1619/1621/1630-1633/10317 (NIP-34) |
| `lib/insignia.dart` | validación insignias 30009/8/10008/30008 (NIP-58) |
| `lib/gift_wrap.dart` | gift wrap 1059/21059 y sello 13 (NIP-59) |
| `lib/mensaje_directo.dart` | validación DM legacy kind 4, solo autor/destinatario auth (NIP-04) |
| `lib/firma_remota.dart` | firma remota 24133, solo al destinatario auth (NIP-46) |
| `lib/billetera.dart` | Wallet Connect 13194/23194/23195/23196/23197, privado solo al destinatario auth (NIP-47) |
| `lib/canal.dart` | validación chat público 40/41/42/43/44 (NIP-28) |
| `lib/calendario.dart` | validación calendario 31922/31923/31924/31925 (NIP-52) |
| `lib/en_vivo.dart` | validación actividades en vivo 30311/30312/30313/10312/1311 (NIP-53) |
| `lib/repost.dart` | validación reposts kind 6/16 y quote `q` (NIP-18) |
| `lib/comentario.dart` | validación comentarios kind 1111 raíz/padre (NIP-22) |
| `lib/articulo.dart` | validación artículos kind 30023/30024 (NIP-23) |
| `lib/grupo_nip29.dart` | grupos NIP-29: re-exporta los módulos de grupo |
| `lib/estado_grupo.dart` | `EstadoGrupo`: miembros, roles, metadata, flags, pins (29) |
| `lib/tags_grupo.dart` | helpers de tags y fila SQLite de grupo (29) |
| `lib/cache_grupos.dart` | caches LRU acotadas de estado y ocultos (29) |
| `lib/reconstruccion_grupo.dart` | estado desde la secuencia de moderación (29) |
| `lib/grupos_ocultos.dart` | grupos privados/ocultos por autenticados (29) |
| `lib/porton_grupo.dart` | portón de lectura y difusión en vivo (29) |
| `lib/publicacion_grupo.dart` | metadata 39000-39005 firmada por el relay (29) |
| `lib/validacion_grupo.dart` | validación de eventos de grupo (29) |
| `lib/moderacion_grupo.dart` | moderación 9000-9010, un método por kind (29) |
| `lib/membresia_grupo.dart` | invitación, join y leave 9009/9021/9022 (29) |
| `lib/invitaciones_grupo.dart` | código de invitación solo como hash (29) |
| `lib/asunto.dart` | validación tag `subject` kind 1 (NIP-14) |
| `lib/mercado.dart` | validación mercado 30017/30018/30019/30020/1021/1022 (NIP-15) |
| `lib/pow.dart` | dificultad/minado/compromiso PoW (NIP-13) |
| `lib/protegido.dart` | evento protegido tag `-` / repost embebido (NIP-70) |
| `lib/vanish.dart` | relays del vanish y si aplica acá (NIP-62) |
| `lib/acceso.dart` | firma 13534/8000/8001/33534/28935 (NIP-43) |
| `lib/gestion.dart` | tablas SQLite gestión/miembros/roles/claims/vanish |
| `lib/gestion_rpc.dart` | JSON-RPC NIP-86 (admin vía NIP-98) |
| `lib/autorizacion_http.dart` | validación token HTTP kind 27235 (NIP-98) |
| `lib/negentropy.dart` | núcleo binario Negentropy V1 (NIP-77) |
| `lib/datos_app.dart` | datos de app 78/30078 privados (NIP-78) |
| `lib/handlers/neg_handler.dart` | `NEG-OPEN`/`NEG-MSG`/`NEG-CLOSE` (NIP-77) |
| `lib/evento.dart` | evento NIP-01, id, validación |
| `lib/borrado.dart` | parseo del pedido de borrado NIP-09 (kind 5) |
| `lib/expiracion.dart` | parseo/decisión de expiración NIP-40 |
| `lib/filtro.dart` | filtro `REQ` (difusión en vivo) |
| `lib/limites.dart` | topes de tamaño/suscripciones/filtros/limit/tags |
| `lib/consulta_sql.dart` | filtro `REQ` traducido a SQL indexado |
| `lib/almacen_sqlite.dart` | fachada SQLite (compone y delega, misma API) |
| `lib/sqlite_preparadas.dart` | sentencias preparadas y caches acotadas |
| `lib/esquema_sqlite.dart` | tablas y migraciones (40/tags/FTS5) |
| `lib/guardado_sqlite.dart` | guardar: duplicados y reemplazo por coordenada |
| `lib/borrados_sqlite.dart` | tumbas y borrados (09/62/40) |
| `lib/consultas_sqlite.dart` | consultas SQL con filtros e ids/textos por tandas |
| `lib/ventana_busqueda.dart` | ventana reciente acotada para `search` (NIP-50) |
| `lib/conteos_sqlite.dart` | conteos exactos con cache (45), pista auth (67), registros (77) |
| `lib/portones_sqlite.dart` | portones SQL privados y de grupos (29) |
| `lib/fila_evento.dart` | fila de `events` a `Evento` |
| `lib/claves.dart` | claves y firma BIP-340 |
| `lib/identidad.dart` | identidad del relay (archivo 600) |
| `lib/bech32.dart` | bech32 mínimo (npub) |
| `lib/verificar.dart` | verificación BIP-340 |
| `lib/pool_verificacion.dart` | pool de isolates que verifica firmas en paralelo |
| `lib/curva.dart` | secp256k1 |
| `lib/hex.dart` | hex <-> bytes |

## Referencia

`referencia/` (no versionada, en `.gitignore`) es rust-nostr
(github.com/rust-nostr/nostr), el SDK oficial de Nostr en Rust,
bajado solo como guía de protocolo/eventos. Licencia MIT. No se
copió código Rust a Dart; la firma/verificación es propia.
Dependencias del relay: `crypto` y `sqlite3`, nada más. Para llaves
ninguna librería: secp256k1/Schnorr BIP-340 propios (`curva.dart`,
`claves.dart`, `verificar.dart`), aleatoriedad `Random.secure` de Dart.
