"""Flood de ping WS contra ndart.

El rate limit de limites.dart es por mensaje Nostr (texto
completo); los frames de control no pasan por Sesion: cada
ping se responde con un pong en conexion_ws.dart sin cubeta
ni pasar por la cola de salida acotada. Un cliente crudo
puede mandar pings en pipeline sin techo y obligar al hilo
principal a parsear frame a frame y escribir un pong por
cada uno, compitiendo con los clientes honestos.

Mide: pongs/s que el relay devuelve a una conexión que
inunda, y mediana de un REQ honesto durante la inundación.
Levanta el relay desde ~/workspace/ndart (bin/ndart.dart).
Uso: python3 banco/bench_ping_ws.py
"""
import base64
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay_local import Cliente  # noqa: E402

NDART = os.path.expanduser("~/workspace/ndart")
DART = os.path.expanduser("~/workspace/flutter/bin/dart")
PINGS = 200_000


def arrancar():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="bench_ping_")
    env = dict(os.environ, TMPDIR=tmp)
    proc = subprocess.Popen(
        [DART, "run", "bin/ndart.dart", str(puerto),
         os.path.join(tmp, "relay.db"), os.path.join(tmp, "id.key")],
        cwd=NDART, env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    fin = time.time() + 60
    while time.time() < fin:
        try:
            with socket.create_connection(("127.0.0.1", puerto), timeout=1):
                return proc, puerto, tmp
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError(f"relay murió:\n{proc.stdout.read()}")
            time.sleep(0.2)
    proc.kill()
    raise RuntimeError("relay no levantó en 60 s")


def handshake(puerto):
    ws = socket.create_connection(("127.0.0.1", puerto), timeout=10)
    ws.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    clave = base64.b64encode(os.urandom(16)).decode()
    ws.sendall((
        "GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n"
        "Upgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {clave}\r\nSec-WebSocket-Version: 13\r\n\r\n"
    ).encode())
    datos = b""
    while b"\r\n\r\n" not in datos:
        trozo = ws.recv(65536)
        if not trozo:
            raise RuntimeError("handshake cortado")
        datos += trozo
    assert b" 101 " in datos.split(b"\r\n")[0], datos[:200]
    return ws


def frame_ping(payload=b""):
    mascara = b"\x01\x02\x03\x04"
    enmascarado = bytes(b ^ mascara[i & 3] for i, b in enumerate(payload))
    return bytes([0x89, 0x80 | len(payload)]) + mascara + enmascarado


def latencia_req(cliente, n=8):
    tiempos = []
    for _ in range(n):
        t0 = time.perf_counter()
        cliente.pedir({"kinds": [1], "limit": 1})
        tiempos.append((time.perf_counter() - t0) * 1000)
    return statistics.median(tiempos)


def main():
    proc, puerto, tmp = arrancar()
    try:
        url = f"ws://127.0.0.1:{puerto}"
        honesto = Cliente(url)
        for _ in range(3):
            honesto.pedir({"kinds": [1], "limit": 1})
        antes = latencia_req(honesto)

        inundador = handshake(puerto)
        bloque = frame_ping() * 5000
        recibidos = [0]
        cierre = [None]
        parar = threading.Event()

        def leer():
            resto = b""
            try:
                while not parar.is_set():
                    datos = inundador.recv(65536)
                    if not datos:
                        break
                    datos = resto + datos
                    i = 0
                    while i + 2 <= len(datos):
                        opcode = datos[i] & 0x0F
                        largo = datos[i + 1] & 0x7F
                        if i + 2 + largo > len(datos):
                            break
                        if opcode == 0xA:
                            recibidos[0] += 1
                        elif opcode == 0x8 and largo >= 2:
                            cierre[0] = (datos[i + 2] << 8) | datos[i + 3]
                        i += 2 + largo
                    resto = datos[i:]
            except OSError:
                pass

        threading.Thread(target=leer, daemon=True).start()
        t0 = time.perf_counter()
        enviados = 0
        try:
            while enviados < PINGS:
                inundador.sendall(bloque)
                enviados += 5000
        except OSError:
            pass
        durante = latencia_req(honesto)
        fin = time.time() + 10
        while time.time() < fin and recibidos[0] < enviados \
                and cierre[0] is None:
            time.sleep(0.05)
        total = time.perf_counter() - t0
        parar.set()
        print(f"REQ honesto antes:   {antes:.2f} ms mediana")
        print(f"REQ honesto durante: {durante:.2f} ms mediana")
        print(f"pings enviados: {enviados}, pongs recibidos: "
              f"{recibidos[0]} en {total:.2f} s "
              f"({recibidos[0] / total:.0f} pongs/s)")
        print(f"cierre del relay al inundador: {cierre[0]}")
        # El honesto sigue vivo tras la inundación.
        despues = latencia_req(honesto)
        print(f"REQ honesto después: {despues:.2f} ms mediana")
    finally:
        proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
