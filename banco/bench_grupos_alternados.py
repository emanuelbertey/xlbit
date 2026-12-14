"""Banco: REQ alternando dos conjuntos de grupos ocultos.

Siembra 5.000 grupos NIP-29 privados+ocultos y alterna por WS un
REQ kinds[1] limit=1 anónimo (oculta los 5.000) con el mismo REQ
de un usuario autenticado NIP-42 miembro de 1 solo grupo (oculta
4.999). Los conjuntos difieren en 1 grupo, pero el portón SQL
materializa los ids ocultos en una tabla temporal única: si cada
cambio de conjunto borra y recarga la tabla entera (10.000 filas
entre mensajes+metadatos), dos usuarios reales alternando pagan
esa recarga en cada REQ en el hilo principal, aunque ninguno
pida grupos. También mide cada usuario solo (sin alternar) como
referencia.

Uso: python3 banco/bench_grupos_alternados.py
"""
import hashlib
import json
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
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_GRUPOS = 5000
RONDAS = 4       # la primera calienta caches, no se mide
POR_RONDA = 20   # pares anon/miembro; bajo la ráfaga de 60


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


def sembrar(ruta_db, miembro_pub):
    db = sqlite3.connect(ruta_db)
    autor = hashlib.sha256(b"dueno-grupos").hexdigest()
    eventos = []
    tags = []
    for i in range(N_GRUPOS):
        gid = f"grupo-{i}"
        eid = hashlib.sha256(f"9007-{i}".encode()).hexdigest()
        eventos.append((
            eid, autor, 1700000000 + i, 9007,
            json.dumps([["h", gid], ["private"], ["hidden"]]),
            "", "ab" * 64, None))
        tags.append((eid, "h", gid))
    # El usuario autenticado es miembro solo de grupo-0 (alta 9000).
    alta = hashlib.sha256(b"9000-grupo-0").hexdigest()
    eventos.append((
        alta, autor, 1700000001, 9000,
        json.dumps([["h", "grupo-0"], ["p", miembro_pub]]),
        "", "ab" * 64, None))
    tags += [(alta, "h", "grupo-0"), (alta, "p", miembro_pub)]
    nota = hashlib.sha256(b"nota").hexdigest()
    eventos.append((nota, autor, 1700000000, 1, "[]", "hola",
                    "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", eventos)
    db.executemany("INSERT INTO event_tags VALUES (?,?,?)", tags)
    db.commit()
    db.close()


def req(ws):
    t0 = time.perf_counter()
    ws.enviar(["REQ", "bench", {"kinds": [1], "limit": 1}])
    while True:
        m = ws.recibir()
        if m[0] == "EOSE":
            break
        assert m[0] == "EVENT", m
    return (time.perf_counter() - t0) * 1000


def autenticar(ws, claves):
    ws.enviar(["REQ", "auth", {"kinds": [1059]}])
    desafio = None
    while True:
        m = ws.recibir()
        if m[0] == "AUTH":
            desafio = m[1]
        elif m[0] == "CLOSED":
            break
    ev = crear_evento(claves, "", kind=22242,
                      tags=[["relay", "ws://127.0.0.1"],
                            ["challenge", desafio]])
    ws.enviar(["AUTH", ev])
    ok = ws.recibir()
    assert ok[0] == "OK" and ok[2] is True, ok


def main():
    claves = Claves()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_grupos_alt_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"), claves.publica)
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        print(f"grupos sembrados: {N_GRUPOS} privados+ocultos, "
              "miembro de 1")
        solo = {"anon": [], "miembro": []}
        alt = {"anon": [], "miembro": []}
        for ronda in range(RONDAS):
            anon = WsCliente(url)
            miembro = WsCliente(url)
            for ws in (anon, miembro):
                ws.sock.setsockopt(socket.IPPROTO_TCP,
                                   socket.TCP_NODELAY, 1)
            autenticar(miembro, claves)
            # Cada uno solo: el conjunto oculto no cambia.
            for nombre, ws in (("anon", anon), ("miembro", miembro)):
                for _ in range(POR_RONDA):
                    t = req(ws)
                    if ronda > 0:
                        solo[nombre].append(t)
            # Alternando: el conjunto cambia en cada REQ.
            for _ in range(POR_RONDA):
                for nombre, ws in (("anon", anon),
                                   ("miembro", miembro)):
                    t = req(ws)
                    if ronda > 0:
                        alt[nombre].append(t)
            anon.sock.close()
            miembro.sock.close()
        for nombre in ("anon", "miembro"):
            print(f"{nombre} solo:      mediana "
                  f"{statistics.median(solo[nombre]):.2f} ms "
                  f"(n={len(solo[nombre])})")
            print(f"{nombre} alternando: mediana "
                  f"{statistics.median(alt[nombre]):.2f} ms "
                  f"(n={len(alt[nombre])})")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
