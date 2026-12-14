"""Banco: REQ por VARIOS kinds (kinds [1, 7]).

Con un solo kind la consulta entra por el índice
(kind, created_at DESC, id) y corta en el LIMIT, pero con dos
o más el `kind IN (?, ?)` de consulta_sql.dart deja que el
planificador elija escanear idx_events_created probando el
kind fila por fila (ese índice no lleva kind: cada sonda lee
la fila): si los kinds pedidos son viejos o escasos entre lo
nuevo (un relay lleno de 30023/1059 recientes y el cliente
pide el feed [1, 6]), escanea casi toda la tabla antes de
juntar el limit, aunque cada kind por separado responda en
microsegundos. La consulta ordenada ahora es una rama por
kind (cada una camina su rango del índice y corta en
limite+1) unidas con UNION ALL y deduplicadas por id afuera,
igual que los valores de tag (bench_tag_valores.py).

Siembra 120.000 eventos: 60.000 viejos kind 1/7 y 60.000
nuevos kind 30023, y mide por WebSocket kinds[1] de control,
[1, 7], [1, 7] until viejo, [1, 7] + authors y un [1, 30023]
denso de control (sin regresión cuando lo nuevo sí matchea).
Antes/después (medianas, con el otro reloj corriendo en la
misma VM): [1, 7] 7,66 -> 3,35 ms, [1, 7] until viejo
5,95 -> 2,63 ms, [1, 7] since nuevo 64,92 -> 0,53 ms,
[1, 7] + authors 2,69 -> 1,76 ms, denso [1, 30023]
2,64 -> 2,28 ms, control kinds[1] 3,39 -> 3,39 ms.

Uso: python3 banco/bench_kinds_valores.py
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
    filas = []
    for i in range(N):  # viejos: kind 1 y 7 alternados
        filas.append((hashlib.sha256(f"viejo-{i}".encode()).hexdigest(),
                      autor(i % NA), 1700000000 + i, 1 if i % 2 == 0 else 7,
                      json.dumps([["t", "tema"]]), f"nota {i} contenido",
                      "cd" * 64, None))
    for i in range(N):  # nuevos: otro kind, tapan a los viejos
        filas.append((hashlib.sha256(f"nuevo-{i}".encode()).hexdigest(),
                      autor(i % NA), 1700100000 + i, 30023,
                      json.dumps([["d", f"doc{i}"]]), f"articulo {i}",
                      "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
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
    tmp = tempfile.mkdtemp(prefix="banco_kinds_valores_", dir=RAIZ)
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {2 * N} eventos ({N} viejos kind 1/7, "
              f"{N} nuevos kind 30023)")
        for nombre, filtro in [
            ("REQ kinds[1] limit=50 (control)",
             {"kinds": [1], "limit": 50}),
            ("REQ kinds[1,7] limit=50",
             {"kinds": [1, 7], "limit": 50}),
            ("REQ kinds[1,7] until viejo limit=50",
             {"kinds": [1, 7], "until": 1700000100, "limit": 50}),
            ("REQ kinds[1] since nuevo limit=50 (control)",
             {"kinds": [1], "since": 1700100000, "limit": 50}),
            ("REQ kinds[1,7] since nuevo limit=50",
             {"kinds": [1, 7], "since": 1700100000, "limit": 50}),
            ("REQ kinds[1,7] + authors[1] limit=50",
             {"kinds": [1, 7], "authors": [autor(0)], "limit": 50}),
            ("REQ kinds[1,30023] limit=50 (denso, control)",
             {"kinds": [1, 30023], "limit": 50}),
            ("REQ kinds x10 raros limit=50",
             {"kinds": [1000 + i for i in range(10)], "limit": 50}),
        ]:
            ms, n = medir(url, filtro)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
