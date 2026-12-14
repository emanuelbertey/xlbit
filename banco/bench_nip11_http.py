"""Banco: inundación HTTP GET de la info NIP-11.

La info se sirve en el hilo principal, el mismo que atiende WS:
cada GET hacía 4 SELECT sin preparar a relay_info (name,
description, icon x2) más el jsonEncode. Sin auth y sin rate
limit (el de mensajes es por conexión WS), un GET flood compite
con los REQ honestos. Mide GET/s con 8 conexiones keep-alive y
la mediana de un REQ honesto antes y durante la inundación.
Con el rate limit HTTP por IP (ráfaga 60 + 20/s, limites.dart)
casi todo debe dar 429 y el REQ honesto no debe resentirse.

Uso: python3 banco/bench_nip11_http.py
"""
import http.client
import os
import statistics
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay_local import Cliente, arrancar_relay  # noqa: E402

HILOS = 8
SEGUNDOS = 3.0


def latencia_req(cliente, n=15):
    # 15 REQ + 15 CLOSE por fase: más choca con el rate limit
    # por conexión (ráfaga 60, recarga 20/s).
    tiempos = []
    for _ in range(n):
        t0 = time.perf_counter()
        cliente.pedir({"kinds": [1], "limit": 1})
        tiempos.append((time.perf_counter() - t0) * 1000)
    return statistics.median(tiempos)


def main():
    proc, url = arrancar_relay()
    host, puerto = url.removeprefix("ws://").split(":")
    try:
        cliente = Cliente(url)
        # Calentar JIT/SQLite antes de medir.
        for _ in range(5):
            cliente.pedir({"kinds": [1], "limit": 1})
        antes = latencia_req(cliente)

        parar = False
        conteo = [0] * HILOS
        rechazados = [0] * HILOS

        def inundar(i):
            c = http.client.HTTPConnection(host, int(puerto), timeout=10)
            while not parar:
                try:
                    c.request("GET", "/", headers={
                        "Accept": "application/nostr+json"})
                    r = c.getresponse()
                    cuerpo = r.read()
                except OSError:
                    # El 429 cierra la conexión (sin keep-alive):
                    # reintentar paga conexión nueva.
                    c = http.client.HTTPConnection(
                        host, int(puerto), timeout=10)
                    continue
                if r.status == 429:
                    rechazados[i] += 1
                    continue
                assert r.status == 200 and b'"ndart"' in cuerpo, cuerpo[:80]
                conteo[i] += 1
            c.close()

        hilos = [threading.Thread(target=inundar, args=(i,))
                 for i in range(HILOS)]
        t0 = time.perf_counter()
        for t in hilos:
            t.start()
        time.sleep(0.5)
        durante = latencia_req(cliente)
        resto = SEGUNDOS - (time.perf_counter() - t0)
        if resto > 0:
            time.sleep(resto)
        parar = True
        for t in hilos:
            t.join()
        dt = time.perf_counter() - t0
        total = sum(conteo)
        print(f"GET NIP-11: {total} aceptados en {dt:.2f} s = "
              f"{total / dt:.0f}/s, {sum(rechazados)} rechazados 429 "
              f"({HILOS} conexiones keep-alive, misma IP)")
        print(f"REQ honesto mediana: {antes:.2f} ms antes, "
              f"{durante:.2f} ms durante la inundación")
    finally:
        proc.kill()


if __name__ == "__main__":
    main()
