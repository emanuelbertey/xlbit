"""Auditoría reforzada estilo nostr.watch contra el relay local.

Orden Emanuel 2026-12-21: el banco no probaba nada; faltaban
100 conexiones simultáneas y auditoría NIP por NIP con las
100 conexiones abiertas.

Por defecto levanta xlbit con el motor C (NDART_ENGINE=nostr+c)
y NOSTRC_URL apuntando a sí mismo, como en producción el relay
conoce su URL pública (sin eso no puede validar el tag relay
de NIP-42). Con NDART_ENGINE=dart audita el motor Dart; con
--url audita un relay ya corriendo (no levanta nada).

Cobertura: 100 conexiones (AUTH challenge, REQ/EOSE, publicar,
leer, difusión en vivo a las 100), NIP-42 completo (challenge
correcto/incorrecto, relay incorrecto, stale pasado/futuro,
tags faltantes, kind incorrecto, privado sin/con auth),
NIP-11 (schema completo y límites anunciados enforced:
max_message_length, max_subscriptions, max_filters,
max_subid_length, max_event_tags, created_at bounds),
NIP-13 (dificultad comprometida validada), NIP-50
(case-insensitive, ranking), NIP-70 (protegido sin auth /
auth ajena / autor autenticado / repost embebido) y lo básico
de 01/02/09/40/45/77. Todo con las 100 conexiones abiertas;
al final se verifica que las 100 siguen vivas.

Imprime resultado por chequeo y resumen por NIP con tiempos.
Exit != 0 si falla cualquier chequeo; un fallo no frena el
resto de la auditoría.

Uso:
  python3 banco/auditoria.py
  python3 banco/auditoria.py --conexiones 100
  python3 banco/auditoria.py --url ws://127.0.0.1:7777
"""
import argparse
import hashlib
import json
import os
import re
import socket
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from negentropy_proto import Negentropy  # noqa: E402
from relay_local import arrancar_relay, info11  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

HEX64 = re.compile(r"^[0-9a-f]{64}$")
RESULTADOS = []  # (nip, nombre, ok, detalle, segundos)


def chequeo(nip, nombre, fn):
    t0 = time.time()
    try:
        detalle = fn() or ""
        ok = True
    except Exception as e:  # noqa: BLE001 - auditoría: seguir
        detalle = f"{type(e).__name__}: {e}"
        ok = False
    dt = time.time() - t0
    RESULTADOS.append((nip, nombre, ok, detalle, dt))
    print(f"  [{'OK  ' if ok else 'FAIL'}] NIP-{nip} {nombre}"
          f" ({dt:.2f} s)" + (f" — {detalle}" if detalle else ""))
    return ok


def afirmar(cond, detalle):
    if not cond:
        raise AssertionError(detalle)


class Conn:
    """Conexión de auditoría: publicar/pedir/auth sin prints."""

    def __init__(self, url):
        self.url = url
        self.ws = WsCliente(url)
        self.ws.sock.settimeout(20)
        self.claves = Claves()
        self.q = 0

    @property
    def pub(self):
        return self.claves.publica

    def publicar(self, evento):
        self.ws.enviar(["EVENT", evento])
        m = self.ws.recibir()
        afirmar(m[0] == "OK" and m[1] == evento["id"],
                f"respuesta a EVENT no es OK del id: {m}")
        return m

    def publicar_ok(self, evento):
        m = self.publicar(evento)
        afirmar(m[2] is True, f"OK false inesperado: {m}")
        return m

    def pedir(self, filtro):
        """REQ -> (eventos, mensaje_final EOSE/CLOSED)."""
        self.q += 1
        qid = f"aud{self.q}"
        self.ws.enviar(["REQ", qid, filtro])
        eventos = []
        while True:
            m = self.ws.recibir()
            if m[0] in ("EOSE", "CLOSED"):
                afirmar(m[1] == qid, f"fin de otro sub: {m}")
                if m[0] == "EOSE":
                    self.ws.enviar(["CLOSE", qid])
                return eventos, m
            afirmar(m[0] == "EVENT" and m[1] == qid,
                    f"mensaje inesperado en REQ: {m}")
            eventos.append(m[2])

    def ids(self, filtro):
        eventos, fin = self.pedir(filtro)
        afirmar(fin[0] == "EOSE", f"REQ cerrado: {fin}")
        return [e["id"] for e in eventos]

    def contar(self, *filtros):
        self.q += 1
        qid = f"audc{self.q}"
        self.ws.enviar(["COUNT", qid, *filtros])
        m = self.ws.recibir()
        afirmar(m[0] == "COUNT" and m[1] == qid, f"COUNT -> {m}")
        return m[2]

    def auth(self, desafio=None, relay=None, creado=None,
             kind=22242, tags=None, claves=None):
        if tags is None:
            tags = [["relay", relay or self.url],
                    ["challenge", desafio or self.ws.desafio]]
        ev = crear_evento(claves or self.claves, "", kind=kind,
                          tags=tags, creado=creado)
        self.ws.enviar(["AUTH", ev])
        m = self.ws.recibir()
        afirmar(m[0] == "OK" and m[1] == ev["id"],
                f"respuesta a AUTH no es OK del id: {m}")
        return m

    def cerrar(self):
        self.ws.cerrar()


