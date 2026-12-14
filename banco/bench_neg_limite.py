"""Banco: NEG-OPEN sobre un set mayor que el tope (50.000).

Siembra 400.000 eventos kind 1 directo en SQLite, levanta el
relay sobre esa base y mide cuánto tarda cada NEG-OPEN en
responder NEG-ERR blocked. Si el relay carga todas las filas
antes de chequear el tope, cada intento paga el set entero;
con LIMIT tope+1 paga solo el tope.
"""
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
from negentropy_proto import Negentropy  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 400_000
INTENTOS = 10


def sembrar(ruta):
    db = sqlite3.connect(ruta)
    db.executescript("""
        CREATE TABLE events (
          id TEXT PRIMARY KEY, pubkey TEXT NOT NULL,
          created_at INTEGER NOT NULL, kind INTEGER NOT NULL,
          tags TEXT NOT NULL, content TEXT NOT NULL,
          sig TEXT NOT NULL, expiration INTEGER);
        CREATE INDEX idx_events_pubkey_created
          ON events(pubkey, created_at DESC, id ASC);
        CREATE INDEX idx_events_kind_created
          ON events(kind, created_at DESC, id ASC);
        CREATE INDEX idx_events_created
          ON events(created_at DESC, id ASC);
        CREATE INDEX idx_events_expiration ON events(expiration);
        CREATE TABLE event_tags (
          event_id TEXT NOT NULL, name TEXT NOT NULL,
          value TEXT NOT NULL, PRIMARY KEY (event_id, name, value));
        CREATE INDEX idx_event_tags_name_value
          ON event_tags(name, value, event_id);
        PRAGMA user_version = 2;
    """)
    pk = "a" * 64
    sig = "b" * 128
    db.executemany(
        "INSERT INTO events VALUES (?,?,?,?,?,?,?,NULL)",
        [(f"{i:064x}", pk, 1_700_000_000 + i, 1, "[]", "x", sig)
         for i in range(N)])
    db.commit()
    db.close()


def main():
    tmp = tempfile.mkdtemp(prefix="banco_neg_")
    proc = None
    try:
        ruta = os.path.join(tmp, "relay.db")
        t0 = time.perf_counter()
        sembrar(ruta)
        print(f"sembrados {N} eventos en {time.perf_counter()-t0:.1f} s")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            puerto = s.getsockname()[1]
        dart = os.path.expanduser("~/workspace/flutter/bin/dart")
        if not os.path.exists(dart):
            dart = "dart"
        proc = subprocess.Popen(
            [dart, "run", "bin/relay_nostr.dart", str(puerto), ruta,
             os.path.join(tmp, "identidad.key")],
            cwd=RAIZ, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        url = f"ws://127.0.0.1:{puerto}"
        fin = time.time() + 60
        while True:
            try:
                ws = WsCliente(url)
                break
            except OSError:
                if time.time() > fin or proc.poll() is not None:
                    raise RuntimeError("relay no levantó")
                time.sleep(0.2)
        mensaje = Negentropy([]).initiate().hex()
        tiempos = []
        for i in range(INTENTOS):
            t0 = time.perf_counter()
            ws.enviar(["NEG-OPEN", f"s{i}", {"kinds": [1]}, mensaje])
            m = ws.recibir()
            tiempos.append((time.perf_counter() - t0) * 1000)
            assert m[0] == "NEG-ERR" and m[2].startswith("blocked:"), m
            assert m[3] == 50000, m
        print(f"NEG-OPEN bloqueado x{INTENTOS}: "
              f"mediana {statistics.median(tiempos):.1f} ms, "
              f"min {min(tiempos):.1f}, max {max(tiempos):.1f}")
        ws.cerrar()
    finally:
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
