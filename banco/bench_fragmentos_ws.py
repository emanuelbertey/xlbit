"""Mensaje WS gigante fragmentado (o frame único enorme) contra ndart.

El tope maxMensaje se chequea sobre el mensaje ya ensamblado, y
dart:io ensambla sin límite: un cliente crudo manda frames de
continuación sin FIN (o un frame con largo declarado gigante) y
el relay acumula todo en memoria antes de poder rechazarlo; el
rate limit no aplica porque nunca llega un mensaje completo.

Mide: RSS del relay tras 30 MiB fragmentados sin FIN, si llega
cierre 1009, y latencia de un GET NIP-11 honesto en el medio.
Levanta el relay desde ~/workspace/ndart (bin/ndart.dart).
"""
import base64
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time

NDART = os.path.expanduser("~/workspace/ndart")
DART = os.path.expanduser("~/workspace/flutter/bin/dart")


def arrancar():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="bench_fragmentos_")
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


def rss_mib(pid):
    with open(f"/proc/{pid}/status") as f:
        for linea in f:
            if linea.startswith("VmRSS"):
                return int(linea.split()[1]) // 1024
    return -1


def handshake(puerto):
    ws = socket.create_connection(("127.0.0.1", puerto), timeout=5)
    clave = base64.b64encode(os.urandom(16)).decode()
    ws.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{puerto}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {clave}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n").encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        trozo = ws.recv(4096)
        if not trozo:
            raise RuntimeError(f"handshake cortado: {resp!r}")
        resp += trozo
    assert b" 101 " in resp.split(b"\r\n")[0], resp[:200]
    return ws


def frame(fin, opcode, datos):
    mascara = os.urandom(4)
    n = len(datos)
    cab = bytes([(0x80 if fin else 0) | opcode])
    if n < 126:
        cab += bytes([0x80 | n])
    elif n <= 0xFFFF:
        cab += bytes([0x80 | 126]) + struct.pack(">H", n)
    else:
        cab += bytes([0x80 | 127]) + struct.pack(">Q", n)
    enmascarado = bytes(b ^ mascara[i % 4] for i, b in enumerate(datos))
    return cab + mascara + enmascarado


def leer_cierre(ws, timeout=3.0):
    """Código del frame close que mande el relay, o None."""
    ws.settimeout(timeout)
    datos = b""
    try:
        while len(datos) < 4:
            trozo = ws.recv(4096)
            if not trozo:
                break
            datos += trozo
    except (socket.timeout, ConnectionResetError):
        pass
    if len(datos) >= 4 and (datos[0] & 0x0F) == 8:
        return struct.unpack(">H", datos[2:4])[0]
    return None


def main():
    proc, puerto, tmp = arrancar()
    try:
        time.sleep(1)
        base = rss_mib(proc.pid)
        print(f"RSS base {base} MiB")

        # 30 MiB en frames de 64 KiB sin FIN.
        ws = handshake(puerto)
        trozo = b"a" * 65536
        t0 = time.time()
        enviados = 0
        corte = None
        try:
            ws.sendall(frame(False, 1, trozo))
            enviados += len(trozo)
            for _ in range(479):
                ws.sendall(frame(False, 0, trozo))
                enviados += len(trozo)
        except (BrokenPipeError, ConnectionResetError):
            corte = enviados
        cierre = leer_cierre(ws)
        time.sleep(0.5)
        print(f"fragmentado sin FIN: enviados {enviados / 1048576:.1f} MiB "
              f"en {time.time() - t0:.1f} s, corte en "
              f"{(corte or 0) / 1048576:.1f} MiB, close={cierre}, "
              f"RSS {rss_mib(proc.pid)} MiB (base {base})")
        ws.close()

        # Un solo frame con largo declarado de 1 GiB, goteando.
        ws = handshake(puerto)
        mascara = os.urandom(4)
        cab = bytes([0x81, 0xFF]) + struct.pack(">Q", 1 << 30) + mascara
        try:
            ws.sendall(cab + b"b" * 65536)
        except (BrokenPipeError, ConnectionResetError):
            pass
        cierre = leer_cierre(ws)
        print(f"frame declarado 1 GiB: close={cierre}, "
              f"RSS {rss_mib(proc.pid)} MiB")
        ws.close()

        # Honesto en el medio: GET NIP-11.
        t0 = time.time()
        with socket.create_connection(("127.0.0.1", puerto), timeout=5) as h:
            h.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n"
                      b"Accept: application/nostr+json\r\n"
                      b"Connection: close\r\n\r\n")
            datos = h.recv(65536)
        print(f"GET honesto {len(datos)} bytes en "
              f"{(time.time() - t0) * 1000:.0f} ms, "
              f"relay vivo={proc.poll() is None}")
    finally:
        proc.kill()
        proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
