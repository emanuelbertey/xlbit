"""Banco: REQ por un tag con VARIOS valores (#t [tema, otro]).

El tag único de un solo valor ya camina el índice
(name, value, created_at DESC, event_id) de event_tags cortando
en el LIMIT (bench_tag_comun.py), pero con dos o más valores la
condición caía al `id IN (SELECT ... value IN (?, ?))` de
consulta_sql.dart: SQLite materializa TODOS los ids de todos
los valores y ordena con TEMP B-TREE antes del LIMIT, así que
seguir dos hashtags populares cuesta lineal en sus
coincidencias aunque se pidan 50 — y la pista auth de NIP-67
(hayOcultosPorAuth) pagaba lo mismo en cada REQ sin kinds.
La consulta ordenada ahora es una rama por valor (cada una
camina su rango del índice y corta en limite+1) unidas con
UNION ALL y deduplicadas por id afuera; la pista auth entra
por el kind privado probando el tag por PK, sin materializar.

Siembra 60.000 eventos (30.000 con #t tema, 30.000 con #t otro,
algunos con ambos) y mide por WebSocket: #t x2, #t x2 + kinds,
#t x10 (2 comunes + 8 raros), #t x100 raros y #t x1 de control.
Antes/después (medianas, con el otro reloj corriendo en la
misma VM): #t x2 734,7 -> 3,7 ms, #t x2 + kinds[1] 383,0 ->
2,9 ms, #t x10 825,1 -> 2,8 ms, #t x100 raros 74,7 -> 4,1 ms,
#t x2 until viejo 780,5 -> 2,5 ms, control #t x1 8,4 -> 3,4 ms.

Uso: python3 banco/bench_tag_valores.py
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
    filas, tags = [], []
    for i in range(N):
        eid = hashlib.sha256(f"ev-{i}".encode()).hexdigest()
        kind = 1 if i % 5 else (6 if i % 10 else 7)
        tema = "tema" if i % 2 == 0 else "otro"
        t = [["t", tema]]
        tags.append((eid, "t", tema, 1700000000 + i))
        if i % 1000 == 0:  # algunos con ambos: dedupe entre ramas
            otro = "otro" if tema == "tema" else "tema"
            t.append(["t", otro])
            tags.append((eid, "t", otro, 1700000000 + i))
        filas.append((eid, autor(i % NA), 1700000000 + i, kind,
                      json.dumps(t), f"nota {i} contenido", "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.executemany("INSERT INTO event_tags VALUES (?,?,?,?)", tags)
    db.commit()
    db.execute("ANALYZE")
    db.commit()
    db.close()


def medir(url, filtro, reps=9):
    ws = WsCliente(url)
    tiempos, recibidos = [], 0
    for r in range(reps + 2):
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
        if r >= 2:
            tiempos.append((time.perf_counter() - t0) * 1000)
        ws.enviar(["CLOSE", "bench"])
    ws.sock.close()
    return statistics.median(tiempos), recibidos


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_tag_valores_", dir=RAIZ)
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N} eventos, {N // 2} con #t tema "
              f"y {N // 2} con #t otro")
        for nombre, filtro in [
            ("REQ #t [tema] limit=50 (control)",
             {"#t": ["tema"], "limit": 50}),
            ("REQ #t [tema, otro] limit=50",
             {"#t": ["tema", "otro"], "limit": 50}),
            ("REQ #t [tema, otro] + kinds[1] limit=50",
             {"#t": ["tema", "otro"], "kinds": [1], "limit": 50}),
            ("REQ #t x10 (2 comunes + 8 raros) limit=50",
             {"#t": ["tema", "otro"] + [f"raro{i}" for i in range(8)],
              "limit": 50}),
            ("REQ #t x100 raros limit=50",
             {"#t": [f"raro{i}" for i in range(100)], "limit": 50}),
            ("REQ #t [tema, otro] until viejo limit=50",
             {"#t": ["tema", "otro"], "until": 1700000100, "limit": 50}),
        ]:
            ms, n = medir(url, filtro)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
