"""Banco: difusión en vivo indexada también por id.

La difusión indexaba las suscripciones por kind, autor y
tag (sesion.dart): 90 conexiones x 20 subs solo-`ids`[ajeno]
(el cliente que espera un evento puntual) caían en «sin
kinds» y eran 1.800 candidatas probadas con Filtro.coincide
en cada evento honesto, aunque ninguna pudiera coincidir
por id (al tope de 1.000 conexiones serían 20.000). Una
suscripción donde TODOS los filtros piden `ids` exactos
solo puede coincidir si el id del evento está en la unión,
así que se indexa por id con tope de ids por suscripción
(una lista grande sigue por kind/sin kinds).

Mide una ráfaga de 5 publicadores Python x 20 kind 1
pre-firmados (pipelined, tiempo hasta el último OK) sin
suscriptores y con esas 1.800 subs vivas, 5 rondas cada
una, y controla que id exacto / sin kinds con id / mixta
id+amplio / muchos ids / unión de filtros / ids vacío /
reemplazo / CLOSE entreguen exactamente lo mismo que
antes.
Uso: python3 banco/bench_difusion_id.py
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
AJENO = "b" * 64


def rafaga(url, etiqueta):
    claves = Claves()
    tandas = [[crear_evento(claves, f"{etiqueta} {p} {i} {time.time_ns()}")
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


def publicar_y_juntar(pub, oyente, ev=None, kind=1):
    if ev is None:
        ev = crear_evento(pub.claves, f"control {time.time_ns()}",
                          kind=kind, tags=[["e", "a" * 64]])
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
    # Eventos pre-creados: la sub por id necesita el id
    # antes de que el evento se publique.
    ev1 = crear_evento(pub.claves, f"uno {time.time_ns()}")
    ev2 = crear_evento(pub.claves, f"dos {time.time_ns()}")
    ev3 = crear_evento(pub.claves, f"tres {time.time_ns()}")
    ev4 = crear_evento(pub.claves, f"cuatro {time.time_ns()}")
    suscribir(oyente, "id", [{"kinds": [1], "ids": [ev1["id"]],
                              "limit": 0}])
    suscribir(oyente, "ajeno", [{"ids": [AJENO], "limit": 0}])
    suscribir(oyente, "sin-kinds-id", [{"ids": [ev1["id"]], "limit": 0}])
    # Mixta: un filtro por id ajeno y otro amplio kinds[7]:
    # no todos piden ids, no es indexable por id; el kind 7
    # igual le llega.
    suscribir(oyente, "mixta", [{"ids": [AJENO], "limit": 0},
                                {"kinds": [7], "limit": 0}])
    # Muchos ids (sobre el tope del índice): sigue por
    # kind/sin kinds.
    muchos = [ev1["id"]] + [f"{i:064x}" for i in range(1, 41)]
    suscribir(oyente, "muchos", [{"ids": muchos, "limit": 0}])
    # Dos filtros con ids: indexable por la unión.
    suscribir(oyente, "union", [{"ids": [ev1["id"]], "limit": 0},
                                {"ids": [ev2["id"]], "limit": 0}])
    # ids vacío nunca coincide.
    suscribir(oyente, "vacia", [{"ids": [], "limit": 0}])
    suscribir(oyente, "reemplazo", [{"ids": [ev3["id"]], "limit": 0}])
    suscribir(oyente, "cierre", [{"ids": [ev4["id"]], "limit": 0}])

    got = publicar_y_juntar(pub, oyente, ev=ev1)
    assert got == ["id", "muchos", "sin-kinds-id", "union"], got
    got = publicar_y_juntar(pub, oyente, ev=ev2)
    assert got == ["union"], got
    # Kind 7 sin id pedido: solo mixta, por su filtro amplio.
    got = publicar_y_juntar(pub, oyente, kind=7)
    assert got == ["mixta"], got

    # Reemplazar reemplazo por id ajeno y cerrar cierre:
    # ev3 y ev4 ya no le llegan a nadie.
    suscribir(oyente, "reemplazo", [{"ids": [AJENO], "limit": 0}])
    oyente.ws.enviar(["CLOSE", "cierre"])
    got = publicar_y_juntar(pub, oyente, ev=ev3)
    assert got == [], got
    got = publicar_y_juntar(pub, oyente, ev=ev4)
    assert got == [], got
    print("control: id/sin-kinds/mixta/muchos/union/vacia/"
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
                          [{"ids": [AJENO], "limit": 0}])
            suscriptores.append(cliente)
        print(f"{CONEXIONES} conexiones x {SUBS} subs ids[ajeno] "
              f"= {CONEXIONES * SUBS} subs vivas")

        con = [rafaga(url, f"con subs id ajeno {i}") for i in range(5)]
        print(f"mediana sin {statistics.median(sin):.0f} ms, "
              f"con {statistics.median(con):.0f} ms")
        controles(url)
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
