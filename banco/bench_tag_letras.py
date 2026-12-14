"""Banco: REQ con DOS letras de tag (#t + #p, #t + #s...).

Una sola letra ya camina el índice (name, value, created_at
DESC, event_id) de event_tags cortando en el LIMIT, con una
rama por valor (bench_tag_comun.py, bench_tag_valores.py),
pero con dos o más letras la condición caía al
`id IN (SELECT ...) AND id IN (SELECT ...)` de
consulta_sql.dart: SQLite materializa TODOS los ids de cada
letra y ordena con TEMP B-TREE antes del LIMIT, aunque una
letra sea rara (#p de una persona: 30 menciones) o la
intersección densa llene el limit con las primeras filas.
La pista auth de NIP-67 pagaba lo mismo en cada REQ sin kinds.
Ahora se maneja desde la letra más rara según un conteo
acotado por el índice (corta en 8.193) y las demás letras se
prueban por PK caminando ya ordenado (JOIN si traen un solo
valor, EXISTS si traen varios).

Siembra 60.000 eventos: #t tema en impares (30.000), #t otro
en pares, #p autor-(i%2000) (30 menciones por autor),
#s comun en todos y #r relay en impares. Mide por WebSocket:
#t+#p vacío, #t+#p con 30, #t+#s denso, #t+#r disjunto
(común-común sin intersección: el peor caso, hay que caminar
una letra entera probando la otra), #t+#p x100 y control #t.
Antes/después (medianas, con el otro reloj corriendo en la
misma VM): vacío 98,2 -> 2,5 ms, con 30 101,0 -> 3,7 ms,
denso 332,7 -> 6,4 ms, disjunto 181,7 -> 45,8 ms,
#p x100 118,4 -> 20,8 ms, #t x2 + #p 205,6 -> 2,9 ms,
control #t 3,5 -> 4,4 ms.

Uso: python3 banco/bench_tag_letras.py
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
        kind = 1 if i % 5 else (6 if i % 10 else 7)
        fecha = 1700000000 + i
        t = [["t", "tema" if i % 2 else "otro"],
             ["p", autor(i % NA)],
             ["s", "comun"]]
        if i % 2:
            t.append(["r", "relay"])
        for nombre, valor in t:
            tags.append((eid, nombre, valor, fecha))
        filas.append((eid, autor(i % NA), fecha, kind,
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
    tmp = tempfile.mkdtemp(prefix="banco_tag_letras_", dir=RAIZ)
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"base sembrada: {N} eventos, #t tema/otro 30.000 c/u, "
              f"#p 30 por autor, #s comun {N}, #r relay 30.000")
        for nombre, filtro in [
            ("REQ #t [tema] limit=50 (control)",
             {"#t": ["tema"], "limit": 50}),
            ("REQ #t [tema] + #p [autor-0] limit=50 (vacío)",
             {"#t": ["tema"], "#p": [autor(0)], "limit": 50}),
            ("REQ #t [otro] + #p [autor-0] limit=50 (30)",
             {"#t": ["otro"], "#p": [autor(0)], "limit": 50}),
            ("REQ #t [tema] + #s [comun] limit=50 (denso)",
             {"#t": ["tema"], "#s": ["comun"], "limit": 50}),
            ("REQ #t [otro] + #r [relay] limit=50 (disjunto)",
             {"#t": ["otro"], "#r": ["relay"], "limit": 50}),
            ("REQ #t [tema] + #p x100 limit=50",
             {"#t": ["tema"], "#p": [autor(i) for i in range(100)],
              "limit": 50}),
            ("REQ #t [tema, otro] + #p [autor-0] limit=50",
             {"#t": ["tema", "otro"], "#p": [autor(0)], "limit": 50}),
        ]:
            ms, n = medir(url, filtro)
            print(f"{nombre}: mediana {ms:.2f} ms, eventos={n}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
