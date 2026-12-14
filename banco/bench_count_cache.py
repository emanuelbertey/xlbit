"""Banco: costo de repetir el mismo COUNT exacto (NIP-45).

Siembra 200.000 eventos kind 1 directo en SQLite (la firma no se
re-verifica al servir) y mide, por WebSocket con un usuario
Python, cuánto tarda repetir el mismo COUNT amplio. El conteo
exacto escanea el índice entero en cada pedido: a 20 mensajes/s
por conexión y 100 conexiones por IP, repetir el mismo COUNT
(kinds[1], un autor seguido, todo) multiplica ese escaneo en el
hilo principal aunque nada haya cambiado entre pedidos.

Uso: python3 banco/bench_count_cache.py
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
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_EVENTOS = 200000
PUB = "ab" * 32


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
    filas = []
    for i in range(N_EVENTOS):
        eid = hashlib.sha256(f"evento-{i}".encode()).hexdigest()
        filas.append((eid, PUB, 1700000000 + i, 1, "[]",
                      f"nota sembrada {i}", "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.commit()
    db.close()


def medir_count(url, filtros, reps=25):
    """Mediana ms COUNT->respuesta y el conteo devuelto."""
    ws = WsCliente(url)
    tiempos, conteo = [], None
    for r in range(reps + 3):  # 3 de calentamiento
        t0 = time.perf_counter()
        ws.enviar(["COUNT", "bench", *filtros])
        while True:
            m = ws.recibir()
            if m[0] == "COUNT":
                conteo = m[2]["count"]
                break
            if m[0] in ("CLOSED", "NOTICE"):
                raise RuntimeError(f"COUNT rechazado: {m}")
        if r >= 3:
            tiempos.append((time.perf_counter() - t0) * 1000)
    ws.cerrar()
    return statistics.median(tiempos), conteo


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_count_cache_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N_EVENTOS} eventos kind 1")
        for nombre, filtros in [
            ("COUNT kinds[1]", [{"kinds": [1]}]),
            ("COUNT authors[pub]", [{"authors": [PUB]}]),
            ("COUNT {} (todo)", [{}]),
            ("COUNT kinds[9999] (vacío)", [{"kinds": [9999]}]),
        ]:
            ms, n = medir_count(url, filtros)
            print(f"{nombre}: mediana {ms:.2f} ms, count={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        # La base sembrada con FTS pesa ~200 MB: no dejarla en /tmp.
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
