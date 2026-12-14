"""Banco: COUNT (NIP-45) con tag común + resto del filtro raro.

El REQ ya elige lado con restoMasRaroQueTag (bench_tag_resto.py),
pero contar() y registros() (NEG-OPEN) seguían con el `where` de
siempre: `id IN (SELECT event_id FROM event_tags ...)` materializa
los 30.000 ids del tag aunque el resto del filtro (kinds[7] sin
ese tag, un autor con 30 eventos) ya deje el resultado vacío o
chico. El cache de conteos no lo tapa: variar `since` en cada
pedido cambia la clave y el escaneo se repite, a 20 mensajes/s
por conexión en el hilo principal. Ahora, con un solo filtro con
tags y resto más raro que la letra conductora, se maneja desde
events por su índice y cada letra se prueba por PK con EXISTS
(sin duplicar: no hace falta DISTINCT ni GROUP BY).

Siembra 60.000 kind 1: #t tema en impares (30.000), #t otro en
pares, autor-(i%2000) (30 por autor; autor-0 solo otro, autor-1
solo tema), #p autor-(i%2000). Cada repetición varía `since`
(debajo del evento más viejo: mismo resultado, otra clave de
cache) para medir el conteo real y no el cache.
Antes/después (medianas): kinds[7] + #t vacío 70,4 -> 1,3 ms,
authors[autor-0] + #t vacío 33,1 -> 1,6, authors[autor-1] + #t
con 30: 33,8 -> 2,2, kinds[7] + #t [tema, otro] vacío
143,7 -> 1,6, kinds[7] + #t + #p vacío 49,9 -> 2,8; controles
densos sin regresión (#t 77,7 -> 78,0, kinds[1] + #t
77,8 -> 74,5, con el otro reloj corriendo en la misma VM).

Uso: python3 banco/bench_count_tag_resto.py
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
        tema = "tema" if i % 2 else "otro"
        filas.append((eid, autor(i % NA), 1700000000 + i, 1,
                      json.dumps([["t", tema], ["p", autor(i % NA)]]),
                      f"nota {i}", "cd" * 64, None))
        tags.append((eid, "t", tema, 1700000000 + i))
        tags.append((eid, "p", autor(i % NA), 1700000000 + i))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.executemany("INSERT INTO event_tags VALUES (?,?,?,?)", tags)
    db.commit()
    db.execute("ANALYZE")
    db.commit()
    db.close()


def medir(url, filtro, reps=9):
    ws = WsCliente(url)
    tiempos, conteo = [], None
    for r in range(reps + 2):
        f = dict(filtro, since=1600000000 + r)  # otra clave de cache
        t0 = time.perf_counter()
        ws.enviar(["COUNT", "bench", f])
        while True:
            m = ws.recibir()
            if m[0] == "COUNT":
                conteo = m[2]["count"]
                break
            raise RuntimeError(f"respuesta inesperada: {m}")
        if r >= 2:
            tiempos.append((time.perf_counter() - t0) * 1000)
        time.sleep(0.06)  # no chocar con el rate limit de 20/s
    ws.sock.close()
    return statistics.median(tiempos), conteo


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_count_tag_resto_", dir=RAIZ)
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N} kind 1 (#t tema 30.000, #t otro 30.000)")
        for nombre, filtro in [
            ("COUNT kinds[7] + #t tema (vacío)",
             {"kinds": [7], "#t": ["tema"]}),
            ("COUNT authors[autor-0] + #t tema (vacío)",
             {"authors": [autor(0)], "#t": ["tema"]}),
            ("COUNT authors[autor-1] + #t tema (30)",
             {"authors": [autor(1)], "#t": ["tema"]}),
            ("COUNT kinds[7] + #t [tema, otro] (vacío)",
             {"kinds": [7], "#t": ["tema", "otro"]}),
            ("COUNT kinds[7] + #t tema + #p autor-1 (vacío)",
             {"kinds": [7], "#t": ["tema"], "#p": [autor(1)]}),
            ("COUNT #t tema (denso, control)",
             {"#t": ["tema"]}),
            ("COUNT kinds[1] + #t tema (denso, control)",
             {"kinds": [1], "#t": ["tema"]}),
        ]:
            ms, n = medir(url, filtro)
            print(f"{nombre}: mediana {ms:.2f} ms, count={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
