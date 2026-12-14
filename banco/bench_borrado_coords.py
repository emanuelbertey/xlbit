"""Banco: costo de un kind 5 (NIP-09) con muchos tags `a`.

Los ids `e` se deduplican y se aplican por lotes, pero las
coordenadas `a` se aplicaban una por una: upsert de tumba por
copia y una consulta de candidatos por coordenada, en el hilo
principal. Y el duplicado exacto del kind 5 saltea Schnorr
(yaGuardadoConFirma) pero re-aplica el borrado entero, así que
re-mandar el mismo kind 5 con 1.200 copias de la misma
coordenada cobraba ese trabajo en cada OK `duplicate`,
repetible dentro del rate limit por conexión.

Mide por WebSocket, con usuarios Python, el throughput de OK
`duplicate` re-mandando el mismo kind 5 firmado: 1 coordenada,
1.200 copias de la misma y 1.200 coordenadas distintas.

Uso: python3 banco/bench_borrado_coords.py
"""
import json
import os
import statistics
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

CONEXIONES = 5
POR_CONEXION = 40
RONDAS = 3
COORDS = 1200


def marco(evento):
    """Frame WS del EVENT ya enmascarado, una sola vez: el
    enmascarado byte a byte de WsCliente.enviar sobre ~108 KB
    costaba ~10 ms por envío en el cliente Python y tapaba el
    costo del relay que se quiere medir."""
    datos = json.dumps(["EVENT", evento]).encode()
    mascara = b"\x01\x02\x03\x04"
    enmascarado = bytes(b ^ mascara[i % 4] for i, b in enumerate(datos))
    if len(datos) < 65536:
        cabeza = struct.pack("!BBH", 0x81, 0x80 | 126, len(datos))
    else:
        cabeza = struct.pack("!BBQ", 0x81, 0x80 | 127, len(datos))
    return cabeza + mascara + enmascarado


def medir(url, evento):
    frame = marco(evento)
    ws = WsCliente(url)
    ws.sock.sendall(frame)
    m = ws.recibir()
    assert m[0] == "OK" and m[2], m
    for _ in range(10):  # calentar JIT/statements
        ws.sock.sendall(frame)
        assert ws.recibir()[3].startswith("duplicate")
    ws.sock.close()
    tiempos = []
    for _ in range(RONDAS):
        clientes = [WsCliente(url) for _ in range(CONEXIONES)]
        t0 = time.perf_counter()
        for c in clientes:
            for _ in range(POR_CONEXION):
                c.sock.sendall(frame)
        for c in clientes:
            for _ in range(POR_CONEXION):
                m = c.recibir()
                assert m[0] == "OK" and m[2], m
                assert m[3].startswith("duplicate"), m
        tiempos.append(time.perf_counter() - t0)
        for c in clientes:
            c.sock.close()
    total = CONEXIONES * POR_CONEXION
    mediana = statistics.median(tiempos)
    return mediana * 1000 / total, total / mediana


def main():
    proc, url = arrancar_relay()
    try:
        claves = Claves()
        coord = f"30023:{claves.publica}:articulo"
        escenarios = [
            ("1 coordenada", [["a", coord]]),
            (f"{COORDS} copias de la misma",
             [["a", coord] for _ in range(COORDS)]),
            (f"{COORDS} coordenadas distintas",
             [["a", f"30023:{claves.publica}:art-{i}"]
              for i in range(COORDS)]),
        ]
        for nombre, tags in escenarios:
            evento = crear_evento(claves, "", kind=5, tags=tags)
            ms, por_segundo = medir(url, evento)
            print(f"kind 5 {nombre}: {ms:.3f} ms/OK duplicate "
                  f"({por_segundo:.0f}/s, {CONEXIONES} conexiones x "
                  f"{POR_CONEXION}, mediana de {RONDAS} rondas)")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
