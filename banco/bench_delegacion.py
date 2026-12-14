"""Banco: costo de re-publicar una nota con tag delegation (NIP-26).

El token de delegación es una firma Schnorr del delegante y el
relay la verifica en el hilo principal en cada EVENT que trae el
tag (`motivoDelegacionInvalida` en lib/delegacion.dart). El
duplicado exacto saltea la firma del evento de afuera
(bench_duplicado.py: ~4.340 duplicados/s en kind 1) y la embebida
ya tiene cache (bench_embebido.py), pero si el token se
re-verifica en cada re-publicación — y en cada nota nueva del
mismo delegado, que reusa el mismo tag — el techo pasa a ser esa
verificación sincrónica (~1,7 ms) en el hilo que atiende
WS/SQLite/difusión.

Mide, por WebSocket con usuarios Python, el throughput de OK
`duplicate` de una misma nota kind 1 delegada con 10 conexiones
x 50 duplicados en ráfaga (bajo el rate limit de 60/conexión).

Uso: python3 banco/bench_delegacion.py
"""
import hashlib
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
        delegante, delegado = Claves(), Claves()
        condiciones = "kind=1"
        resumen = hashlib.sha256(
            f"nostr:delegation:{delegado.publica}:{condiciones}"
            .encode()).digest()
        tag = ["delegation", delegante.publica, condiciones,
               delegante.firmar(resumen)]
        nota = crear_evento(delegado, "nota delegada", tags=[tag])
        ws = WsCliente(url)
        ws.enviar(["EVENT", nota])
        m = ws.recibir()
        assert m[0] == "OK" and m[2], m
        # Calentar pool/JIT con duplicados que no se miden.
        for _ in range(20):
            ws.enviar(["EVENT", nota])
            assert ws.recibir()[3].startswith("duplicate")
        ws.sock.close()

        tiempos = []
        for _ in range(RONDAS):
            clientes = [WsCliente(url) for _ in range(CONEXIONES)]
            t0 = time.perf_counter()
            for c in clientes:
                for _ in range(POR_CONEXION):
                    c.enviar(["EVENT", nota])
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
        print(f"duplicados delegados: {total} OK duplicate por ronda "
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
