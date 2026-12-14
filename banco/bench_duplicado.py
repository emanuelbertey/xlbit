"""Banco: costo de re-publicar un evento ya guardado (duplicado).

Los relays reciben el mismo evento de muchos clientes (rebroadcast,
sync entre relays). Si cada duplicado paga la verificación Schnorr
completa aunque el id+sig ya estén en SQLite verificados, una
inundación de duplicados satura el pool y encola a los eventos
nuevos honestos. Mide, por WebSocket con usuarios Python, el
throughput de OK `duplicate` con 10 conexiones x 50 duplicados en
ráfaga (bajo el rate limit de 60/conexión).

Uso: python3 banco/bench_duplicado.py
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
RONDAS = 3


def main():
    proc, url = arrancar_relay()
    try:
        evento = crear_evento(Claves(), "nota que se re-publica")
        ws = WsCliente(url)
        ws.enviar(["EVENT", evento])
        m = ws.recibir()
        assert m[0] == "OK" and m[2], m
        # Calentar pool/JIT con duplicados que no se miden.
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
        print(f"duplicados: {total} OK duplicate por ronda "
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
