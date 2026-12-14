"""Publicación propia NIP-65/66 (auto_push) contra semillas falsas.

Tres abusos de una semilla (relay semilla lento o roto, no un
cliente): OK demorado, cierre WS que nunca responde y frame de
texto gigante antes del OK. Mide, desde el lado semilla:

A) 4 semillas con OK a los 2 s: cuándo recibe la última sus
   EVENT (secuencial: espera a las anteriores; en paralelo: ya).
B) semilla que OKea pero nunca responde el close + una normal,
   intervalo 5 s: si la segunda ronda llega a la normal (un
   close sin timeout deja _publicando trabado para siempre).
C) semilla que manda un frame de 32 MB antes de los OK: RSS del
   relay antes/después (jsonDecode sin tope lo materializa).

Uso: python3 banco/bench_publicacion.py
"""
import base64
import hashlib
import json
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay_local import arrancar_relay  # noqa: E402

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _frame(opcode, datos):
    cab = bytes([0x80 | opcode])
    n = len(datos)
    if n < 126:
        cab += bytes([n])
    elif n < 65536:
        cab += b"\x7e" + struct.pack(">H", n)
    else:
        cab += b"\x7f" + struct.pack(">Q", n)
    return cab + datos


class Semilla:
    """Servidor WS falso: anota EVENT recibidos y responde OK."""

    def __init__(self, demora_ok=0.0, colgar_cierre=False, gigante=0):
        self.demora_ok = demora_ok
        self.colgar_cierre = colgar_cierre
        self.gigante = gigante
        self.eventos = []          # (t, kind)
        self.cierres = []          # t en que llegó el close
        self._srv = socket.socket()
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(8)
        self.url = f"ws://127.0.0.1:{self._srv.getsockname()[1]}"
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while True:
            try:
                conn, _ = self._srv.accept()
            except OSError:
                return
            threading.Thread(target=self._atender, args=(conn,),
                             daemon=True).start()

    def _atender(self, conn):
        buf = b""
        try:
            while b"\r\n\r\n" not in buf:
                datos = conn.recv(65536)
                if not datos:
                    return
                buf += datos
            cabeza, buf = buf.split(b"\r\n\r\n", 1)
            clave = [l.split(b":", 1)[1].strip() for l in cabeza.split(b"\r\n")
                     if l.lower().startswith(b"sec-websocket-key")][0]
            acepta = base64.b64encode(
                hashlib.sha1(clave + GUID.encode()).digest())
            conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\n"
                         b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                         b"Sec-WebSocket-Accept: " + acepta + b"\r\n\r\n")
            if self.gigante:
                conn.sendall(_frame(1, b'["OK","' + b"x" * self.gigante + b'",true,""]'))
            ids = []
            while True:
                while len(buf) < 2:
                    datos = conn.recv(65536)
                    if not datos:
                        return
                    buf += datos
                opcode = buf[0] & 0x0F
                enmascarado = buf[1] & 0x80
                n = buf[1] & 0x7F
                pos = 2
                if n == 126:
                    while len(buf) < pos + 2:
                        buf += conn.recv(65536)
                    n = struct.unpack(">H", buf[pos:pos + 2])[0]
                    pos += 2
                elif n == 127:
                    while len(buf) < pos + 8:
                        buf += conn.recv(65536)
                    n = struct.unpack(">Q", buf[pos:pos + 8])[0]
                    pos += 8
                mascara = b""
                if enmascarado:
                    while len(buf) < pos + 4:
                        buf += conn.recv(65536)
                    mascara = buf[pos:pos + 4]
                    pos += 4
                while len(buf) < pos + n:
                    datos = conn.recv(65536)
                    if not datos:
                        return
                    buf += datos
                carga = bytearray(buf[pos:pos + n])
                buf = buf[pos + n:]
                if enmascarado:
                    for i in range(n):
                        carga[i] ^= mascara[i % 4]
                if opcode == 8:  # close
                    self.cierres.append(time.time())
                    if self.colgar_cierre:
                        time.sleep(60)  # nunca responde el close
                        return
                    conn.sendall(_frame(8, b""))
                    return
                if opcode == 9:  # ping -> pong
                    conn.sendall(_frame(0xA, bytes(carga)))
                    continue
                if opcode != 1:
                    continue
                mensaje = json.loads(bytes(carga))
                if mensaje[0] == "EVENT":
                    self.eventos.append((time.time(), mensaje[1]["kind"]))
                    ids.append(mensaje[1]["id"])
                    if len(ids) == 3:
                        if self.demora_ok:
                            time.sleep(self.demora_ok)
                        for i in ids:
                            conn.sendall(_frame(
                                1, json.dumps(["OK", i, True, ""]).encode()))
                        ids = []
        except OSError:
            return
        finally:
            try:
                conn.close()
            except OSError:
                pass


