"""Banco: costo de desenmascarar frames WS grandes en el hilo principal.

30 conexiones inundan con frames de texto de 100 KB (JSON inválido:
el relay desenmascara y decodifica UTF-8 antes del rate-limit, que
recién se cobra en el handler) mientras un usuario honesto mide
REQ->EOSE. Desenmascarar byte a byte en Dart cobra ~0,21 ms por
frame de 100 KB en el hilo que también atiende al honesto; por
palabras de 64 bits, ~0,02 ms.

Uso: python3 banco/bench_mascara_ws.py
"""
import os
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ws_cliente import WsCliente  # noqa: E402

NDART = os.path.expanduser("~/workspace/ndart")
CONEXIONES = 30
FRAMES = 150
TAMANO = 100_000


def arrancar(puerto, tmp):
    dart = os.path.expanduser("~/workspace/flutter/bin/dart")
    if not os.path.exists(dart):
        dart = "dart"
    env = dict(os.environ, TMPDIR=os.path.join(NDART, ".tmp"))
    proc = subprocess.Popen(
        [dart, "run", "bin/ndart.dart", str(puerto),
         os.path.join(tmp, "relay.db"), os.path.join(tmp, "identidad.key")],
        cwd=NDART, env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    fin = time.time() + 60
    while time.time() < fin:
        try:
            with socket.create_connection(("127.0.0.1", puerto), timeout=1):
                return proc
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError(f"relay murió:\n{proc.stdout.read()}")
            time.sleep(0.2)
    proc.kill()
    raise RuntimeError("relay no levantó en 60 s")


def frame_grande():
    datos = b"x" * TAMANO
    mascara = b"\x01\x02\x03\x04"
    enmascarado = bytes(b ^ mascara[i % 4] for i, b in enumerate(datos))
    return struct.pack("!BBQ", 0x81, 0x80 | 127, len(datos)) + mascara + enmascarado


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_mascara_")
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    frame = frame_grande()
    try:
        honesto = WsCliente(url)
        inundadores = [WsCliente(url) for _ in range(CONEXIONES)]
        # Calentar y verificar que el honesto responde sin inundación.
        honesto.enviar(["REQ", "h", {"kinds": [1], "limit": 1}])
        assert honesto.recibir()[0] == "EOSE"
        honesto.enviar(["CLOSE", "h"])
        for ronda in range(3):
            tiempos = []
            fin_inundacion = threading.Event()

            def inundar(ws):
                try:
                    for _ in range(FRAMES):
                        ws.sock.sendall(frame)
                except OSError:
                    pass

            hilos = [threading.Thread(target=inundar, args=(ws,))
                     for ws in inundadores]
            t0 = time.perf_counter()
            for h in hilos:
                h.start()
            # REQ honesto repetido mientras dura la inundación.
            while any(h.is_alive() for h in hilos):
                t = time.perf_counter()
                honesto.enviar(["REQ", "h", {"kinds": [1], "limit": 1}])
                while honesto.recibir()[0] != "EOSE":
                    pass
                tiempos.append((time.perf_counter() - t) * 1000)
                honesto.enviar(["CLOSE", "h"])
            for h in hilos:
                h.join()
            duracion = time.perf_counter() - t0
            fin_inundacion.set()
            print(f"ronda {ronda}: inundación {duracion:.2f} s, "
                  f"REQ honesto n={len(tiempos)} "
                  f"mediana {statistics.median(tiempos):.2f} ms "
                  f"máx {max(tiempos):.2f} ms", flush=True)
            time.sleep(1)  # que el relay termine de procesar lo encolado
        # Tras la inundación el honesto sigue respondiendo.
        honesto.enviar(["REQ", "h", {"kinds": [1], "limit": 1}])
        assert honesto.recibir()[0] == "EOSE"
        print("honesto OK tras la inundación")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
