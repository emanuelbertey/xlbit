"""Banco: índice de difusión por kind sin tope de kinds.

Los índices por id/autor/tag de Sesion (lib/sesion.dart)
acotan cuántas referencias multiplica una suscripción
(16), pero el índice por kind no: un REQ válido puede traer
10 filtros x 1.000 kinds distintos (maxFiltros x
maxValoresFiltro) y la suscripción queda indexada bajo los
10.000 kinds. 20 subs por conexión = 200.000 referencias
por conexión, retenidas mientras viva, y poner/quitar la
suscripción recorre la unión entera. Al tope de conexiones
es amplificación de memoria del lado del servidor: el
cliente manda ~60 KB por REQ y el relay retiene la
referencia multiplicada por cada kind.

La salida es la misma que autor/tag/id: unión de kinds
sobre un tope (64) no se indexa por kind y la suscripción
queda como «sin kinds» (candidata siempre, probada con
Filtro.coincide, cuyo set de kinds es O(1)). Eso no crea un
peor caso nuevo por evento: omitir `kinds` ya deja la sub
en ese conjunto con un REQ mínimo. Una lista honesta de
kinds (feed: 1, 6, 7, 9735...) queda muy por debajo.

Mide por WS con usuarios Python: tiempo de armar 30
conexiones x 20 subs x 10 filtros x 1.000 kinds ajenos
(600 subs, 6.000.000 de referencias al índice antes del
tope), RSS del relay, ráfaga honesta de kind 1 con esas
subs vivas, y controles de entrega (muchos kinds con el 1
adentro, mixta sin-kinds + muchos kinds, reemplazo y
CLOSE entregan igual).
Uso: python3 banco/bench_difusion_kinds_grande.py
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

CONEXIONES = 30
SUBS = 20
FILTROS = 10
KINDS_POR_FILTRO = 1000
PUBLICADORES = 5
EVENTOS = 20


def rss_mb(proc):
    with open(f"/proc/{proc.pid}/status") as f:
        for linea in f:
            if linea.startswith("VmRSS:"):
                return int(linea.split()[1]) / 1024
    return -1


def filtros_grandes(base=40000):
    # Kinds ajenos al 1 honesto, todos distintos entre filtros.
    return [{"kinds": list(range(base + i * KINDS_POR_FILTRO,
                                 base + (i + 1) * KINDS_POR_FILTRO)),
             "limit": 0} for i in range(FILTROS)]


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
    ev = crear_evento(pub.claves, f"control {time.time_ns()}", kind=kind)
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
    # Muchos kinds con el 1 adentro (sobre el tope): recibe.
    con_uno = filtros_grandes()
    con_uno[0]["kinds"] = [1] + con_uno[0]["kinds"][1:]
    suscribir(oyente, "muchos-con-1", con_uno)
    # Muchos kinds sin el 1: no recibe el kind 1, sí su kind.
    suscribir(oyente, "muchos-sin-1", filtros_grandes())
    # Mixta: un filtro sin kinds y otro con muchos kinds.
    suscribir(oyente, "mixta", [{"limit": 0}, *filtros_grandes()[:1]])
    # Pocos kinds: sigue por el índice de kind.
    suscribir(oyente, "pocos", [{"kinds": [1, 7], "limit": 0}])
    got = publicar_y_juntar(pub, oyente, kind=1)
    assert got == ["mixta", "muchos-con-1", "pocos"], got
    got = publicar_y_juntar(pub, oyente, kind=40005)
    assert got == ["mixta", "muchos-con-1", "muchos-sin-1"], got
    # Reemplazar muchos-con-1 por kinds ajenos y cerrar mixta:
    # ninguno de los dos vuelve a recibir el kind 1.
    suscribir(oyente, "muchos-con-1", filtros_grandes())
    oyente.ws.enviar(["CLOSE", "mixta"])
    got = publicar_y_juntar(pub, oyente, kind=1)
    assert got == ["pocos"], got
    print("control: muchos/mixta/pocos/reemplazo/CLOSE ok")


def main():
    proc, url = arrancar_relay()
    try:
        rafaga(url, "calentamiento")
        sin = [rafaga(url, f"sin suscriptores {i}") for i in range(3)]
        print(f"RSS antes: {rss_mb(proc):.0f} MB")

        t0 = time.perf_counter()
        suscriptores = []
        for _ in range(CONEXIONES):
            cliente = Cliente(url)
            for s in range(SUBS):
                suscribir(cliente, f"s{s}", filtros_grandes())
            suscriptores.append(cliente)
        armado = time.perf_counter() - t0
        print(f"{CONEXIONES} conexiones x {SUBS} subs x {FILTROS} filtros "
              f"x {KINDS_POR_FILTRO} kinds = {CONEXIONES * SUBS} subs "
              f"armadas en {armado:.2f} s; RSS {rss_mb(proc):.0f} MB")

        con = [rafaga(url, f"con subs kinds grandes {i}") for i in range(3)]
        print(f"mediana sin {statistics.median(sin):.0f} ms, "
              f"con {statistics.median(con):.0f} ms")
        controles(url)
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
