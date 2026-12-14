"""Banco: costo de un NEG-MSG IdList sobre el rango entero.

Siembra 50.000 eventos kind 1, abre una sesión Negentropy y manda
un IdList con UN id ajeno y bound infinito: el rango cubre los
50.000 registros propios. La primera respuesta es el IdList propio
entero (grande, se reporta aparte); las repeticiones del mismo
mensaje responden Skip (ese rango ya se envió), pero igual hay que
calcular have/need contra los 50.000 propios en el hilo principal,
repetible 20 veces/s por conexión. Intercala un REQ honesto
limit=1 de otra conexión. Reporta medianas.

Uso: python3 banco/bench_neg_idlist.py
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
from negentropy_proto import Negentropy, codificar_varint  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 50_000
REPETICIONES = 15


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
        [(hashlib.sha256(f"id-{i}".encode()).hexdigest(), pk,
          1_700_000_000 + i, 1, "[]", "x", sig)
         for i in range(N)])
    db.commit()
    db.close()


def main():
    tmp = tempfile.mkdtemp(prefix="banco_neg_idlist_")
    proc = None
    try:
        ruta = os.path.join(tmp, "relay.db")
        sembrar(ruta)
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
        honesto = WsCliente(url)
        ws.enviar(["NEG-OPEN", "sync", {"kinds": [1]},
                   Negentropy([]).initiate().hex()])
        assert ws.recibir()[0] == "NEG-MSG"

        # Un solo rango hasta infinito, modo IdList, un id ajeno.
        idlist = (bytes([0x61]) + codificar_varint(0)
                  + codificar_varint(0) + codificar_varint(2)
                  + codificar_varint(1) + b"\xaa" * 32).hex()
        t0 = time.perf_counter()
        ws.enviar(["NEG-MSG", "sync", idlist])
        m = ws.recibir()
        primera = (time.perf_counter() - t0) * 1000
        assert m[0] == "NEG-MSG", m[0]
        print(f"primera respuesta IdList propio: {primera:.1f} ms, "
              f"{len(m[2])} caracteres hex")

        reps, reqs = [], []
        for i in range(REPETICIONES):
            t0 = time.perf_counter()
            ws.enviar(["NEG-MSG", "sync", idlist])
            m = ws.recibir()
            reps.append((time.perf_counter() - t0) * 1000)
            assert m[0] == "NEG-MSG", m
            t0 = time.perf_counter()
            honesto.enviar(["REQ", f"r{i}", {"kinds": [1], "limit": 1}])
            while honesto.recibir()[0] != "EOSE":
                pass
            reqs.append((time.perf_counter() - t0) * 1000)
            honesto.enviar(["CLOSE", f"r{i}"])
        print(f"NEG-MSG IdList 1 id / rango 50k x{REPETICIONES}: "
              f"mediana {statistics.median(reps):.1f} ms "
              f"(min {min(reps):.1f}, max {max(reps):.1f})")
        print(f"REQ honesto limit=1 intercalado: "
              f"mediana {statistics.median(reqs):.2f} ms "
              f"(min {min(reqs):.2f}, max {max(reqs):.2f})")
        ws.cerrar()
        honesto.cerrar()
    finally:
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
