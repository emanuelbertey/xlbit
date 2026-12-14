"""Banco: costo de la allowlist NIP-86 en cada EVENT.

Siembra 50.000 pubkeys en `gestion` (tipo allowpubkey, como un
relay privado grande) y mide, por WebSocket con un usuario
Python autorizado, la latencia hasta el OK de notas kind 1 ya
firmadas. Si el handler carga TODA la allowlist
(`claves('allowpubkey')`) solo para saber si existe alguna, ese
escaneo se paga en cada evento honesto y bloquea el isolate
principal; con una existencia `LIMIT 1` sobre la PK es O(1).

Uso: python3 banco/bench_allowlist.py
"""
import hashlib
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
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_ALLOW = 50000
POR_RONDA = 30  # bajo la ráfaga de 60 del rate limit
RONDAS = 4      # la primera calienta (JIT/pool), no se mide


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


def sembrar(ruta_db, autor):
    db = sqlite3.connect(ruta_db)
    filas = [("allowpubkey",
              hashlib.sha256(f"allow-{i}".encode()).hexdigest(), "")
             for i in range(N_ALLOW)]
    filas.append(("allowpubkey", autor, ""))
    db.executemany("INSERT INTO gestion VALUES (?,?,?)", filas)
    db.commit()
    db.close()


def main():
    claves = Claves()
    eventos = [crear_evento(claves, f"nota allowlist {i}")
               for i in range(POR_RONDA * RONDAS)]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_allowlist_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"), claves.publica)
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        tiempos = []
        for ronda in range(RONDAS):
            ws = WsCliente(url)
            ws.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            for ev in eventos[ronda * POR_RONDA:(ronda + 1) * POR_RONDA]:
                t0 = time.perf_counter()
                ws.enviar(["EVENT", ev])
                m = ws.recibir()
                assert m[0] == "OK" and m[2], m
                if ronda > 0:
                    tiempos.append((time.perf_counter() - t0) * 1000)
            ws.sock.close()
        print(f"allowlist sembrada: {N_ALLOW} pubkeys + autor")
        print(f"EVENT kind 1 autorizado: mediana "
              f"{statistics.median(tiempos):.2f} ms hasta OK "
              f"(n={len(tiempos)}, min {min(tiempos):.2f}, "
              f"max {max(tiempos):.2f})")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
