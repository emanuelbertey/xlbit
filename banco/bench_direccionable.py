"""Banco: costo de guardar un direccionable con muchos `d`.

Siembra 20.000 artículos kind 30023 del mismo autor, cada uno
con su `d` distinto (un autor prolífico / muchas entradas
30078 de app), y mide por WebSocket la latencia hasta el OK de
artículos nuevos del mismo autor. Si `guardar` carga y parsea
TODOS los eventos autor+kind para buscar el de igual `d`, cada
publicación paga O(total) en el isolate principal; buscando
los candidatos por el índice de `event_tags` (name='d') es
O(candidatos).

Uso: python3 banco/bench_direccionable.py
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
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_SEMBRADOS = 20000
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
    ahora = int(time.time())
    eventos, tags = [], []
    for i in range(N_SEMBRADOS):
        eid = hashlib.sha256(f"articulo-{i}".encode()).hexdigest()
        eventos.append((
            eid, autor, ahora - 100000 + i, 30023,
            json.dumps([["d", f"articulo-{i}"], ["title", f"Artículo {i}"],
                        ["t", "nostr"]]),
            f"# Artículo {i}\n\n" + "texto de relleno. " * 10,
            "ab" * 64, None))
        tags.append((eid, "d", f"articulo-{i}"))
        tags.append((eid, "t", "nostr"))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", eventos)
    db.executemany("INSERT INTO event_tags VALUES (?,?,?)", tags)
    db.commit()
    db.close()


def main():
    claves = Claves()
    ahora = int(time.time())
    eventos = [
        crear_evento(claves, f"# Nuevo {i}\n\ncontenido", kind=30023,
                     tags=[["d", f"nuevo-{i}"], ["title", f"Nuevo {i}"]],
                     creado=ahora + i)
        for i in range(POR_RONDA * RONDAS)]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_direccionable_")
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
        print(f"sembrados: {N_SEMBRADOS} kind 30023 del mismo autor, "
              f"cada uno con su d")
        print(f"EVENT 30023 nuevo (d distinto): mediana "
              f"{statistics.median(tiempos):.2f} ms hasta OK "
              f"(n={len(tiempos)}, min {min(tiempos):.2f}, "
              f"max {max(tiempos):.2f})")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
