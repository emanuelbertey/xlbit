"""Banco: REQ con tag común + resto del filtro selectivo.

Una letra de tag maneja caminando el índice (name, value,
created_at DESC, event_id) y cortando en el LIMIT
(bench_tag_comun.py), pero el resto del filtro (kinds, authors)
se prueba sobre cada evento del tag: si el tag es común
(30.000) y el resto es vacío o raro (kinds[7] sin eventos con
ese tag, un autor con 30 eventos ninguno con el tag), camina
las 30.000 filas probando el evento por PK antes de devolver
cero. Manejar desde events por el índice de kind/pubkey y
probar el tag por PK sería instantáneo ahí, pero desastroso
en el caso denso (kinds[1] + #t: habría que juntar y ordenar
todas las coincidencias), así que el lado que maneja se elige
midiendo: conteo acotado de cada dimensión del resto (kinds,
authors; ids ya se sabe cuántos son) contra el conteo acotado
de la letra conductora.

Siembra 60.000 kind 1: #t tema en impares (30.000), #t otro en
pares, autor-(i%2000) (30 por autor; autor-0 solo otro,
autor-1 solo tema), #p autor-(i%2000). Mide por WebSocket
controles densos y casos selectivos/vacíos.
Antes/después (medianas): kinds[7] + #t vacío 39,5 -> 0,5 ms,
authors[autor-0] + #t vacío 44,1 -> 1,0, authors[autor-1] +
#t con 30 45,0 -> 2,9, kinds[1] + authors[autor-0] + #t vacío
42,4 -> 0,8, kinds[7] + #t [tema, otro] vacío 77,7 -> 0,5;
controles densos sin regresión (#t 3,6 -> 3,5, kinds[1] + #t
2,9 -> 3,5, authors x100 + #t 7,8 -> 8,4, until viejo
2,5 -> 3,6, con el otro reloj corriendo en la misma VM).

Uso: python3 banco/bench_tag_resto.py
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
        fecha = 1700000000 + i
        t = [["t", "tema" if i % 2 else "otro"], ["p", autor(i % NA)]]
        for nombre, valor in t:
            tags.append((eid, nombre, valor, fecha))
        filas.append((eid, autor(i % NA), fecha, 1,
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
    tmp = tempfile.mkdtemp(prefix="banco_tag_resto_", dir=RAIZ)
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N} kind 1, #t tema/otro 30.000 c/u, "
              f"30 por autor")
        for nombre, filtro in [
            ("REQ #t [tema] limit=50 (control)",
             {"#t": ["tema"], "limit": 50}),
            ("REQ kinds[1] + #t [tema] limit=50 (denso)",
             {"kinds": [1], "#t": ["tema"], "limit": 50}),
            ("REQ kinds[7] + #t [tema] limit=50 (vacío)",
             {"kinds": [7], "#t": ["tema"], "limit": 50}),
            ("REQ kinds[6,7] + #t [tema] limit=50 (vacío)",
             {"kinds": [6, 7], "#t": ["tema"], "limit": 50}),
            ("REQ authors[autor-0] + #t [tema] limit=50 (vacío)",
             {"authors": [autor(0)], "#t": ["tema"], "limit": 50}),
            ("REQ authors[autor-1] + #t [tema] limit=50 (30)",
             {"authors": [autor(1)], "#t": ["tema"], "limit": 50}),
            ("REQ kinds[1] + authors[autor-0] + #t [tema] (vacío)",
             {"kinds": [1], "authors": [autor(0)], "#t": ["tema"],
              "limit": 50}),
            ("REQ authors x100 + #t [tema] limit=50 (denso)",
             {"authors": [autor(i) for i in range(100)],
              "#t": ["tema"], "limit": 50}),
            ("REQ kinds[7] + #t [tema, otro] limit=50 (vacío)",
             {"kinds": [7], "#t": ["tema", "otro"], "limit": 50}),
            ("REQ kinds[7] + #t [tema] + #p [autor-0] (vacío)",
             {"kinds": [7], "#t": ["tema"], "#p": [autor(0)],
              "limit": 50}),
            ("REQ #t [tema] until viejo limit=50 (control)",
             {"#t": ["tema"], "until": 1700001000, "limit": 50}),
        ]:
            ms, n = medir(url, filtro)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
