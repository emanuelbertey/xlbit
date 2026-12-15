"""Goteo de a 1 byte contra el framing WS propio de ndart.

lib/conexion_ws.dart guarda los chunks del socket en una lista
y consume con removeAt(0) por chunk: un cliente que gotea un
frame de ~96 KiB de a 1 byte (TCP_NODELAY + pausa corta) deja
~96k chunks en la lista y el consumo al completar el frame es
cuadrático en el hilo principal, frenando a todos los demás.

Mide: tiempo desde el último byte hasta la respuesta del relay
(NOTICE por JSON inválido) y latencia de un GET NIP-11 honesto
lanzado justo tras el último byte. Levanta el relay desde
~/workspace/ndart (bin/ndart.dart).
"""
import os
import socket
import threading
import time

from bench_fragmentos_ws import arrancar, frame, handshake, rss_mib

LARGO = 96 * 1024
PAUSA = 0.0001  # entre bytes: que lleguen como chunks separados


def main():
    proc, puerto, tmp = arrancar()
    try:
        time.sleep(1)
        print(f"RSS base {rss_mib(proc.pid)} MiB")
        ws = handshake(puerto)
        ws.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        datos = frame(True, 1, b"a" * LARGO)
        t0 = time.time()
        for i in range(len(datos)):
            ws.sendall(datos[i:i + 1])
            time.sleep(PAUSA)
        t_ultimo = time.time()
        print(f"goteo de {len(datos)} bytes en {t_ultimo - t0:.1f} s")

        # Honesto en paralelo, justo cuando el relay consume.
        honesto = {}

        def get_honesto():
            t = time.time()
            with socket.create_connection(("127.0.0.1", puerto),
                                          timeout=30) as h:
                h.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n"
                          b"Accept: application/nostr+json\r\n"
                          b"Connection: close\r\n\r\n")
                honesto["bytes"] = len(h.recv(65536))
            honesto["ms"] = (time.time() - t) * 1000

        hilo = threading.Thread(target=get_honesto)
        hilo.start()
        ws.settimeout(60)
        resp = ws.recv(65536)
        t_resp = (time.time() - t_ultimo) * 1000
        hilo.join()
        print(f"respuesta al goteo: {len(resp)} bytes en "
              f"{t_resp:.0f} ms tras el último byte; "
              f"GET honesto {honesto.get('bytes')} bytes en "
              f"{honesto.get('ms', -1):.0f} ms; "
              f"RSS {rss_mib(proc.pid)} MiB, vivo={proc.poll() is None}")
        ws.close()
    finally:
        proc.kill()
        proc.wait()
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
