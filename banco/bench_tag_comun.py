"""Banco: REQ por un tag común (#t) con limit chico.

La condición de tag iba como `id IN (SELECT event_id FROM
event_tags WHERE name=? AND value IN (?))`: SQLite materializa
TODOS los ids que matchean y ordena con TEMP B-TREE antes del
LIMIT, así que un hashtag popular cuesta lineal en sus
coincidencias aunque se pidan 50. Con `created_at` denormalizado
en event_tags e índice (name, value, created_at DESC, event_id),
la consulta camina el índice ya ordenada y corta en el LIMIT;
el tag raro sigue entrando por el mismo índice.

Siembra 60.000 eventos (30.000 con #t tema, 1 con #e raro) y
mide por WebSocket: #t solo, #t+kinds, #e raro, #t+until viejo
y #t con autor de un solo evento viejo. Antes/después
(medianas, con el otro reloj corriendo tests en la misma VM):
#t solo 324 -> 4,0 ms, #t+kinds[1] 166 -> 2,8 ms, #t+until
viejo 293 -> 2,7 ms, #t+autor raro 78 -> 0,6 ms, #e raro
0,76 -> 0,53 ms. El #t sin kinds pagaba además la pista auth
de NIP-67 materializando los ids del tag; también va por JOIN
entrando por el kind privado (conteos_sqlite.dart).

Uso: python3 banco/bench_tag_comun.py
"""
import hashlib
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N, NA = 60000, 2000


def autor(i):
    return hashlib.sha256(f"autor-{i}".encode()).hexdigest()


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
    import sqlite3
    db = sqlite3.connect(ruta_db)
    columnas = [f[1] for f in db.execute("PRAGMA table_info(event_tags)")]
    con_fecha = "created_at" in columnas
    filas, tags = [], []
    for i in range(N):
        eid = hashlib.sha256(f"ev-{i}".encode()).hexdigest()
        kind = 1 if i % 5 else (6 if i % 10 else 7)
        t = []
        if i % 2 == 0:
            t.append(["t", "tema"])
            tags.append((eid, "t", "tema", 1700000000 + i))
        if i == 12345:
            t.append(["e", "ef" * 32])
            tags.append((eid, "e", "ef" * 32, 1700000000 + i))
        filas.append((eid, autor(i % NA), 1700000000 + i, kind,
                      json.dumps(t), f"nota {i} contenido", "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    if con_fecha:
        db.executemany("INSERT INTO event_tags VALUES (?,?,?,?)", tags)
    else:
        db.executemany("INSERT INTO event_tags VALUES (?,?,?)",
                       [(a, b, c) for a, b, c, _ in tags])
    db.commit()
    db.execute("ANALYZE")
    db.commit()
    db.close()


def medir(url, filtro, reps=13):
    ws = WsCliente(url)
    tiempos, recibidos = [], 0
    for r in range(reps + 3):
        t0 = time.perf_counter()
        ws.enviar(["REQ", "bench", filtro])
        recibidos = 0
        while True:
            m = ws.recibir()
            if m[0] == "EVENT":
                recibidos += 1
            elif m[0] == "EOSE":
                break
            else:
                raise RuntimeError(f"respuesta inesperada: {m}")
        if r >= 3:
            tiempos.append((time.perf_counter() - t0) * 1000)
        ws.enviar(["CLOSE", "bench"])
    ws.sock.close()
    return statistics.median(tiempos), recibidos


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    # En el repo y no en /tmp: el FTS de trigramas de 60.000
    # eventos pasa los 100 MB y /tmp acá es tmpfs de 512 MB.
    tmp = tempfile.mkdtemp(prefix="banco_tag_comun_", dir=RAIZ)
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N} eventos, {N // 2} con #t tema")
        for nombre, filtro in [
            ("REQ #t tema limit=50", {"#t": ["tema"], "limit": 50}),
            ("REQ #t tema + kinds[1] limit=50",
             {"#t": ["tema"], "kinds": [1], "limit": 50}),
            ("REQ #e raro limit=50", {"#e": ["ef" * 32], "limit": 50}),
            ("REQ #t tema + until viejo limit=50",
             {"#t": ["tema"], "until": 1700000100, "limit": 50}),
            ("REQ #t tema + autor raro limit=50",
             {"#t": ["tema"], "authors": [autor(1999)], "limit": 50}),
        ]:
            ms, n = medir(url, filtro)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
