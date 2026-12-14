"""Banco: difusión en vivo indexada también por autor.

La difusión indexaba las suscripciones solo por kind
(sesion.dart): 90 conexiones x 20 subs kinds[1] de un autor
ajeno eran 1.800 candidatas probadas con Filtro.coincide en
cada kind 1 honesto, aunque ninguna pudiera coincidir por
autor (al tope de 1.000 conexiones serían 20.000). Una
suscripción donde TODOS los filtros piden `authors` exactos
(hex64) solo puede coincidir si el autor del evento está en
la unión de esos autores, así que se indexa por autor (con
tope de autores por suscripción para no multiplicar
referencias: una lista de seguidos grande sigue por kind).

Mide una ráfaga de 5 publicadores Python x 20 kind 1
pre-firmados (pipelined, tiempo hasta el último OK) sin
suscriptores y con esas 1.800 subs vivas, 5 rondas cada una,
y controla que autor exacto / sin kinds con autor / mixta
autor+amplio / muchos autores / reemplazo / CLOSE entreguen
exactamente lo mismo que antes.
Uso: python3 banco/bench_difusion_autor.py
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
AJENO = "f" * 64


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


def publicar_y_juntar(pub, oyente, kind=1):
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
    autor = pub.claves.publica
    suscribir(oyente, "autor", [{"kinds": [1], "authors": [autor],
                                 "limit": 0}])
    suscribir(oyente, "ajeno", [{"kinds": [1], "authors": [AJENO],
                                 "limit": 0}])
    suscribir(oyente, "sin-kinds-autor", [{"authors": [autor], "limit": 0}])
    # Mixta: un filtro por autor ajeno y otro amplio kinds[7]:
    # no es indexable por autor, el kind 7 igual le llega.
    suscribir(oyente, "mixta", [{"authors": [AJENO], "limit": 0},
                                {"kinds": [7], "limit": 0}])
    # Muchos autores (sobre el tope del índice): sigue por kind.
    muchos = [autor] + [f"{i:064x}" for i in range(1, 41)]
    suscribir(oyente, "muchos", [{"kinds": [1], "authors": muchos,
                                  "limit": 0}])
    got = publicar_y_juntar(pub, oyente, kind=1)
    assert got == ["autor", "muchos", "sin-kinds-autor"], got
    got = publicar_y_juntar(pub, oyente, kind=7)
    assert got == ["mixta", "sin-kinds-autor"], got

    # Reemplazar autor por ajeno y cerrar sin-kinds-autor:
    # ninguno de los dos vuelve a recibir.
    suscribir(oyente, "autor", [{"kinds": [1], "authors": [AJENO],
                                 "limit": 0}])
    oyente.ws.enviar(["CLOSE", "sin-kinds-autor"])
    got = publicar_y_juntar(pub, oyente, kind=1)
    assert got == ["muchos"], got
    print("control: autor/sin-kinds/mixta/muchos/reemplazo/CLOSE ok")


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
                          [{"kinds": [1], "authors": [AJENO], "limit": 0}])
            suscriptores.append(cliente)
        print(f"{CONEXIONES} conexiones x {SUBS} subs kinds[1] "
              f"autor ajeno = {CONEXIONES * SUBS} subs vivas")

        con = [rafaga(url, f"con subs autor ajeno {i}") for i in range(5)]
        print(f"mediana sin {statistics.median(sin):.0f} ms, "
              f"con {statistics.median(con):.0f} ms")
        controles(url)
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