def _arrancar(semillas, intervalo=3600):
    return arrancar_relay({
        "RELAY_AUTO_PUSH": "true",
        "RELAY_URL": "ws://ejemplo.com",
        "RELAY_PUBLICACION_RELAYS": ",".join(s.url for s in semillas),
        "RELAY_PUBLICACION_INTERVALO": str(intervalo),
    })


def _esperar(condicion, tope):
    fin = time.time() + tope
    while time.time() < fin:
        if condicion():
            return True
        time.sleep(0.05)
    return condicion()


def _rss_kb(pid):
    # RSS del árbol: `dart run` lanza el VM como hijo.
    total = 0
    for nombre in os.listdir("/proc"):
        if not nombre.isdigit():
            continue
        try:
            with open(f"/proc/{nombre}/status") as f:
                estado = f.read()
        except OSError:
            continue
        ppid = int([l for l in estado.splitlines()
                    if l.startswith("PPid")][0].split()[1])
        if int(nombre) == pid or ppid == pid:
            total += int([l for l in estado.splitlines()
                          if l.startswith("VmRSS")][0].split()[1])
    return total


def escenario_a():
    semillas = [Semilla(demora_ok=2.0) for _ in range(4)]
    t0 = time.time()
    proc, _ = _arrancar(semillas)
    try:
        ok = _esperar(lambda: all(len(s.eventos) >= 3 for s in semillas), 30)
        primera = min(s.eventos[0][0] for s in semillas if s.eventos)
        ultima = max(s.eventos[0][0] for s in semillas if s.eventos)
        print(f"A) 4 semillas OK+2s: todas recibieron={ok} "
              f"primera a {primera - t0:.2f}s, última a {ultima - t0:.2f}s "
              f"(desfase {ultima - primera:.2f}s)")
    finally:
        proc.kill()


def escenario_b():
    colgada = Semilla(colgar_cierre=True)
    normal = Semilla()
    proc, _ = _arrancar([colgada, normal], intervalo=5)
    try:
        # Segunda ronda en la normal = 6 EVENT (2 rondas x 3).
        ok = _esperar(lambda: len(normal.eventos) >= 6, 25)
        print(f"B) semilla colgada en close + normal, intervalo 5s: "
              f"segunda ronda llegó={ok} "
              f"(normal recibió {len(normal.eventos)} EVENT, "
              f"colgada {len(colgada.eventos)})")
    finally:
        proc.kill()


def escenario_c():
    gigante = Semilla(gigante=32 * 1024 * 1024)
    proc, _ = _arrancar([gigante])
    try:
        # RSS del hijo dart (el proceso lanzado es `dart run`).
        time.sleep(1)
        antes = _rss_kb(proc.pid)
        ok = _esperar(lambda: len(gigante.eventos) >= 3, 30)
        time.sleep(1)
        despues = _rss_kb(proc.pid)
        print(f"C) frame gigante 32MB antes del OK: publicó={ok} "
              f"RSS {antes // 1024}->{despues // 1024} MB")
    finally:
        proc.kill()


if __name__ == "__main__":
    escenario_a()
    escenario_b()
    escenario_c()
