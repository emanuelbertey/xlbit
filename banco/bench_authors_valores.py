"""Banco: REQ por VARIOS authors (el feed de seguir gente).

El costo no estaba en la consulta de eventos: el
`pubkey IN (?, ...)` con el índice (pubkey, created_at DESC,
id) ya corta por author en el LIMIT (x100 authors
prolíficos: 0,41 ms de SQL). Estaba en la pista `auth` de
NIP-67 (hayOcultosPorAuth, conteos_sqlite.dart), que corre
en todo REQ anónimo sin kinds: el planificador entraba por
el índice de pubkey y probaba el kind privado en cada
evento de esos authors antes de concluir que no hay
ocultos (~173 ms de SQL con 60.000 eventos de los authors,
sin ni un evento privado). Y con x500 authors la consulta
de eventos también flipaba a escanear idx_events_created
probando el pubkey (58 ms de SQL). Arreglo: INDEXED BY al
índice de kind en la pista (7 búsquedas, 0,02 ms) y al de
pubkey en la consulta de varios authors (2,45 ms a x500).
Ramas UNION ALL por author, como kinds/tags, salían peores
(11,5 ms de SQL a x100): materializan limite+1 por author.

Siembra 120.000 eventos kind 1: 60.000 viejos de 100 prolíficos
authors y 60.000 nuevos de otros 2.000, y mide por WebSocket
authors[1] de control, x2/x10/x100/x500 viejos, x100 con
since nuevo (cero eventos), x100 + kinds[1]/[1,7] y x100 de
los nuevos (denso, control sin regresión).
Antes/después (medianas por WebSocket, con el otro reloj
corriendo en la misma VM): x2 4,42 -> 4,00 ms, x10
5,94 -> 2,80, x100 46,75 -> 4,03, x500 53,19 -> 8,92,
x100 since nuevo 1,68 -> 1,48, x100 until viejo
3,39 -> 3,38, x100 + kinds[1] 3,45 -> 3,41 (la pista no
corre con kinds), denso x100 nuevos 5,90 -> 3,41, control
authors[1] 3,59 -> 3,90.

Uso: python3 banco/bench_authors_valores.py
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
    for i in range(N):  # viejos: 100 authors prolíficos, 600 c/u
        filas.append((hashlib.sha256(f"viejo-{i}".encode()).hexdigest(),
                      autor(i % 100), 1700000000 + i, 1,
                      json.dumps([["t", "tema"]]), f"nota {i} contenido",
                      "cd" * 64, None))
    for i in range(N):  # nuevos: authors 2000..3999, tapan a los viejos
        filas.append((hashlib.sha256(f"nuevo-{i}".encode()).hexdigest(),
                      autor(NA + i % NA), 1700100000 + i, 1,
                      json.dumps([["t", "tema"]]), f"nota nueva {i}",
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
    tmp = tempfile.mkdtemp(prefix="banco_authors_valores_", dir=RAIZ)
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    viejos = [autor(i) for i in range(500)]
    nuevos = [autor(NA + i) for i in range(100)]
    try:
        print(f"base sembrada: {2 * N} eventos kind 1 "
              f"(60.000 viejos de 100 authors prolíficos, 60.000 nuevos de otros 2.000)")
        for nombre, filtro in [
            ("REQ authors[1] limit=50 (control)",
             {"authors": viejos[:1], "limit": 50}),
            ("REQ authors x2 limit=50",
             {"authors": viejos[:2], "limit": 50}),
            ("REQ authors x10 limit=50",
             {"authors": viejos[:10], "limit": 50}),
            ("REQ authors x100 limit=50",
             {"authors": viejos[:100], "limit": 50}),
            ("REQ authors x500 limit=50",
             {"authors": viejos, "limit": 50}),
            ("REQ authors x100 since nuevo limit=50",
             {"authors": viejos[:100], "since": 1700100000, "limit": 50}),
            ("REQ authors x100 until viejo limit=50",
             {"authors": viejos[:100], "until": 1700000100, "limit": 50}),
            ("REQ authors x100 + kinds[1] limit=50",
             {"authors": viejos[:100], "kinds": [1], "limit": 50}),
            ("REQ authors x100 + kinds[1,7] limit=50",
             {"authors": viejos[:100], "kinds": [1, 7], "limit": 50}),
            ("REQ authors x100 nuevos limit=50 (denso, control)",
             {"authors": nuevos, "limit": 50}),
        ]:
            ms, n = medir(url, filtro)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
