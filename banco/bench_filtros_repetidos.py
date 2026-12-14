"""Banco: el mismo filtro repetido en un REQ/COUNT.

El tope es 10 filtros por REQ (limites.dart), pero nada impide
que sean 10 copias del mismo: cada copia paga su SELECT con su
limit en consultas_sqlite.dart (y en COUNT, un OR de 10
condiciones idénticas), y la suscripción retiene las 10 copias
para la difusión en vivo. Semánticamente es un solo filtro.

Siembra 20.000 kind 1 directo en SQLite y mide por WebSocket
con un usuario Python: 1 filtro contra el mismo filtro x10,
con un search corto (2 caracteres, sin FTS: escanea contenido),
con kinds limit=1000 (1.001 filas por SELECT) y en COUNT
(since distinto por repetición para no medir el cache).

Uso: python3 banco/bench_filtros_repetidos.py
"""
import hashlib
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
N_EVENTOS = 20000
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
    import sqlite3
    db = sqlite3.connect(ruta_db)
    filas = []
    for i in range(N_EVENTOS):
        eid = hashlib.sha256(f"evento-{i}".encode()).hexdigest()
        filas.append((eid, PUB, 1700000000 + i, 1, '[["t","tema"]]',
                      f"nota sembrada {i} zz", "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.commit()
    db.close()


def medir_req(url, filtros, reps=15):
    ws = WsCliente(url)
    ws.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    tiempos, recibidos = [], 0
    for r in range(reps + 3):
        t0 = time.perf_counter()
        ws.enviar(["REQ", "bench"] + filtros)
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


def medir_count(url, copias, reps=15):
    ws = WsCliente(url)
    ws.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    tiempos, conteo = [], 0
    for r in range(reps + 3):
        # since distinto por repetición: sin esto el segundo
        # escenario mediría el cache de conteos, no el COUNT.
        filtro = {"kinds": [1], "since": 1600000000 + r}
        t0 = time.perf_counter()
        ws.enviar(["COUNT", "bench"] + [dict(filtro) for _ in range(copias)])
        m = ws.recibir()
        if m[0] != "COUNT":
            raise RuntimeError(f"respuesta inesperada: {m}")
        conteo = m[2]["count"]
        if r >= 3:
            tiempos.append((time.perf_counter() - t0) * 1000)
    ws.sock.close()
    return statistics.median(tiempos), conteo


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_filtros_rep_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N_EVENTOS} eventos kind 1")
        busqueda = {"search": "zz", "limit": 1}
        kinds = {"kinds": [1], "limit": 1000}
        for nombre, filtros in [
            ("REQ search zz limit=1, 1 filtro", [busqueda]),
            ("REQ search zz limit=1, 10 copias", [dict(busqueda)] * 10),
            ("REQ kinds[1] limit=1000, 1 filtro", [kinds]),
            ("REQ kinds[1] limit=1000, 10 copias", [dict(kinds)] * 10),
        ]:
            ms, n = medir_req(url, filtros)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
        for copias in (1, 10):
            ms, n = medir_count(url, copias)
            print(f"COUNT kinds[1], {copias} filtro(s): "
                  f"mediana {ms:.2f} ms, count={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