def dificultad(id_hex):
    bits = bin(int(id_hex, 16))[2:].zfill(256)
    return len(bits) - len(bits.lstrip("0"))


def minar(claves, real_min, compromiso, real_max=256,
          contenido="pow auditoria"):
    creado = int(time.time())
    nonce = 0
    while True:
        tags = [["nonce", str(nonce), str(compromiso)]]
        serial = json.dumps(
            [0, claves.publica, creado, 1, tags, contenido],
            separators=(",", ":"), ensure_ascii=False)
        id_bytes = hashlib.sha256(serial.encode()).digest()
        d = dificultad(id_bytes.hex())
        if real_min <= d <= real_max:
            return {"id": id_bytes.hex(), "pubkey": claves.publica,
                    "created_at": creado, "kind": 1, "tags": tags,
                    "content": contenido,
                    "sig": claves.firmar(id_bytes)}
        nonce += 1


# ----------------------------------------------------------------
# Secciones. Todas corren con las N conexiones abiertas (salvo
# la que las abre y la verificación final de que siguen vivas).
# ----------------------------------------------------------------

def sec_nip11_schema(url, ctx):
    def schema():
        http = "http://" + url.removeprefix("ws://") + "/"
        req = urllib.request.Request(
            http, headers={"Accept": "application/nostr+json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            info = json.load(r)
            ctype = r.headers.get_content_type()
        ctx["info"] = info
        for campo, tipo in [("name", str), ("description", str),
                            ("pubkey", str), ("contact", str),
                            ("supported_nips", list),
                            ("software", str), ("version", str),
                            ("limitation", dict)]:
            afirmar(isinstance(info.get(campo), tipo),
                    f"campo {campo} ausente o no {tipo.__name__}: "
                    f"{info.get(campo)!r}")
        afirmar(HEX64.match(info["pubkey"]),
                f"pubkey no hex64: {info['pubkey']}")
        if "self" in info:
            afirmar(HEX64.match(info["self"]), "self no hex64")
        nips = info["supported_nips"]
        afirmar(all(isinstance(n, int) for n in nips),
                f"supported_nips no enteros: {nips}")
        for n in (1, 2, 9, 11, 13, 40, 42, 45, 50, 70, 77):
            afirmar(n in nips, f"NIP-{n} auditado no declarado")
        lim = info["limitation"]
        for campo in ("max_message_length", "max_subscriptions",
                      "max_filters", "max_limit",
                      "max_subid_length", "max_event_tags",
                      "max_content_length", "min_pow_difficulty",
                      "created_at_lower_limit",
                      "created_at_upper_limit"):
            afirmar(isinstance(lim.get(campo), int)
                    and lim[campo] >= 0,
                    f"limitation.{campo} inválido: {lim.get(campo)!r}")
        for campo in ("auth_required", "payment_required",
                      "restricted_writes"):
            afirmar(isinstance(lim.get(campo), bool),
                    f"limitation.{campo} no bool: {lim.get(campo)!r}")
        return (f"software={info['software']} {info['version']}, "
                f"{len(nips)} NIPs, content-type={ctype}, "
                f"limitation={lim}")
    chequeo("11", "schema completo + limitation tipada", schema)


def sec_100_conexiones(url, ctx, n):
    conns = []

    def abrir():
        t0 = time.time()
        for _ in range(n):
            conns.append(Conn(url))
        ctx["conns"] = conns
        return f"{n} conexiones en {time.time() - t0:.2f} s"
    if not chequeo("01", f"abrir {n} conexiones simultáneas", abrir):
        return

    def challenges():
        # REQ en cada una: EOSE y desafío AUTH ya recibido al
        # conectar (WsCliente lo guarda al leerlo).
        for c in conns:
            eventos, fin = c.pedir(
                {"authors": [c.pub], "kinds": [1], "limit": 5})
            afirmar(fin[0] == "EOSE", f"sin EOSE: {fin}")
            afirmar(eventos == [], f"historial no vacío: {eventos}")
            afirmar(c.ws.desafio and HEX64.match(c.ws.desafio),
                    f"sin AUTH challenge hex64: {c.ws.desafio!r}")
        desafios = {c.ws.desafio for c in conns}
        pubs = {c.pub for c in conns}
        afirmar(len(desafios) == n,
                f"desafíos no únicos: {len(desafios)}/{n}")
        afirmar(len(pubs) == n, f"pubkeys no únicas: {len(pubs)}/{n}")
        return f"{n}/{n} AUTH challenge únicos + REQ/EOSE"
    chequeo("42", f"{n} conexiones: AUTH challenge + REQ/EOSE",
            challenges)

    def difusion_viva():
        # Las N suscritas al autor 0 (limit 0 = solo en vivo);
        # publica y las N reciben el EVENT en vivo.
        for c in conns:
            c.ws.enviar(["REQ", "vivo", {
                "authors": [conns[0].pub], "kinds": [1],
                "limit": 0}])
            m = c.ws.recibir()
            afirmar(m == ["EOSE", "vivo"] or
                    (m[0] == "EOSE" and m[1] == "vivo"),
                    f"EOSE vivo: {m}")
        nota = crear_evento(conns[0].claves, "difusion auditoria")
        conns[0].publicar_ok(nota)
        for i, c in enumerate(conns):
            m = c.ws.recibir()
            afirmar(m[0] == "EVENT" and m[1] == "vivo"
                    and m[2]["id"] == nota["id"],
                    f"conexión {i} no recibió en vivo: {m}")
            c.ws.enviar(["CLOSE", "vivo"])
        ctx["nota_vivo"] = nota
        return f"EVENT en vivo recibido por {n}/{n}"
    chequeo("01", f"difusión en vivo a las {n} conexiones",
            difusion_viva)

    def publicar_y_leer():
        propias = []
        for i, c in enumerate(conns):
            nota = crear_evento(c.claves, f"nota auditoria {i}")
            c.publicar_ok(nota)
            propias.append(nota)
        for i, c in enumerate(conns):
            ids = c.ids({"ids": [propias[i]["id"]]})
            afirmar(ids == [propias[i]["id"]],
                    f"conexión {i} no lee su nota: {ids}")
        ctx["propias"] = propias
        return f"{n}/{n} publican OK y leen su evento por id"
    chequeo("01", f"{n} conexiones publican y leen",
            publicar_y_leer)


def sec_nip42(url, ctx):
    a, b = Conn(url), Conn(url)
    ctx.setdefault("extra", []).extend([a, b])

    def challenge_al_conectar():
        # Sin mandar nada: el AUTH llega solo al conectar.
        c = Conn(url)
        ctx["extra"].append(c)
        c.ws.sock.settimeout(3)
        try:
            m = c.ws.recibir()  # traga AUTH y sigue esperando
            raise AssertionError(f"mensaje no pedido: {m}")
        except (socket.timeout, TimeoutError):
            pass
        finally:
            c.ws.sock.settimeout(20)
        afirmar(c.ws.desafio and HEX64.match(c.ws.desafio),
                f"sin challenge al conectar: {c.ws.desafio!r}")
        return f"challenge no solicitado: {c.ws.desafio[:16]}…"
    chequeo("42", "AUTH challenge al conectar, sin pedirlo",
            challenge_al_conectar)

    # Asegurar desafíos leídos en a y b.
    a.pedir({"kinds": [9999]})
    b.pedir({"kinds": [9999]})

    def wrong_challenge():
        m = a.auth(desafio="00" * 32)
        afirmar(m[2] is False, f"challenge falso aceptado: {m}")
        return m[3]
    chequeo("42", "wrong challenge -> OK false", wrong_challenge)

    def wrong_relay():
        m = a.auth(relay="ws://otro-relay.example.com:9999")
        afirmar(m[2] is False, f"relay ajeno aceptado: {m}")
        return m[3]
    chequeo("42", "wrong relay -> OK false", wrong_relay)

    def stale():
        ahora = int(time.time())
        m1 = a.auth(creado=ahora - 3600)
        afirmar(m1[2] is False, f"AUTH viejo aceptado: {m1}")
        m2 = a.auth(creado=ahora + 3600)
        afirmar(m2[2] is False, f"AUTH futuro aceptado: {m2}")
        return f"pasado: {m1[3]} | futuro: {m2[3]}"
    chequeo("42", "stale (pasado y futuro) -> OK false", stale)

    def forma_invalida():
        casos = [
            ("sin tag challenge",
             a.auth(tags=[["relay", url]])),
            ("sin tag relay",
             a.auth(tags=[["challenge", a.ws.desafio]])),
            ("kind 1 en AUTH", a.auth(kind=1)),
            ("relay no ws", a.auth(relay="https://example.com")),
        ]
        for nombre, m in casos:
            afirmar(m[2] is False, f"{nombre} aceptado: {m}")
        return "; ".join(f"{n}: {m[3]}" for n, m in casos)
    chequeo("42", "tags faltantes / kind / relay no-ws -> false",
            forma_invalida)

    def auth_por_event():
        ev = crear_evento(a.claves, "", kind=22242,
                          tags=[["relay", url],
                                ["challenge", a.ws.desafio]])
        m = a.publicar(ev)
        afirmar(m[2] is False,
                f"kind 22242 por EVENT aceptado: {m}")
        return m[3]
    chequeo("42", "kind 22242 por EVENT -> OK false",
            auth_por_event)

    def privado_sin_auth():
        eventos, fin = b.pedir({"kinds": [1059]})
        afirmar(fin[0] == "CLOSED"
                and fin[2].startswith("auth-required:"),
                f"REQ 1059 sin auth no cerró auth-required: {fin}")
        afirmar(eventos == [], f"filtró eventos privados: {eventos}")
        return fin[2]
    chequeo("42", "REQ privado (1059) sin auth -> CLOSED",
            privado_sin_auth)

    def handshake_ok():
        m = a.auth()
        afirmar(m[2] is True, f"AUTH correcto rechazado: {m}")
        m = b.auth()
        afirmar(m[2] is True, f"AUTH correcto rechazado: {m}")
        eventos, fin = b.pedir({"kinds": [1059]})
        afirmar(fin[0] == "EOSE",
                f"REQ 1059 autenticado no dio EOSE: {fin}")
        ctx["auth_a"], ctx["auth_b"] = a, b
        return "relay+challenge correctos -> OK true; 1059 EOSE"
    chequeo("42", "handshake completo correcto -> OK true",
            handshake_ok)


def sec_nip01(url, ctx):
    c = ctx["conns"][1]
    ahora = int(time.time())

    def duplicado_y_firma():
        nota = crear_evento(c.claves, "duplicado auditoria",
                            creado=ahora)
        c.publicar_ok(nota)
        m = c.publicar(nota)
        afirmar(m[2] is True and m[3].startswith("duplicate:"),
                f"duplicado no marcado: {m}")
        mala = crear_evento(c.claves, "firma mala", creado=ahora)
        mala["sig"] = "00" * 64
        m = c.publicar(mala)
        afirmar(m[2] is False, f"firma mala aceptada: {m}")
        mal_id = crear_evento(c.claves, "id malo", creado=ahora)
        mal_id["id"] = "11" * 32
        m = c.publicar(mal_id)
        afirmar(m[2] is False, f"id malo aceptado: {m}")
        return "duplicate OK, firma/id malos rechazados"
    chequeo("01", "duplicado, firma mala, id malo",
            duplicado_y_firma)

    def filtros():
        n1 = crear_evento(c.claves, "filtro uno", creado=ahora + 1,
                          tags=[["t", "auditoria"]])
        n2 = crear_evento(c.claves, "filtro dos", creado=ahora + 2)
        c.publicar_ok(n1)
        c.publicar_ok(n2)
        ids = c.ids({"authors": [c.pub], "kinds": [1],
                     "since": ahora + 1, "until": ahora + 2})
        afirmar(ids == [n2["id"], n1["id"]],
                f"since/until u orden desc mal: {ids}")
        afirmar(c.ids({"authors": [c.pub], "#t": ["auditoria"]})
                == [n1["id"]], "#t no filtra")
        afirmar(c.ids({"kinds": [1], "limit": 0}) == [],
                "limit 0 trajo historial")
        for filtro in ({"authors": [c.pub[:8]]},
                       {"#ee": [n1["id"]]},
                       {"kinds": ["uno"]},
                       {"search": 42}):
            eventos, fin = c.pedir(filtro)
            afirmar(fin[0] == "CLOSED",
                    f"filtro inválido no cerró: {filtro} -> {fin}")
        return "since/until, #t, limit 0, filtros inválidos CLOSED"
    chequeo("01", "filtros, orden, limit 0, inválidos", filtros)

    def close_detiene():
        c.ws.enviar(["REQ", "cierre", {"authors": [c.pub],
                                       "kinds": [1], "limit": 0}])
        afirmar(c.ws.recibir()[0] == "EOSE", "sin EOSE cierre")
        c.ws.enviar(["CLOSE", "cierre"])
        otra = ctx["conns"][2]
        nota = crear_evento(c.claves, "tras close")
        otra.publicar_ok(nota)  # publicado por otro, firmado por c
        c.ws.sock.settimeout(1.0)
        try:
            m = c.ws.recibir()
            raise AssertionError(f"llegó tras CLOSE: {m}")
        except (socket.timeout, TimeoutError):
            pass
        finally:
            c.ws.sock.settimeout(20)
        return "nada en vivo tras CLOSE (1 s)"
    chequeo("01", "CLOSE detiene la difusión", close_detiene)


def sec_nip02(url, ctx):
    ana, beto = ctx["conns"][3], ctx["conns"][4]
    ahora = int(time.time())

    def perfil_y_seguir():
        perfil = crear_evento(ana.claves,
                              json.dumps({"name": "ana-aud"}),
                              kind=0, creado=ahora)
        ana.publicar_ok(perfil)
        sigue = crear_evento(beto.claves, "", kind=3,
                             creado=ahora + 1,
                             tags=[["p", ana.pub]])
        beto.publicar_ok(sigue)
        evs, fin = beto.pedir({"authors": [beto.pub], "kinds": [3]})
        afirmar([e["id"] for e in evs] == [sigue["id"]], evs)
        deja = crear_evento(beto.claves, "", kind=3,
                            creado=ahora + 2, tags=[])
        beto.publicar_ok(deja)
        evs, _ = beto.pedir({"authors": [beto.pub], "kinds": [3]})
        afirmar([e["id"] for e in evs] == [deja["id"]],
                f"kind 3 no reemplazó: {evs}")
        evs, _ = beto.pedir({"authors": [ana.pub], "kinds": [0]})
        afirmar([e["id"] for e in evs] == [perfil["id"]], evs)
        return "kind 0 servido, kind 3 reemplazable (queda el último)"
    chequeo("02", "perfil kind 0 + follow kind 3 reemplazable",
            perfil_y_seguir)


def sec_nip09(url, ctx):
    autor, otro = ctx["conns"][5], ctx["conns"][6]

    def borrado():
        nota = crear_evento(autor.claves, "borrame auditoria")
        autor.publicar_ok(nota)
        ajeno = crear_evento(otro.claves, "", kind=5,
                             tags=[["e", nota["id"]], ["k", "1"]])
        m = otro.publicar(ajeno)
        afirmar(m[2] is False, f"borrado ajeno aceptado: {m}")
        afirmar(autor.ids({"ids": [nota["id"]]}) == [nota["id"]],
                "la nota desapareció con borrado ajeno")
        propio = crear_evento(autor.claves, "", kind=5,
                              tags=[["e", nota["id"]], ["k", "1"]])
        autor.publicar_ok(propio)
        afirmar(autor.ids({"ids": [nota["id"]]}) == [],
                "la nota borrada sigue servida")
        m = autor.publicar(nota)
        afirmar(m[2] is False, f"la borrada resucitó: {m}")
        return f"ajeno rechazado, propio borra, no resucita ({m[3]})"
    chequeo("09", "kind 5: solo el autor, sin resurrección",
            borrado)


def sec_nip13(url, ctx):
    c = ctx["conns"][7]

    def compromiso():
        # Compromiso 20 con dificultad real 12..19: la suerte
        # no alcanza, el compromiso manda -> rechazo pow:.
        suerte = minar(c.claves, 12, 20, real_max=19,
                       contenido="pow suerte auditoria")
        m = c.publicar(suerte)
        afirmar(m[2] is False and m[3].startswith("pow:"),
                f"compromiso 20 con real "
                f"{dificultad(suerte['id'])} aceptado: {m}")
        # Compromiso inválido (no numérico).
        roto = crear_evento(c.claves, "pow roto",
                            tags=[["nonce", "1", "x"]])
        m2 = c.publicar(roto)
        afirmar(m2[2] is False and m2[3].startswith("pow:"),
                f"compromiso inválido aceptado: {m2}")
        # Minado honesto compromiso 12, real >= 12: entra.
        honesto = minar(c.claves, 12, 12,
                        contenido="pow honesto auditoria")
        m3 = c.publicar(honesto)
        afirmar(m3[2] is True, f"minado honesto rechazado: {m3}")
        afirmar(c.ids({"ids": [honesto["id"]]}) == [honesto["id"]],
                "minado honesto no se lee")
        return (f"suerte real={dificultad(suerte['id'])}<20 "
                f"rechazado; honesto real="
                f"{dificultad(honesto['id'])}>=12 aceptado; "
                f"min_pow_difficulty="
                f"{ctx['info']['limitation']['min_pow_difficulty']}")
    chequeo("13", "dificultad comprometida validada", compromiso)


def sec_nip40(url, ctx):
    c, lector = ctx["conns"][8], ctx["conns"][9]

    def expiracion():
        ahora = int(time.time())
        muerta = crear_evento(c.claves, "ya vencio auditoria",
                              tags=[["expiration", str(ahora - 10)]])
        m = c.publicar(muerta)
        afirmar(m[2] is False and "expir" in m[3],
                f"expirado aceptado: {m}")
        rota = crear_evento(c.claves, "tag roto auditoria",
                            tags=[["expiration", "manana"]])
        m = c.publicar(rota)
        afirmar(m[2] is False, f"expiration roto aceptado: {m}")
        vence = int(time.time()) + 2
        efimera = crear_evento(c.claves, "vence pronto auditoria",
                               tags=[["expiration", str(vence)]])
        c.publicar_ok(efimera)
        afirmar(lector.ids({"ids": [efimera["id"]]})
                == [efimera["id"]], "efímera no servida antes")
        espera = vence + 1.3 - time.time()
        if espera > 0:
            time.sleep(espera)
        afirmar(lector.ids({"ids": [efimera["id"]]}) == [],
                "vencida sigue servida")
        m = c.publicar(efimera)
        afirmar(m[2] is False, f"vencida resucitó: {m}")
        return "expirado/roto rechazados, vence y deja de servirse"
    chequeo("40", "expiration: rechazo, vencimiento, no resucita",
            expiracion)


def sec_nip45(url, ctx):
    c, lector = ctx["conns"][10], ctx["conns"][11]

    def conteo():
        base = lector.contar({"authors": [c.pub], "kinds": [1]})
        afirmar(base["approximate"] is False, base)
        n1 = crear_evento(c.claves, "cuenta uno",
                          tags=[["t", "conteo-aud"]])
        n2 = crear_evento(c.claves, "cuenta dos")
        c.publicar_ok(n1)
        c.publicar_ok(n2)
        total = lector.contar({"authors": [c.pub], "kinds": [1]})
        afirmar(total["count"] == base["count"] + 2,
                f"COUNT autor {base} -> {total}")
        por_tag = lector.contar({"authors": [c.pub],
                                 "#t": ["conteo-aud"]})
        afirmar(por_tag["count"] == 1, por_tag)
        or_sin_dup = lector.contar(
            {"authors": [c.pub], "kinds": [1]},
            {"authors": [c.pub]})
        afirmar(or_sin_dup["count"] == total["count"],
                f"OR duplicó: {or_sin_dup} vs {total}")
        lector.q += 1
        qid = f"audc{lector.q}"
        lector.ws.enviar(["COUNT", qid, {"kinds": ["uno"]}])
        m = lector.ws.recibir()
        afirmar(m[0] == "CLOSED" and m[1] == qid,
                f"COUNT inválido no cerró: {m}")
        return (f"autor {base['count']}->{total['count']}, "
                f"#t=1, OR sin duplicar, inválido CLOSED")
    chequeo("45", "COUNT exacto, OR, inválido CLOSED", conteo)


def sec_nip50(url, ctx):
    c, lector = ctx["conns"][12], ctx["conns"][13]
    token = "AuditoriaMateXyz"

    def busqueda():
        c.publicar_ok(crear_evento(c.claves, f"el {token} amargo"))
        c.publicar_ok(crear_evento(
            c.claves, f"{token} {token} {token}"))
        c.publicar_ok(crear_evento(c.claves, "cafe con leche aud"))
        evs, fin = lector.pedir(
            {"authors": [c.pub], "search": token.upper()})
        afirmar(fin[0] == "EOSE", fin)
        contenidos = [e["content"] for e in evs]
        afirmar(contenidos == [f"{token} {token} {token}",
                               f"el {token} amargo"],
                f"search case-insensitive/ranking mal: {contenidos}")
        evs, _ = lector.pedir(
            {"authors": [c.pub],
             "search": f"{token.lower()} amargo"})
        afirmar([e["content"] for e in evs]
                == [f"el {token} amargo"], evs)
        evs, _ = lector.pedir({"search": "inexistenteauditoriaxyz"})
        afirmar(evs == [], evs)
        return "MAYÚSCULAS encuentra, ranking por relevancia, AND"
    chequeo("50", "search case-insensitive + ranking", busqueda)


def sec_nip70(url, ctx):
    ana, beto = Conn(url), Conn(url)
    ctx["extra"].extend([ana, beto])
    ana.pedir({"kinds": [9999]})
    beto.pedir({"kinds": [9999]})
    protegido = crear_evento(ana.claves, "protegido auditoria",
                             tags=[["-"]])

    def sin_auth():
        m = ana.publicar(protegido)
        afirmar(m[2] is False
                and m[3].startswith("auth-required:"),
                f"protegido sin auth aceptado: {m}")
        afirmar(ana.ids({"ids": [protegido["id"]]}) == [],
                "protegido guardado sin auth")
        return m[3]
    chequeo("70", "protegido sin auth -> auth-required", sin_auth)

    def auth_ajena():
        afirmar(beto.auth()[2] is True, "auth beto falló")
        m = beto.publicar(protegido)
        afirmar(m[2] is False
                and m[3].startswith("auth-required:"),
                f"protegido con auth ajena aceptado: {m}")
        return m[3]
    chequeo("70", "protegido con auth de otro -> rechazado",
            auth_ajena)

    def autor_autenticado():
        afirmar(ana.auth()[2] is True, "auth ana falló")
        m = ana.publicar(protegido)
        afirmar(m[2] is True, f"autor autenticado rechazado: {m}")
        afirmar(beto.ids({"ids": [protegido["id"]]})
                == [protegido["id"]], "protegido no se lee")
        repost = crear_evento(beto.claves, json.dumps(protegido),
                              kind=6, tags=[["e", protegido["id"]]])
        m = beto.publicar(repost)
        afirmar(m[2] is False and "70" in m[3],
                f"repost embebiendo protegido aceptado: {m}")
        return f"autor entra; repost embebido rechazado: {m[3]}"
    chequeo("70", "autor autenticado entra, repost no",
            autor_autenticado)


def sec_nip77(url, ctx):
    yo = ctx["conns"][14]

    def negentropy():
        ahora = int(time.time())
        en_relay = []
        for i in range(30):
            e = crear_evento(yo.claves, f"neg auditoria {i}",
                             creado=ahora - 1000 + i * 10)
            yo.publicar_ok(e)
            en_relay.append(e)
        solo_cliente = [crear_evento(yo.claves, f"neg cliente {i}",
                                     creado=ahora - 500 + i * 10)
                        for i in range(5)]
        mios = en_relay[:20] + solo_cliente
        neg = Negentropy([(e["created_at"], bytes.fromhex(e["id"]))
                          for e in mios])
        filtro = {"authors": [yo.pub], "kinds": [1],
                  "since": ahora - 1000, "until": ahora - 1000 + 290}
        yo.ws.enviar(["NEG-OPEN", "audneg", filtro,
                      neg.initiate().hex()])
        have, need = set(), set()
        for _ in range(20):
            m = yo.ws.recibir()
            afirmar(m[0] == "NEG-MSG", f"respuesta NEG: {m}")
            respuesta, h, n = neg.reconcile(bytes.fromhex(m[2]))
            have.update(x.hex() for x in h)
            need.update(x.hex() for x in n)
            if respuesta is None:
                break
            yo.ws.enviar(["NEG-MSG", "audneg", respuesta.hex()])
            if Negentropy([]).reconcile(respuesta)[0] is None:
                break
        afirmar(have == {e["id"] for e in solo_cliente},
                f"have mal: {len(have)}")
        afirmar(need == {e["id"] for e in en_relay[20:]},
                f"need mal: {len(need)}")
        yo.ws.enviar(["NEG-CLOSE", "audneg"])
        yo.ws.enviar(["NEG-MSG", "audneg", "61"])
        m = yo.ws.recibir()
        afirmar(m[0] == "NEG-ERR", f"tras NEG-CLOSE: {m}")
        return f"have={len(have)} need={len(need)} exactos, NEG-ERR"
    chequeo("77", "NEG-OPEN/MSG have/need exactos", negentropy)


def sec_nip11_limites(url, ctx):
    lim = ctx["info"]["limitation"]
    c = Conn(url)
    ctx["extra"].append(c)
    c.pedir({"kinds": [9999]})

    def max_message():
        grande = crear_evento(
            c.claves, "a" * (lim["max_message_length"] + 1000))
        c.ws.enviar(["EVENT", grande])
        m = c.ws.recibir()
        # NIP-20: rechazo de EVENT es OK false con el id, no
        # un NOTICE suelto (el cliente no sabe qué se rechazó).
        afirmar(m[0] == "OK" and m[1] == grande["id"]
                and m[2] is False
                and "max_message_length" in m[3],
                f"mensaje > max_message_length: respuesta {m}")
        # La conexión sobrevive y un mensaje bajo el límite
        # (efímero, no se guarda) entra.
        bajo = crear_evento(
            c.claves, "b" * (lim["max_message_length"] - 2000),
            kind=20001)
        m = c.publicar(bajo)
        afirmar(m[2] is True,
                f"mensaje bajo el límite rechazado: {m}")
        chica = crear_evento(c.claves, "sigo vivo auditoria")
        afirmar(c.publicar(chica)[2] is True,
                "conexión muerta tras mensaje grande")
        return (f">{lim['max_message_length']} rechazado con OK "
                f"false, conexión viva, bajo el límite entra")
    chequeo("11", "max_message_length enforced", max_message)

    def max_subscriptions():
        tope = lim["max_subscriptions"]
        for i in range(tope):
            c.ws.enviar(["REQ", f"s{i}", {"kinds": [9999]}])
            m = c.ws.recibir()
            afirmar(m[0] == "EOSE" and m[1] == f"s{i}",
                    f"sub {i} no dio EOSE: {m}")
        c.ws.enviar(["REQ", "de-mas", {"kinds": [9999]}])
        m = c.ws.recibir()
        afirmar(m[0] == "CLOSED" and m[1] == "de-mas",
                f"sub {tope + 1} no cerró: {m}")
        # Reemplazar un id existente sigue andando.
        c.ws.enviar(["REQ", "s0", {"kinds": [9999]}])
        m2 = c.ws.recibir()
        afirmar(m2[0] == "EOSE" and m2[1] == "s0",
                f"reemplazo de sub existente falló: {m2}")
        for i in range(tope):
            c.ws.enviar(["CLOSE", f"s{i}"])
        return f"{tope} subs OK, la {tope + 1} CLOSED: {m[2]}"
    chequeo("11", "max_subscriptions enforced", max_subscriptions)

    def max_filters():
        filtros = [{"kinds": [9999]}] * (lim["max_filters"] + 1)
        c.ws.enviar(["REQ", "muchos-filtros", *filtros])
        m = c.ws.recibir()
        afirmar(m[0] == "CLOSED",
                f"{len(filtros)} filtros no cerraron: {m}")
        return f"{len(filtros)} filtros -> CLOSED: {m[2]}"
    chequeo("11", "max_filters enforced", max_filters)

    def max_subid():
        largo = "x" * (lim["max_subid_length"] + 1)
        c.ws.enviar(["REQ", largo, {"kinds": [9999]}])
        m = c.ws.recibir()
        if m[0] == "EOSE":
            c.ws.enviar(["CLOSE", largo])
        afirmar(m[0] == "CLOSED",
                f"subid de {len(largo)} > max_subid_length "
                f"{lim['max_subid_length']} aceptado: {m}")
        return f"subid largo -> CLOSED: {m[2]}"
    chequeo("11", "max_subid_length enforced", max_subid)

    def max_event_tags():
        tags = [["x", str(i)]
                for i in range(lim["max_event_tags"] + 1)]
        ev = crear_evento(c.claves, "muchos tags auditoria",
                          tags=tags)
        m = c.publicar(ev)
        afirmar(m[2] is False,
                f"{len(tags)} tags > max_event_tags "
                f"{lim['max_event_tags']} aceptado: {m}")
        return m[3]
    chequeo("11", "max_event_tags enforced", max_event_tags)

    def created_bounds():
        ahora = int(time.time())
        viejo = crear_evento(
            c.claves, "demasiado viejo auditoria",
            creado=ahora - lim["created_at_lower_limit"] - 3600)
        m = c.publicar(viejo)
        afirmar(m[2] is False, f"created_at viejo aceptado: {m}")
        futuro = crear_evento(
            c.claves, "demasiado futuro auditoria",
            creado=ahora + lim["created_at_upper_limit"] + 3600)
        m2 = c.publicar(futuro)
        afirmar(m2[2] is False,
                f"created_at futuro aceptado: {m2}")
        dentro_viejo = crear_evento(
            c.claves, "viejo dentro auditoria",
            creado=ahora - lim["created_at_lower_limit"] + 3600)
        afirmar(c.publicar(dentro_viejo)[2] is True,
                "created_at viejo dentro del límite rechazado")
        dentro_futuro = crear_evento(
            c.claves, "futuro dentro auditoria",
            creado=ahora + max(0, lim["created_at_upper_limit"]
                               - 60))
        afirmar(c.publicar(dentro_futuro)[2] is True,
                "created_at futuro dentro del límite rechazado")
        return (f"fuera de [-{lim['created_at_lower_limit']},"
                f"+{lim['created_at_upper_limit']}] rechazado, "
                f"dentro aceptado")
    chequeo("11", "created_at bounds enforced", created_bounds)


def sec_final_100(ctx, n):
    def vivas():
        conns, propias = ctx["conns"], ctx["propias"]
        afirmar(len(conns) == n, f"quedan {len(conns)}")
        for i, c in enumerate(conns):
            ids = c.ids({"ids": [propias[i]["id"]]})
            afirmar(ids == [propias[i]["id"]],
                    f"conexión {i} muerta o sin su nota: {ids}")
        return f"{n}/{n} siguen vivas tras toda la auditoría"
    chequeo("01", f"las {n} conexiones siguen vivas", vivas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="relay ya corriendo; si no, "
                    "se levanta uno local")
    ap.add_argument("--conexiones", type=int, default=100)
    args = ap.parse_args()
    n = args.conexiones
    afirmar(n >= 20, "se necesitan >= 20 conexiones")
    proc, url = None, args.url
    if not url:
        motor = os.environ.get("NDART_ENGINE") or "nostr+c"
        proc, url = arrancar_relay({
            "NDART_ENGINE": motor,
            # Como en producción: el relay conoce su URL
            # pública y puede validar el tag relay (NIP-42).
            "NOSTRC_URL": "ws://127.0.0.1:{puerto}",
        })
        print(f"relay local {url} motor={motor}")
    else:
        print(f"relay externo {url}")
    ctx = {"extra": []}
    t0 = time.time()
    try:
        print("== NIP-11 schema ==")
        sec_nip11_schema(url, ctx)
        print(f"== {n} conexiones simultáneas ==")
        sec_100_conexiones(url, ctx, n)
        if "conns" not in ctx:
            raise SystemExit("no se pudieron abrir las conexiones")
        for titulo, sec in [
                ("NIP-42 AUTH", sec_nip42),
                ("NIP-01 básico", sec_nip01),
                ("NIP-02 seguir", sec_nip02),
                ("NIP-09 borrado", sec_nip09),
                ("NIP-13 PoW", sec_nip13),
                ("NIP-40 expiración", sec_nip40),
                ("NIP-45 COUNT", sec_nip45),
                ("NIP-50 search", sec_nip50),
                ("NIP-70 protegido", sec_nip70),
                ("NIP-77 negentropy", sec_nip77),
                ("NIP-11 límites enforced", sec_nip11_limites)]:
            print(f"== {titulo} (con las {n} abiertas) ==")
            sec(url, ctx)
        print(f"== cierre: {n} vivas ==")
        sec_final_100(ctx, n)
    finally:
        for c in ctx.get("conns", []) + ctx["extra"]:
            c.cerrar()
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()
    total = time.time() - t0
    print("\n== Resumen por NIP ==")
    nips = []
    for nip, *_ in RESULTADOS:
        if nip not in nips:
            nips.append(nip)
    fallos = 0
    for nip in nips:
        rs = [r for r in RESULTADOS if r[0] == nip]
        ok = sum(1 for r in rs if r[2])
        fallos += len(rs) - ok
        print(f"  NIP-{nip}: {ok}/{len(rs)} OK "
              f"({sum(r[4] for r in rs):.2f} s)")
        for _, nombre, bien, detalle, _ in rs:
            if not bien:
                print(f"    FAIL {nombre} — {detalle}")
    print(f"TOTAL: {len(RESULTADOS) - fallos}/{len(RESULTADOS)} "
          f"chequeos OK en {total:.2f} s"
          + (f", {fallos} FALLOS" if fallos else ""))
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
