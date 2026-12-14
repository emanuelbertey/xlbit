"""Banco: costo de la cadena de validación con muchos tags.

Cada EVENT corre en el hilo principal los validadores "donde
aparezca" (zap, goal, client, imeta, i/k, t/r, emoji,
content-warning, L/l, proxy, subject, payto, q, protegido,
expiration). Los que no tienen puerta por nombre de tag
(`Evento.nombresTags`) escanean la lista entera aunque su tag
no esté: con el tope de 2.000 tags eso son pasadas completas
por evento, repetibles con duplicados (que saltean la firma).
Mide por WebSocket con usuarios Python el throughput de OK
`duplicate` de una nota kind 1 con 2.000 tags `e` cortos
(10 conexiones x 50, bajo el rate limit de 60/conexión).

Uso: python3 banco/bench_cadena_tags.py
"""
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

CONEXIONES = 10
POR_CONEXION = 50
RONDAS = 5


def main():
    proc, url = arrancar_relay()
    try:
        evento = crear_evento(Claves(), "nota con muchos tags",
                              tags=[["e", "a" * 8]] * 2000)
        ws = WsCliente(url)
        ws.enviar(["EVENT", evento])
        m = ws.recibir()
        assert m[0] == "OK" and m[2], m
        for _ in range(20):
            ws.enviar(["EVENT", evento])
            assert ws.recibir()[3].startswith("duplicate")
        ws.sock.close()

        tiempos = []
        for _ in range(RONDAS):
            clientes = [WsCliente(url) for _ in range(CONEXIONES)]
            t0 = time.perf_counter()
            for c in clientes:
                for _ in range(POR_CONEXION):
                    c.enviar(["EVENT", evento])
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
        print(f"duplicados 2.000 tags: {total} OK duplicate por ronda "
              f"({CONEXIONES} conexiones x {POR_CONEXION}), "
              f"{RONDAS} rondas")
        print(f"mediana {mediana * 1000:.1f} ms/ronda = "
              f"{total / mediana:.0f} duplicados/s "
              f"({mediana * 1000 / total:.3f} ms/duplicado); "
              f"rondas: {[round(t * 1000) for t in tiempos]} ms")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
