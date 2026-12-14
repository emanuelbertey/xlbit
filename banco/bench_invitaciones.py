"""Banco: acuñación de invitaciones NIP-43 (kind 28935) sin auth.

Pedir 28935 por REQ hacía que el relay, sin autenticar a nadie,
creara un claim permanente en SQLite y firmara el evento
Schnorr en el hilo principal, uno por REQ. Con el rate limit de
60 de ráfaga por conexión y 100 conexiones por IP, una sola IP
acuñaba miles de claims válidos (cada uno sirve para un join
28934: la invitación dejaba de ser invitación), llenaba la tabla
claims sin techo y competía por el hilo principal firmando.

Escenario: 20 conexiones anónimas x 25 REQ kinds[28935] cada
una (REQ+CLOSE = 50 mensajes, dentro de la ráfaga de 60: un REQ
descartado por rate limit no recibe EOSE y el banco colgaría),
contando claims distintos recibidos
(= filas creadas en claims) y el tiempo total; después, latencia
de un REQ honesto. Con el tope (una invitación viva por conexión
+ techo global de claims pendientes, limites.dart) cada conexión
recibe siempre el mismo claim y el total queda acotado.

Uso: python3 banco/bench_invitaciones.py
"""
import os
import statistics
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

CONEXIONES = 20
PEDIDOS = 25


def pedir_invite(ws, sub):
    ws.enviar(["REQ", sub, {"kinds": [28935]}])
    claim = None
    while True:
        m = ws.recibir()
        if m[0] == "EVENT":
            claim = [t[1] for t in m[2]["tags"] if t[0] == "claim"][0]
        elif m[0] == "EOSE":
            ws.enviar(["CLOSE", sub])
            return claim
        elif m[0] == "NOTICE":
            continue
        else:
            raise AssertionError(m)


def main():
    proc, url = arrancar_relay()
    try:
        claims = []
        errores = []

        def inundar(n):
            try:
                ws = WsCliente(url)
                for i in range(PEDIDOS):
                    c = pedir_invite(ws, f"inv{i}")
                    if c:
                        claims.append(c)
                ws.cerrar()
            except Exception as e:  # noqa: BLE001
                errores.append(e)

        t0 = time.perf_counter()
        hilos = [threading.Thread(target=inundar, args=(n,))
                 for n in range(CONEXIONES)]
        for h in hilos:
            h.start()
        # REQ honesto mientras acuñan: mediana de 20 pedidos.
        honesto = WsCliente(url)
        latencias = []
        for i in range(20):
            t = time.perf_counter()
            honesto.enviar(["REQ", f"h{i}", {"kinds": [1], "limit": 1}])
            while honesto.recibir()[0] != "EOSE":
                pass
            honesto.enviar(["CLOSE", f"h{i}"])
            latencias.append((time.perf_counter() - t) * 1000)
        for h in hilos:
            h.join()
        total = time.perf_counter() - t0
        assert not errores, errores
        distintos = len(set(claims))
        print(f"{CONEXIONES} conexiones x {PEDIDOS} REQ 28935 anónimos: "
              f"{len(claims)} invitaciones, {distintos} claims distintos "
              f"(= filas en claims) en {total:.2f} s "
              f"({len(claims) / total:.0f} invitaciones/s)")
        print(f"REQ honesto durante la acuñación: mediana "
              f"{statistics.median(latencias):.1f} ms, "
              f"máx {max(latencias):.1f} ms")
        # El tope: una viva por conexión -> a lo sumo CONEXIONES.
        assert distintos <= CONEXIONES, (
            f"{distintos} claims distintos: acuñación sin tope")
        print("bench_invitaciones: OK (acuñación acotada)")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
