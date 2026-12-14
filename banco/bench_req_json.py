"""Banco: costo de servir un REQ grande (limit=1000).

Siembra 60.000 eventos kind 1 con tags y contenido realista
directo en SQLite (la firma no se re-verifica al servir) y mide,
por WebSocket con un usuario Python, cuánto tarda un REQ
kinds[1] limit=1000 en llegar a EOSE. El camino de servir pasa
por fila: SELECT *, jsonDecode(tags) + Evento + aJson +
jsonEncode en el isolate principal; armar el JSON del evento en
SQLite (json_object + json(tags)) evita ese parseo/re-codificado
por evento. El cliente Python parsea igual antes y después, así
que el delta es costo del relay.

Uso: python3 banco/bench_req_json.py
"""
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_req_count import arrancar  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

N_EVENTOS = 60000


def sembrar(ruta_db):
    db = sqlite3.connect(ruta_db)
    pub = "ab" * 32
    tags = json.dumps([["t", "tema"], ["p", pub],
                       ["e", "ef" * 32, "", "root"]])
    filas = []
    for i in range(N_EVENTOS):
        eid = hashlib.sha256(f"evento-{i}".encode()).hexdigest()
        contenido = (f"nota sembrada {i} con texto de relleno para "
                     "parecerse a una nota real de un cliente nostr, "
                     "con algo de largo y palabras comunes del idioma")
        filas.append((eid, pub, 1700000000 + i, 1, tags,
                      contenido, "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.commit()
    db.close()


def medir_req(url, filtros, reps=15):
    ws = WsCliente(url)
    ws.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    tiempos, recibidos = [], 0
    for r in range(reps + 3):  # 3 de calentamiento
        t0 = time.perf_counter()
        ws.enviar(["REQ", "bench", *filtros])
        recibidos = 0
        while True:
            m = ws.recibir()
            if m[0] == "EVENT":
                recibidos += 1
            elif m[0] == "EOSE":
                break
        if r >= 3:
            tiempos.append((time.perf_counter() - t0) * 1000)
        ws.enviar(["CLOSE", "bench"])
    ws.sock.close()
    return statistics.median(tiempos), recibidos


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_req_json_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N_EVENTOS} eventos kind 1 con tags")
        for nombre, filtros in [
            ("REQ kinds[1] limit=1000", [{"kinds": [1], "limit": 1000}]),
            ("REQ kinds[1] limit=100", [{"kinds": [1], "limit": 100}]),
            ("REQ kinds[1] limit=1", [{"kinds": [1], "limit": 1}]),
        ]:
            ms, n = medir_req(url, filtros)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
