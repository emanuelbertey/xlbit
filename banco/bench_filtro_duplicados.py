"""Banco: valores duplicados en un filtro REQ.

El tope de valores por filtro es 1.000 (limites.dart), pero nada
impide que sean 1.000 copias del mismo valor: ids/authors se
traducen a 1.000 rangos OR con 2.000 parámetros, kinds/#t a un
IN de 1.000 marcas y un `search` de 256 caracteres puede repetir
el mismo término ~50 veces (un LIKE + un término FTS por copia).
Semánticamente es el filtro de un solo valor; el costo en el
hilo principal no debería multiplicarse.

Siembra 20.000 kind 1 directo en SQLite y mide REQ->EOSE por
WebSocket con un usuario Python, filtro simple contra el mismo
filtro con el valor repetido hasta el tope.

Uso: python3 banco/bench_filtro_duplicados.py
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
N_EVENTOS = 20000
PUB = "ab" * 32
ID0 = hashlib.sha256(b"evento-0").hexdigest()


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
    filas, tags = [], []
    for i in range(N_EVENTOS):
        eid = hashlib.sha256(f"evento-{i}".encode()).hexdigest()
        filas.append((eid, PUB, 1700000000 + i, 1, '[["t","tema"]]',
                      f"nota sembrada {i}", "cd" * 64, None))
        tags.append((eid, "t", "tema"))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.executemany("INSERT INTO event_tags VALUES (?,?,?)", tags)
    db.commit()
    db.close()


def medir_req(url, filtro, reps=15):
    """Mediana ms REQ->EOSE y eventos recibidos (conexión nueva:
    REQ+CLOSE por vuelta no pasa la ráfaga de 60 mensajes)."""
    ws = WsCliente(url)
    ws.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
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
    tmp = tempfile.mkdtemp(prefix="banco_filtro_dup_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N_EVENTOS} eventos kind 1 con #t tema")
        escenarios = [
            ("ids x1", {"ids": [ID0]}),
            ("ids x1000 duplicado", {"ids": [ID0] * 1000}),
            ("ids x1000 distintos limit=1",
             {"ids": [hashlib.sha256(f"evento-{i}".encode()).hexdigest()
                      for i in range(1000)], "limit": 1}),
            ("authors x1000 distintos limit=1",
             {"authors": [hashlib.sha256(f"autor-{i}".encode()).hexdigest()
                          for i in range(999)] + [PUB], "limit": 1}),
            ("authors x1 limit=1", {"authors": [PUB], "limit": 1}),
            ("authors x1000 duplicado limit=1",
             {"authors": [PUB] * 999 + [], "kinds": [1], "limit": 1}),
            ("kinds x1 limit=1", {"kinds": [1], "limit": 1}),
            ("kinds x1000 duplicado limit=1",
             {"kinds": [1] * 1000, "limit": 1}),
            ("#t x1 limit=1", {"#t": ["tema"], "limit": 1}),
            ("#t x1000 duplicado limit=1",
             {"#t": ["tema"] * 1000, "limit": 1}),
            ("search x1 limit=1", {"search": "nota", "limit": 1}),
            ("search x51 duplicado limit=1",
             {"search": " ".join(["nota"] * 51), "limit": 1}),
        ]
        for nombre, filtro in escenarios:
            ms, n = medir_req(url, filtro)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
