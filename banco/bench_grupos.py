"""Banco: costo de los grupos privados/ocultos en cada REQ/COUNT.

Siembra N_GRUPOS grupos NIP-29 privados y ocultos (kind 9007 con
tags private+hidden, como los crea un relay con muchos grupos) y
mide por WebSocket, con un usuario Python anónimo, la latencia de
un REQ kinds[1] limit=1 y de un COUNT kinds[1]. Ninguno pide
grupos, pero `gruposOcultos()` corre en cada REQ/COUNT/NEG-OPEN:
2 SELECT DISTINCT de ids de grupo + recorrer todos los grupos, y
el portón SQL `_portonGrupos` arma un `IN (?, ?, ...)` con un
parámetro por grupo privado y otro por grupo oculto en cada
consulta (con suficientes grupos eso además choca el límite de
variables de SQLite). Un REQ honesto no debería pagar O(grupos).

Uso: python3 banco/bench_grupos.py
"""
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_GRUPOS = 5000
POR_RONDA = 30  # bajo la ráfaga de 60 del rate limit
RONDAS = 4      # la primera calienta (cache de grupos), no se mide


def arrancar(puerto, tmp):
    dart = os.path.expanduser("~/workspace/flutter/bin/dart")
    if not os.path.exists(dart):
        dart = "dart"
    proc = subprocess.Popen(
        [dart, "run", "bin/relay_nostr.dart", str(puerto),
         os.path.join(tmp, "relay.db"), os.path.join(tmp, "identidad.key")],
        cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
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


def sembrar(ruta_db):
    db = sqlite3.connect(ruta_db)
    autor = hashlib.sha256(b"dueno-grupos").hexdigest()
    eventos = []
    tags = []
    for i in range(N_GRUPOS):
        gid = f"grupo-{i}"
        eid = hashlib.sha256(f"9007-{i}".encode()).hexdigest()
        eventos.append((
            eid, autor, 1700000000 + i, 9007,
            json.dumps([["h", gid], ["private"], ["hidden"]]),
            "", "ab" * 64, None))
        tags.append((eid, "h", gid))
    # Una nota kind 1 para que el REQ tenga algo que servir.
    nota = hashlib.sha256(b"nota").hexdigest()
    eventos.append((nota, autor, 1700000000, 1, "[]", "hola",
                    "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", eventos)
    db.executemany("INSERT INTO event_tags VALUES (?,?,?)", tags)
    db.commit()
    db.close()


def medir(url, mensaje, fin):
    tiempos = []
    for ronda in range(RONDAS):
        ws = WsCliente(url)
        ws.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        for _ in range(POR_RONDA):
            t0 = time.perf_counter()
            ws.enviar(mensaje)
            while True:
                m = ws.recibir()
                if m[0] == fin:
                    break
                assert m[0] == "EVENT", m
            if ronda > 0:
                tiempos.append((time.perf_counter() - t0) * 1000)
        ws.sock.close()
    return tiempos


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_grupos_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"grupos sembrados: {N_GRUPOS} privados+ocultos")
        for nombre, mensaje, fin in [
            ("REQ kinds[1] limit=1",
             ["REQ", "bench", {"kinds": [1], "limit": 1}], "EOSE"),
            ("COUNT kinds[1]",
             ["COUNT", "bench", {"kinds": [1]}], "COUNT"),
        ]:
            tiempos = medir(url, mensaje, fin)
            print(f"{nombre}: mediana "
                  f"{statistics.median(tiempos):.2f} ms "
                  f"(n={len(tiempos)}, min {min(tiempos):.2f}, "
                  f"max {max(tiempos):.2f})")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
