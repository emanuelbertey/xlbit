"""Banco: memoria retenida por el filtro crudo de cada suscripción.

NIP-01 manda ignorar las claves desconocidas de un filtro, pero si
el relay retiene el mapa crudo tal como vino (Filtro.raw), el
relleno de una clave desconocida queda vivo mientras viva la
suscripción: 10 filtros x ~12 KB por REQ (entra en maxMensaje),
20 suscripciones por conexión = ~2,4 MB por conexión que no
filtran nada, multiplicable rotando conexiones (100 por IP).
Lo mismo con valores duplicados: se deduplican para SQL/difusión
pero la lista cruda con las 1.000 copias quedaba retenida igual.

Mide RSS del relay antes/después de abrir las suscripciones con
relleno y que un REQ honesto sigue respondiendo.

Uso: python3 banco/bench_filtro_crudo.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_consumidor_lento import rss_relay_mb  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

CONEXIONES = 30
SUBS = 20          # maxSuscripciones
FILTROS = 10       # maxFiltros
RELLENO = 12_000   # x10 filtros ~= 120 KB, entra en maxMensaje


def main():
    proc, url = arrancar_relay()
    try:
        # Calentar: un REQ honesto y su EOSE antes de medir.
        honesto = WsCliente(url)
        honesto.enviar(["REQ", "calentar", {"kinds": [1]}])
        assert honesto.recibir()[0] == "EOSE"
        honesto.enviar(["CLOSE", "calentar"])
        time.sleep(0.5)
        antes = rss_relay_mb(proc)

        clientes = []
        relleno = "x" * RELLENO
        for c in range(CONEXIONES):
            ws = WsCliente(url)
            clientes.append(ws)
            for s in range(SUBS):
                ws.enviar(["REQ", f"s{s}"] + [
                    {"kinds": [1], "relleno": relleno}
                    for _ in range(FILTROS)])
                m = ws.recibir()
                assert m[0] == "EOSE", m
        time.sleep(0.5)
        despues = rss_relay_mb(proc)

        t0 = time.time()
        honesto.enviar(["REQ", "honesto", {"kinds": [1], "limit": 1}])
        m = honesto.recibir()
        ms = (time.time() - t0) * 1000
        assert m[0] == "EOSE", m

        mb_relleno = CONEXIONES * SUBS * FILTROS * RELLENO / 1e6
        print(f"relleno enviado: {mb_relleno:.0f} MB en claves "
              f"desconocidas ({CONEXIONES} conexiones x {SUBS} subs "
              f"x {FILTROS} filtros x {RELLENO} caracteres)")
        print(f"RSS relay: {antes:.0f} MB -> {despues:.0f} MB "
              f"(+{despues - antes:.0f} MB con las suscripciones vivas)")
        print(f"REQ honesto tras la carga: EOSE en {ms:.1f} ms")
        for ws in clientes:
            ws.cerrar()
        honesto.cerrar()
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
