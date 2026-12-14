"""Banco: inundación HTTP rotando IP de origen.

El rate limit HTTP es por IP (limites.dart) y las cubetas se
podan en sesion.dart: al pasar 4.096 IPs, CADA pedido HTTP
escaneaba el mapa entero buscando inactivas (removeWhere sin
amortizar). Rotando IPs —en IPv6 un /64 da millones— el mapa
crece hasta las IPs vistas en la ventana de inactividad
(ráfaga/porSegundo = 3 s) y cada GET paga un escaneo O(n) en
el hilo principal, además de servirse entero (cubeta nueva =
ráfaga completa). Acá se rota por 127.0.0.0/8, que Linux trata
como loopback y el relay ve como IPs distintas.

Mide GET/s aceptados y la mediana de un REQ honesto durante la
inundación. Uso: python3 banco/bench_http_ips.py
"""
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

        parar = False
        contador = [0]
        candado = threading.Lock()
        aceptados = [0] * HILOS
        rechazados = [0] * HILOS

        def inundar(i):
            while not parar:
                with candado:
                    contador[0] += 1
                    n = contador[0]
                ip = f"127.{(n >> 16) & 255}.{(n >> 8) & 255}.{n & 255}"
                try:
                    with socket.socket() as s:
                        s.settimeout(10)
                        s.bind((ip, 0))
                        s.connect(("127.0.0.1", puerto))
                        s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n"
                                  b"Accept: application/nostr+json\r\n"
                                  b"Connection: close\r\n\r\n")
                        datos = b""
                        while b"\r\n\r\n" not in datos:
                            trozo = s.recv(65536)
                            if not trozo:
                                break
                            datos += trozo
                        # Drenar el cuerpo para no medir RST.
                        while s.recv(65536):
                            pass
                except OSError:
                    continue
                if b" 200 " in datos.split(b"\r\n")[0]:
                    aceptados[i] += 1
                else:
                    rechazados[i] += 1

        hilos = [threading.Thread(target=inundar, args=(i,))
                 for i in range(HILOS)]
        t0 = time.perf_counter()
        for t in hilos:
            t.start()
        # Dejar que el mapa de cubetas pase los 4.096 y llegue
        # a régimen (ventana de inactividad de 3 s).
        time.sleep(3.5)
        durante = latencia_req(cliente)
        resto = SEGUNDOS - (time.perf_counter() - t0)
        if resto > 0:
            time.sleep(resto)
        parar = True
        for t in hilos:
            t.join()
        dt = time.perf_counter() - t0
        total = sum(aceptados)
        print(f"GET rotando IP: {total} aceptados en {dt:.2f} s = "
              f"{total / dt:.0f}/s, {sum(rechazados)} no-200, "
              f"{contador[0]} IPs distintas")
        print(f"REQ honesto: mediana {antes:.2f} ms antes, "
              f"{durante:.2f} ms durante la inundación")
    finally:
        proc.kill()


if __name__ == "__main__":
    main()
