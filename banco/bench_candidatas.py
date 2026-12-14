"""Banco: costo de armar las candidatas de la difusión en vivo.

`Sesion.candidatas` (sesion.dart) deduplicaba con un Set de
vistas nuevo por evento difundido, hasheando cada suscripción
candidata aunque no hubiera ninguna sin `kinds` con la que
solapar (el caso común: todas piden kinds). Con 90 conexiones
x 20 subs kinds[1] de un autor ajeno son 1.800 candidatas que
no coinciden por autor: el Set se arma y se descarta por cada
kind 1 que entra, en el hilo principal.

Mide una ráfaga de 5 publicadores Python x 20 kind 1
pre-firmados (pipelined, tiempo hasta el último OK) sin
suscriptores y con esas 1.800 subs vivas, 3 rondas cada una.
Uso: python3 banco/bench_candidatas.py
"""
import os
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


def main():
    proc, url = arrancar_relay()
    try:
        rafaga(url, "calentamiento")
        sin = [rafaga(url, f"sin suscriptores {i}") for i in range(3)]

        suscriptores = []
        for _ in range(CONEXIONES):
            cliente = Cliente(url)
            for s in range(SUBS):
                cliente.ws.enviar(
                    ["REQ", f"s{s}",
                     {"kinds": [1], "authors": [AJENO], "limit": 0}])
                m = cliente.ws.recibir()
                assert m[0] == "EOSE", m
            suscriptores.append(cliente)
        print(f"{CONEXIONES} conexiones x {SUBS} subs kinds[1] "
              f"autor ajeno = {CONEXIONES * SUBS} candidatas/evento")

        con = [rafaga(url, f"con candidatas {i}") for i in range(3)]
        print(f"mediana sin {statistics.median(sin):.0f} ms, "
              f"con {statistics.median(con):.0f} ms")

        # Control: una sub mixta (sin kinds + kinds[1]) recibe
        # una sola vez, y una comodín también.
        oyente = Cliente(url)
        oyente.ws.enviar(["REQ", "mixta", {"limit": 0},
                          {"kinds": [1], "limit": 0}])
        assert oyente.ws.recibir()[0] == "EOSE"
        oyente.ws.enviar(["REQ", "comodin", {"limit": 0}])
        assert oyente.ws.recibir()[0] == "EOSE"
        pub = Cliente(url)
        ev = crear_evento(pub.claves, f"control {time.time_ns()}")
        pub.ws.enviar(["EVENT", ev])
        assert pub.ws.recibir()[0] == "OK"
        recibidas = sorted(oyente.ws.recibir()[1] for _ in range(2))
        assert recibidas == ["comodin", "mixta"], recibidas
        print("control: mixta y comodín recibieron una vez cada una")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
