"""Banco: difusión en vivo indexada también por tag.

La difusión indexaba las suscripciones por kind y por autor
(sesion.dart): 90 conexiones x 20 subs kinds[1] #t[ajeno]
(feed de hashtag, grupo #h, menciones #p) eran 1.800
candidatas probadas con Filtro.coincide en cada kind 1
honesto, aunque ninguna pudiera coincidir por tag (al tope
de 1.000 conexiones serían 20.000). Una suscripción donde
TODOS los filtros comparten una letra de tag solo puede
coincidir si el evento trae esa letra con un valor de la
unión, así que se indexa por (letra, valor) con tope de
valores por suscripción (una lista grande sigue por kind).

Mide una ráfaga de 5 publicadores Python x 20 kind 1 con
#t[nostr] pre-firmados (pipelined, tiempo hasta el último
OK) sin suscriptores y con esas 1.800 subs vivas, 5 rondas
cada una, y controla que tag exacto / sin kinds con tag /
mixta tag+amplio / muchos valores / evento con dos valores
que matchean la misma sub / reemplazo / CLOSE entreguen
exactamente lo mismo que antes.
Uso: python3 banco/bench_difusion_tag.py
"""
import os
import socket
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay  # noqa: E402

CONEXIONES = 90
SUBS = 20
PUBLICADORES = 5
EVENTOS = 20


def rafaga(url, etiqueta):
    claves = Claves()
    tandas = [[crear_evento(claves, f"{etiqueta} {p} {i} {time.time_ns()}",
                            tags=[["t", "nostr"]])
               for i in range(EVENTOS)] for p in range(PUBLICADORES)]
    clientes = [Cliente(url) for _ in range(PUBLICADORES)]
    t0 = time.perf_counter()
    for c, tanda in zip(clientes, tandas):
        for ev in tanda:
            c.ws.enviar(["EVENT", ev])
    for c in clientes:
        for _ in range(EVENTOS):
            m = c.ws.recibir()
            assert m[0] == "OK" and m[2] is True, m
    ms = (time.perf_counter() - t0) * 1000
    for c in clientes:
        c.cerrar()
    print(f"{etiqueta}: {PUBLICADORES * EVENTOS} kind 1 en {ms:.0f} ms")
    return ms


def suscribir(cliente, sub_id, filtros):
    cliente.ws.enviar(["REQ", sub_id, *filtros])
    m = cliente.ws.recibir()
    assert m[0] == "EOSE" and m[1] == sub_id, m


def publicar_y_juntar(pub, oyente, kind=1, tags=None):
    ev = crear_evento(pub.claves, f"control {time.time_ns()}",
                      kind=kind, tags=tags or [["e", "a" * 64]])
    pub.ws.enviar(["EVENT", ev])
    m = pub.ws.recibir()
    assert m[0] == "OK" and m[2] is True, m
    subs = []
    oyente.ws.sock.settimeout(0.7)
    try:
        while True:
            m = oyente.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            subs.append(m[1])
    except (socket.timeout, TimeoutError):
        pass
    finally:
        oyente.ws.sock.settimeout(None)
    return sorted(subs)


def controles(url):
    oyente = Cliente(url)
    pub = Cliente(url)
    suscribir(oyente, "tag", [{"kinds": [1], "#t": ["nostr"], "limit": 0}])
    suscribir(oyente, "ajeno", [{"kinds": [1], "#t": ["ajeno"], "limit": 0}])
    suscribir(oyente, "sin-kinds-tag", [{"#t": ["nostr"], "limit": 0}])
    # Mixta: un filtro por tag ajeno y otro amplio kinds[7]:
    # no comparten letra, no es indexable por tag; el kind 7
    # igual le llega.
    suscribir(oyente, "mixta", [{"#t": ["ajeno"], "limit": 0},
                                {"kinds": [7], "limit": 0}])
    # Muchos valores (sobre el tope del índice): sigue por kind.
    muchos = ["nostr"] + [f"tema{i}" for i in range(40)]
    suscribir(oyente, "muchos", [{"kinds": [1], "#t": muchos, "limit": 0}])
    # Dos filtros con la misma letra: indexable por la unión.
    suscribir(oyente, "union", [{"kinds": [1], "#t": ["nostr"], "limit": 0},
                                {"kinds": [1], "#t": ["bitcoin"],
                                 "limit": 0}])
    # #t vacío nunca coincide.
    suscribir(oyente, "vacia", [{"kinds": [1], "#t": [], "limit": 0}])

    got = publicar_y_juntar(pub, oyente, tags=[["t", "nostr"]])
    assert got == ["muchos", "sin-kinds-tag", "tag", "union"], got
    # Evento con los dos valores de la unión: union una sola vez.
    got = publicar_y_juntar(pub, oyente,
                            tags=[["t", "nostr"], ["t", "bitcoin"]])
    assert got == ["muchos", "sin-kinds-tag", "tag", "union"], got
    # Sin el tag, ninguna de tag; el kind 7 le llega a mixta y
    # a sin-kinds-tag solo si trae el tag.
    got = publicar_y_juntar(pub, oyente, tags=[["t", "otro"]])
    assert got == [], got
    got = publicar_y_juntar(pub, oyente, kind=7,
                            tags=[["e", "a" * 64], ["t", "nostr"]])
    assert got == ["mixta", "sin-kinds-tag"], got

    # Reemplazar tag por ajeno y cerrar sin-kinds-tag.
    suscribir(oyente, "tag", [{"kinds": [1], "#t": ["ajeno"], "limit": 0}])
    oyente.ws.enviar(["CLOSE", "sin-kinds-tag"])
    got = publicar_y_juntar(pub, oyente, tags=[["t", "nostr"]])
    assert got == ["muchos", "union"], got
    print("control: tag/sin-kinds/mixta/muchos/union/vacia/"
          "reemplazo/CLOSE ok")


def main():
    proc, url = arrancar_relay()
    try:
        rafaga(url, "calentamiento")
        sin = [rafaga(url, f"sin suscriptores {i}") for i in range(5)]

        suscriptores = []
        for _ in range(CONEXIONES):
            cliente = Cliente(url)
            for s in range(SUBS):
                suscribir(cliente, f"s{s}",
                          [{"kinds": [1], "#t": ["ajeno"], "limit": 0}])
            suscriptores.append(cliente)
        print(f"{CONEXIONES} conexiones x {SUBS} subs kinds[1] "
              f"#t[ajeno] = {CONEXIONES * SUBS} subs vivas")

        con = [rafaga(url, f"con subs tag ajeno {i}") for i in range(5)]
        print(f"mediana sin {statistics.median(sin):.0f} ms, "
              f"con {statistics.median(con):.0f} ms")
        controles(url)
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
