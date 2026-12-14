"""Banco: difusión en vivo contra suscripciones que no coinciden.

La difusión probaba cada evento contra TODAS las suscripciones
vivas (conexiones x 20 subs x 10 filtros): con el tope de 1.000
conexiones son 200.000 filtros por evento en el hilo principal,
aunque casi todos pidan kinds que el evento no tiene. Un filtro
con `kinds` solo puede coincidir si el kind del evento está en
su lista, así que las suscripciones se indexan por kind
(sesion.dart) y la difusión solo prueba las candidatas: las del
kind del evento más las sin `kinds`.

Mide una ráfaga de 10 publicadores Python x 30 kind 1
pre-firmados (pipelined, tiempo hasta el último OK) sin
suscriptores y con 90 conexiones x 20 subs x 10 filtros de
kinds ajenos (18.000 filtros vivos que no coinciden).
Uso: python3 banco/bench_difusion_kinds.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay  # noqa: E402

CONEXIONES = 90
SUBS = 20
FILTROS = 10
PUBLICADORES = 10
EVENTOS = 30


def rafaga(url, etiqueta, eventos=EVENTOS):
    # Pre-firmar antes de conectar: firmar 500 eventos en
    # Python tarda más que el ping WS de 30 s y el relay corta
    # las conexiones mudas (el cliente solo responde pong al
    # recibir).
    claves = Claves()
    tandas = [[crear_evento(claves, f"{etiqueta} {p} {i} {time.time_ns()}")
               for i in range(eventos)] for p in range(PUBLICADORES)]
    clientes = [Cliente(url) for _ in range(PUBLICADORES)]
    t0 = time.perf_counter()
    for c, tanda in zip(clientes, tandas):
        for ev in tanda:
            c.ws.enviar(["EVENT", ev])
    for c in clientes:
        for _ in range(eventos):
            m = c.ws.recibir()
            assert m[0] == "OK" and m[2] is True, m
    ms = (time.perf_counter() - t0) * 1000
    total = PUBLICADORES * eventos
    print(f"{etiqueta}: {total} kind 1 en {ms:.0f} ms "
          f"({total / ms * 1000:.0f} ev/s)")
    for c in clientes:
        c.cerrar()
    return ms


def main():
    proc, url = arrancar_relay()
    try:
        rafaga(url, "calentamiento", eventos=10)
        rafaga(url, "sin suscriptores")

        suscriptores = []
        for _ in range(CONEXIONES):
            cliente = Cliente(url)
            for s in range(SUBS):
                filtros = [{"kinds": [40000 + f], "limit": 1}
                           for f in range(FILTROS)]
                cliente.ws.enviar(["REQ", f"s{s}", *filtros])
                m = cliente.ws.recibir()
                assert m[0] == "EOSE", m
            suscriptores.append(cliente)
        total = CONEXIONES * SUBS * FILTROS
        print(f"{CONEXIONES} conexiones x {SUBS} subs x {FILTROS} "
              f"filtros kinds ajenos = {total} filtros vivos")

        rafaga(url, f"con {total} filtros que no coinciden")
        # Control de entrega: una sub kinds[1] sí recibe en vivo.
        oyente = Cliente(url)
        oyente.ws.enviar(["REQ", "oye", {"kinds": [1], "limit": 0}])
        assert oyente.ws.recibir()[0] == "EOSE"
        pub = Cliente(url)
        ev = crear_evento(pub.claves, f"control {time.time_ns()}")
        pub.ws.enviar(["EVENT", ev])
        assert pub.ws.recibir()[0] == "OK"
        m = oyente.ws.recibir()
        assert m[0] == "EVENT" and m[1] == "oye" and m[2]["id"] == ev["id"], m
        print("control: la sub kinds[1] recibió el evento en vivo")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
