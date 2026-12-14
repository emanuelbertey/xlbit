"""Banco: costo de la pista EOSE `more` (NIP-67) en cada REQ.

Siembra 60.000 eventos kind 1 directo en SQLite (la firma no se
re-verifica al servir) y mide, por WebSocket con un usuario
Python, cuánto tarda un REQ con limit chico en llegar a EOSE.
Si el handler cuenta TODOS los que matchean (COUNT(*) sobre
60.000 filas) solo para decidir la pista `more`, ese conteo se
paga en cada REQ aunque se devuelva 1 evento.

Uso: python3 banco/bench_req_count.py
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
N_EVENTOS = 60000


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
    pub = "ab" * 32
    filas = []
    for i in range(N_EVENTOS):
        eid = hashlib.sha256(f"evento-{i}".encode()).hexdigest()
        filas.append((eid, pub, 1700000000 + i, 1, "[]",
                      f"nota sembrada {i}", "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.commit()
    db.close()


def medir_req(url, filtros, reps=25):
    """Mediana ms REQ->EOSE y pista del último EOSE."""
    ws = WsCliente(url)
    # Sin NODELAY, el CLOSE de una vuelta y el REQ de la siguiente
    # se frenan ~40 ms por Nagle/ACK demorado del cliente y eso
    # tapa el costo del relay que se quiere medir.
    ws.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    tiempos, pista, recibidos = [], None, 0
    for r in range(reps + 3):  # 3 de calentamiento
        t0 = time.perf_counter()
        ws.enviar(["REQ", "bench", *filtros])
        recibidos = 0
        while True:
            m = ws.recibir()
            if m[0] == "EVENT":
                recibidos += 1
            elif m[0] == "EOSE":
                pista = m[2] if len(m) > 2 else None
                break
        if r >= 3:
            tiempos.append((time.perf_counter() - t0) * 1000)
        ws.enviar(["CLOSE", "bench"])
    ws.sock.close()
    return statistics.median(tiempos), pista, recibidos


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_req_count_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N_EVENTOS} eventos kind 1")
        for nombre, filtros in [
            ("REQ kinds[1] limit=1", [{"kinds": [1], "limit": 1}]),
            ("REQ kinds[1] limit=10", [{"kinds": [1], "limit": 10}]),
            ("REQ kinds[1] sin limit (tope 1000)", [{"kinds": [1]}]),
            ("REQ kinds[9999] limit=1 (vacío)", [{"kinds": [9999],
                                                   "limit": 1}]),
            # Solape: el +1 del primer filtro ya viene por el segundo.
            ("REQ solapado limit=1 + ids", None),
        ]:
            if filtros is None:
                continue
            ms, pista, n = medir_req(url, filtros)
            print(f"{nombre}: mediana {ms:.2f} ms, "
                  f"eventos={n}, pista={pista}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        # La base sembrada pesa ~59 MB y /tmp es chico: no dejarla.
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
