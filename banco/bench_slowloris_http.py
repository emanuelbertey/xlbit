"""Banco: slowloris HTTP (conexiones a medio abrir).

El tope de conexiones es solo WS (tras el upgrade): una conexión
TCP que manda media cabecera HTTP y se calla nunca llega a
`_alPedido`, no cuenta para ningún tope y dart:io la deja viva
hasta 2 x idleTimeout del HttpServer (defecto 120 s, o sea hasta
240 s; gotear bytes no la salva ni la condena: la marca idle solo
se limpia al completar un pedido). Sin tope de cantidad, abrir
miles agota descriptores (ulimit -n 4096 en esta VM) y el cliente
honesto no puede ni conectar.

Abre 300 sockets con media cabecera, mide GET NIP-11 honesto y
cuántos sockets siguen abiertos a los 8 s. Con
RELAY_HTTP_IDLE_SEGUNDOS=2 tienen que caer todos antes.

Uso: python3 banco/bench_slowloris_http.py
     RELAY_HTTP_IDLE_SEGUNDOS=2 python3 banco/bench_slowloris_http.py
"""
import os
import select
import socket
import statistics
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay_local import arrancar_relay  # noqa: E402

N = 300
ESPERA = 8.0


def abiertos(sockets):
    # Un socket cortado por el relay se lee como EOF/error.
    vivos = 0
    for s in sockets:
        r, _, _ = select.select([s], [], [], 0)
        if not r:
            vivos += 1
        elif s.recv(1, socket.MSG_PEEK) != b"":
            vivos += 1
    return vivos


def main():
    idle = os.environ.get("RELAY_HTTP_IDLE_SEGUNDOS")
    proc, url = arrancar_relay(
        {"RELAY_HTTP_IDLE_SEGUNDOS": idle} if idle else None)
    host, puerto = url.removeprefix("ws://").split(":")
    puerto = int(puerto)
    try:
        t0 = time.perf_counter()
        sockets = []
        for _ in range(N):
            s = socket.create_connection((host, puerto), timeout=5)
            # Media cabecera: nunca llega el CRLF final.
            s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n")
            sockets.append(s)
        print(f"{N} sockets a medio abrir en "
              f"{(time.perf_counter() - t0) * 1000:.0f} ms "
              f"(RELAY_HTTP_IDLE_SEGUNDOS={idle or 'defecto'})")

        tiempos = []
        for _ in range(15):
            t0 = time.perf_counter()
            with urllib.request.urlopen(
                    f"http://{host}:{puerto}/", timeout=10) as r:
                assert b'"ndart"' in r.read()
            tiempos.append((time.perf_counter() - t0) * 1000)
        print(f"GET honesto mediana con {N} slowloris: "
              f"{statistics.median(tiempos):.2f} ms")

        time.sleep(ESPERA)
        print(f"sockets slowloris abiertos a los {ESPERA:.0f} s: "
              f"{abiertos(sockets)}/{N}")
        for s in sockets:
            s.close()
    finally:
        proc.kill()


if __name__ == "__main__":
    main()
