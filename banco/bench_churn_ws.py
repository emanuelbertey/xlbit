"""Banco: churn de conexiones WS (conectar/cerrar en bucle).

El upgrade WS no pasa por el rate limit HTTP (relay.dart) y el
tope de conexiones es de concurrentes por IP, no de ritmo:
conectar, esperar el 101 y cerrar libera el cupo al instante,
así que una sola IP puede forzar handshakes (parseo HTTP +
SHA-1 del accept + registro de sesión + bomba de salida +
timer de ping) sin techo de ritmo, compitiendo por el hilo
principal con los clientes honestos.

Mide handshakes/s aceptados (101) y rechazados (429) y la
mediana de un REQ honesto durante el churn.
Uso: python3 banco/bench_churn_ws.py
"""
import base64
import os
import socket
import statistics
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay_local import Cliente, arrancar_relay  # noqa: E402

HILOS = 16
SEGUNDOS = 6.0

PEDIDO = (
    "GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n"
    "Upgrade: websocket\r\nConnection: Upgrade\r\n"
    "Sec-WebSocket-Key: {clave}\r\nSec-WebSocket-Version: 13\r\n\r\n"
)


def latencia_req(cliente, n=15):
    tiempos = []
    for _ in range(n):
        t0 = time.perf_counter()
        cliente.pedir({"kinds": [1], "limit": 1})
        tiempos.append((time.perf_counter() - t0) * 1000)
    return statistics.median(tiempos)


def main():
    proc, url = arrancar_relay()
    puerto = int(url.removeprefix("ws://").split(":")[1])
    try:
        cliente = Cliente(url)
        for _ in range(5):
            cliente.pedir({"kinds": [1], "limit": 1})
        antes = latencia_req(cliente)

        parar = threading.Event()
        aceptados = [0] * HILOS
        rechazados = [0] * HILOS

        def churn(i):
            while not parar.is_set():
                clave = base64.b64encode(os.urandom(16)).decode()
                try:
                    with socket.create_connection(
                            ("127.0.0.1", puerto), timeout=10) as s:
                        s.setsockopt(socket.IPPROTO_TCP,
                                     socket.TCP_NODELAY, 1)
                        s.sendall(PEDIDO.format(clave=clave).encode())
                        datos = b""
                        while b"\r\n\r\n" not in datos:
                            trozo = s.recv(65536)
                            if not trozo:
                                break
                            datos += trozo
                except OSError:
                    continue
                linea = datos.split(b"\r\n")[0] if datos else b""
                if b" 101 " in linea:
                    aceptados[i] += 1
                elif b" 429 " in linea:
                    rechazados[i] += 1

        hilos = [threading.Thread(target=churn, args=(i,), daemon=True)
                 for i in range(HILOS)]
        t0 = time.perf_counter()
        for h in hilos:
            h.start()
        time.sleep(1.0)  # régimen
        durante = latencia_req(cliente)
        resto = SEGUNDOS - (time.perf_counter() - t0)
        if resto > 0:
            time.sleep(resto)
        parar.set()
        for h in hilos:
            h.join(timeout=5)
        total = time.perf_counter() - t0
        ok, no = sum(aceptados), sum(rechazados)
        print(f"REQ honesto antes:   {antes:.2f} ms mediana")
        print(f"REQ honesto churn:   {durante:.2f} ms mediana")
        print(f"handshakes 101: {ok} en {total:.1f} s = {ok / total:.0f}/s")
        print(f"rechazados 429: {no} en {total:.1f} s = {no / total:.0f}/s")
        # El honesto sigue vivo y el relay acepta de nuevo tras
        # parar el churn (la cubeta recarga).
        time.sleep(2.0)
        nuevo = Cliente(url)
        nuevo.pedir({"kinds": [1], "limit": 1})
        print("cliente nuevo tras churn: OK")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
