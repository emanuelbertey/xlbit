"""Banco: consumidor lento (backpressure de salida).

Un cliente se suscribe con 20 suscripciones al mismo kind y deja
de leer el socket. Cada evento efímero de ~90 KB que publican
otros se le difunde 20 veces (~1,8 MB por evento): si la salida
del WebSocket no tiene tope, todo eso se acumula en memoria del
relay (buffer de dart:io) aunque el cliente nunca lea, y el RSS
crece sin límite con eventos que ni siquiera se guardan.

Mide RSS del proceso relay antes/después, que un cliente honesto
sigue respondiendo, y al final cuánto había encolado para el
lento (o si el relay lo cortó por cola de salida llena).

Uso: python3 banco/bench_consumidor_lento.py
"""
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

PUBLICADORES = 6
POR_PUBLICADOR = 25  # bajo la ráfaga de 60/conexión
TAMANO = 90_000
SUBS = 20


def rss_relay_mb(proc):
    """RSS del árbol del relay (dart run + VM) en MB."""
    pids = {proc.pid}
    cambio = True
    while cambio:
        cambio = False
        for nombre in os.listdir("/proc"):
            if not nombre.isdigit():
                continue
            try:
                with open(f"/proc/{nombre}/stat") as f:
                    ppid = int(f.read().rsplit(") ", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            if ppid in pids and int(nombre) not in pids:
                pids.add(int(nombre))
                cambio = True
    total = 0
    for pid in pids:
        try:
            with open(f"/proc/{pid}/status") as f:
                for linea in f:
                    if linea.startswith("VmRSS:"):
                        total += int(linea.split()[1])
        except OSError:
            pass
    return total / 1024


def main():
    proc, url = arrancar_relay()
    try:
        claves = Claves()
        eventos = [
            crear_evento(claves, f"{i:06d}" + "x" * TAMANO, kind=20001)
            for i in range(PUBLICADORES * POR_PUBLICADOR)
        ]
        lento = WsCliente(url)
        lento.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        for i in range(SUBS):
            lento.enviar(["REQ", f"s{i}", {"kinds": [20001]}])
        for _ in range(SUBS):
            assert lento.recibir()[0] == "EOSE"
        # Desde acá el lento no lee nunca más.

        rss_antes = rss_relay_mb(proc)
        t0 = time.perf_counter()
        publicadores = [WsCliente(url) for _ in range(PUBLICADORES)]
        for p, ws in enumerate(publicadores):
            for ev in eventos[p * POR_PUBLICADOR:(p + 1) * POR_PUBLICADOR]:
                ws.enviar(["EVENT", ev])
        for ws in publicadores:
            for _ in range(POR_PUBLICADOR):
                m = ws.recibir()
                assert m[0] == "OK" and m[2], m
        time.sleep(2)
        rss_despues = rss_relay_mb(proc)
        total_mb = len(eventos) * SUBS * TAMANO / 1048576
        print(f"eventos efímeros: {len(eventos)} x {TAMANO} B, "
              f"difundidos x{SUBS} al lento = {total_mb:.0f} MB en "
              f"{time.perf_counter() - t0:.1f} s")
        print(f"RSS relay: {rss_antes:.0f} MB -> {rss_despues:.0f} MB "
              f"({rss_despues - rss_antes:+.0f} MB)")

        honesto = WsCliente(url)
        t0 = time.perf_counter()
        honesto.enviar(["REQ", "h", {"kinds": [1], "limit": 1}])
        assert honesto.recibir()[0] == "EOSE"
        print(f"REQ honesto tras la inundación: "
              f"{(time.perf_counter() - t0) * 1000:.0f} ms")

        # Al final: ¿el relay cortó al lento o sigue todo encolado?
        lento.sock.settimeout(5)
        drenados = 0
        cortado = False
        try:
            while drenados < 800 * 1048576:
                datos = lento.sock.recv(262144)
                if not datos:
                    cortado = True
                    break
                drenados += len(datos)
        except ConnectionResetError:
            cortado = True
        except socket.timeout:
            cortado = False
        print(f"lento: {'cortado por el relay' if cortado else 'sigue conectado'}, "
              f"{drenados / 1048576:.0f} MB drenados al leer")
    finally:
        proc.kill()


if __name__ == "__main__":
    main()
