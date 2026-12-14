"""Banco: costo de `search` NIP-50 sobre una base grande.

Siembra 60.000 eventos kind 1 directo en SQLite (la firma no se
re-verifica al servir) y mide por WebSocket, con un usuario
Python por escenario, REQ/COUNT con `search`: un término raro
(6 coincidencias), uno común (las 60.000) y la referencia sin
search. Sin índice de texto, cada search es un escaneo completo
con `lower(content) LIKE` en el hilo principal: bloquea a todos
los demás clientes y el rate limit (20/s por conexión) no lo
acota, porque alcanza una conexión repitiendo el pedido.

Uso: python3 banco/bench_busqueda.py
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
        contenido = f"nota sembrada numero {i} texto comun de relleno"
        if i % 10000 == 0:
            contenido += " quirquincho"
        filas.append((eid, pub, 1700000000 + i, 1, "[]",
                      contenido, "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.commit()
    db.close()


def medir(url, mensaje, reps=12):
    """Mediana ms hasta EOSE/COUNT; conexión nueva por escenario
    para no chocar con el rate limit (ráfaga 60)."""
    ws = WsCliente(url)
    ws.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    tiempos, recibidos = [], 0
    for r in range(reps + 3):  # 3 de calentamiento
        t0 = time.perf_counter()
        ws.enviar(mensaje)
        recibidos = 0
        while True:
            m = ws.recibir()
            if m[0] == "EVENT":
                recibidos += 1
            elif m[0] in ("EOSE", "COUNT"):
                if m[0] == "COUNT":
                    recibidos = m[2]["count"]
                break
        if r >= 3:
            tiempos.append((time.perf_counter() - t0) * 1000)
        if mensaje[0] == "REQ":
            ws.enviar(["CLOSE", mensaje[1]])
    ws.sock.close()
    return statistics.median(tiempos), recibidos


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_busqueda_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N_EVENTOS} eventos kind 1")
        for nombre, mensaje in [
            ("REQ kinds[1] limit=1 (sin search)",
             ["REQ", "bench", {"kinds": [1], "limit": 1}]),
            ("REQ search raro 'quirquincho' limit=10",
             ["REQ", "bench", {"search": "quirquincho", "limit": 10}]),
            ("REQ search inexistente 'zzzqqq' limit=10",
             ["REQ", "bench", {"search": "zzzqqq", "limit": 10}]),
            ("REQ search común 'sembrada' limit=10",
             ["REQ", "bench", {"search": "sembrada", "limit": 10}]),
            ("COUNT search raro 'quirquincho'",
             ["COUNT", "bench", {"search": "quirquincho"}]),
            # Corto común: sin trigramas, era escaneo LIKE +
            # relevancia sobre las 60.000 (~150 ms); corto
            # inexistente cae a la exacta (escaneo sin matches).
            ("REQ search corto común 'de' limit=10",
             ["REQ", "bench", {"search": "de", "limit": 10}]),
            ("REQ search corto inexistente 'zz' limit=10",
             ["REQ", "bench", {"search": "zz", "limit": 10}]),
        ]:
            ms, n = medir(url, mensaje)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        # La base sembrada con índice FTS pesa ~70 MB y /tmp es
        # tmpfs de 512 MB: sin limpieza, pocas corridas lo llenan.
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
