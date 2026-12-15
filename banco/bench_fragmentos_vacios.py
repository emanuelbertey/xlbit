"""Flood de fragmentos WS vacíos contra ndart.

El tope de mensaje ensamblado de conexion_ws.dart cuenta
bytes: un frame de texto sin FIN seguido de continuaciones
vacías (0 bytes de payload) nunca completa el mensaje, así
que no pasa por el rate limit por mensaje de Sesion ni suma
bytes contra el tope. Cada fragmento igual se parsea en el
hilo principal (cabecera, desenmascarado, BytesBuilder), así
que una conexión puede obligar a procesar millones de frames
de 6 bytes sin corte, compitiendo con los honestos. Es el
mismo hueco que el flood de ping (bench_ping_ws.py) pero por
la vía de datos.

Mide: fragmentos que el relay acepta sin cerrar, y mediana
de un REQ honesto durante la inundación.
Levanta el relay desde ~/workspace/ndart (bin/ndart.dart).
Uso: python3 banco/bench_fragmentos_vacios.py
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
FRAGMENTOS = 10_000_000


def rss_mb(pid):
    """RSS del relay y sus hijos, en MiB (Linux /proc)."""
    total = 0
    for nombre in os.listdir("/proc"):
        if not nombre.isdigit():
            continue
        try:
            with open(f"/proc/{nombre}/status") as f:
                estado = f.read()
        except OSError:
            continue
        ppid = rss = None
        for linea in estado.splitlines():
            if linea.startswith("PPid:"):
                ppid = int(linea.split()[1])
            elif linea.startswith("VmRSS:"):
                rss = int(linea.split()[1])
        if rss and (int(nombre) == pid or ppid == pid):
            total += rss
    return total / 1024


def arrancar():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="bench_frag_vacios_")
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


# Texto sin FIN vacío y continuación sin FIN vacía, enmascarados.
MASCARA = b"\x01\x02\x03\x04"
INICIO = bytes([0x01, 0x80]) + MASCARA
CONTINUACION = bytes([0x00, 0x80]) + MASCARA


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
        rss_antes = rss_mb(proc.pid)

        inundador = handshake(puerto)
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
                        if opcode == 0x8 and largo >= 2:
                            cierre[0] = (datos[i + 2] << 8) | datos[i + 3]
                        i += 2 + largo
                    resto = datos[i:]
            except OSError:
                pass

        threading.Thread(target=leer, daemon=True).start()
        bloque = CONTINUACION * 50_000
        enviados = [0]
        error_envio = [None]

        def inundar():
            try:
                inundador.sendall(INICIO)
                while enviados[0] < FRAGMENTOS:
                    inundador.sendall(bloque)
                    enviados[0] += 50_000
            except OSError as e:
                error_envio[0] = e

        t0 = time.perf_counter()
        hilo = threading.Thread(target=inundar, daemon=True)
        hilo.start()
        # REQ honesto mientras el flood está en curso.
        time.sleep(0.3)
        durante = latencia_req(honesto)
        hilo.join(timeout=30)
        total = time.perf_counter() - t0
        # Dar tiempo a que llegue un eventual cierre.
        fin = time.time() + 3
        while time.time() < fin and cierre[0] is None \
                and error_envio[0] is None:
            time.sleep(0.05)
        parar.set()
        print(f"REQ honesto antes:   {antes:.2f} ms mediana")
        print(f"REQ honesto durante: {durante:.2f} ms mediana")
        print(f"fragmentos enviados: {enviados[0]} en {total:.2f} s")
        print(f"cierre del relay al inundador: {cierre[0]} "
              f"(error de envío: {error_envio[0]})")
        despues = latencia_req(honesto)
        print(f"REQ honesto después: {despues:.2f} ms mediana")
        print(f"RSS relay: {rss_antes:.0f} -> {rss_mb(proc.pid):.0f} MiB")
    finally:
        proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
