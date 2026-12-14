"""Banco: costo en el hilo principal de reconciliar Negentropy
sobre el set máximo permitido (50.000 registros).

Siembra 50.000 eventos kind 1 directo en SQLite, levanta el relay
y, por WebSocket con un usuario Python:
  1. abre una sesión NEG-OPEN con el mensaje inicial de un cliente
     vacío (el relay parte el set en 16 cubetas y calcula el
     fingerprint de cada una: suma los 50.000 ids);
  2. repite el mismo mensaje como NEG-MSG y con bound variable
     (sin sumas prefijo, cada repetición volvía a sumar los
     ids del rango en el isolate principal);
  3. mide un REQ honesto `limit=1` intercalado.
Reporta medianas. Sirve para medir la huella antes/después.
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


def mediana_ms(tiempos):
    return statistics.median(tiempos)


def main():
    tmp = tempfile.mkdtemp(prefix="banco_neg_huella_")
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
        honesto = WsCliente(url)
        mensaje = Negentropy([]).initiate().hex()

        # NEG-OPEN: cargar registros + preparar + huella de cubetas.
        aperturas = []
        for i in range(3):
            t0 = time.perf_counter()
            ws.enviar(["NEG-OPEN", f"s{i}", {"kinds": [1]}, mensaje])
            m = ws.recibir()
            aperturas.append((time.perf_counter() - t0) * 1000)
            assert m[0] == "NEG-MSG", m
            ws.enviar(["NEG-CLOSE", f"s{i}"])

        # Sesión viva para repetir NEG-MSG y REQ honesto intercalado.
        ws.enviar(["NEG-OPEN", "sync", {"kinds": [1]}, mensaje])
        assert ws.recibir()[0] == "NEG-MSG"
        reps, reqs = [], []
        for i in range(REPETICIONES):
            t0 = time.perf_counter()
            ws.enviar(["NEG-MSG", "sync", mensaje])
            m = ws.recibir()
            reps.append((time.perf_counter() - t0) * 1000)
            assert m[0] == "NEG-MSG", m
            t0 = time.perf_counter()
            honesto.enviar(["REQ", f"r{i}", {"kinds": [1], "limit": 1}])
            while honesto.recibir()[0] != "EOSE":
                pass
            reqs.append((time.perf_counter() - t0) * 1000)
            honesto.enviar(["CLOSE", f"r{i}"])
        # Bound distinto en cada NEG-MSG: un cache por rango no
        # ayuda, cada mensaje pide la huella de ~40.000 ids y
        # parte el rango en cubetas (otra huella por cubeta).
        variables = []
        for i in range(REPETICIONES):
            ts = 1_700_000_000 + 40_000 + i
            msg_var = (bytes([0x61]) + codificar_varint(1 + ts)
                       + codificar_varint(0) + codificar_varint(1)
                       + bytes(16)
                       + codificar_varint(0) + codificar_varint(0)
                       + codificar_varint(0)).hex()
            t0 = time.perf_counter()
            ws.enviar(["NEG-MSG", "sync", msg_var])
            m = ws.recibir()
            variables.append((time.perf_counter() - t0) * 1000)
            assert m[0] == "NEG-MSG", m
        print(f"NEG-MSG bound variable ~40k x{REPETICIONES}: "
              f"mediana {mediana_ms(variables):.1f} ms "
              f"(min {min(variables):.1f}, max {max(variables):.1f})")
        print(f"NEG-OPEN 50k x3: mediana {mediana_ms(aperturas):.1f} ms "
              f"(min {min(aperturas):.1f}, max {max(aperturas):.1f})")
        print(f"NEG-MSG 50k x{REPETICIONES}: mediana {mediana_ms(reps):.1f} ms "
              f"(min {min(reps):.1f}, max {max(reps):.1f})")
        print(f"REQ honesto limit=1 intercalado: "
              f"mediana {mediana_ms(reqs):.2f} ms "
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
