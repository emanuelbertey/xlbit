"""Banco: memoria retenida por sesiones Negentropy vivas.

El tope por reconciliación es 50.000 registros y el de sesiones
por conexión es maxSuscripciones (20), pero nada acota el total
de registros retenidos entre sesiones: una sola conexión puede
abrir 20 NEG-OPEN con el mismo filtro amplio y el relay guarda
20 copias del set entero (1.000.000 de registros: objeto +
Uint8List de 32 bytes cada uno), multiplicable por conexiones.

Siembra 50.000 eventos kind 1 directo en SQLite, levanta el relay
y mide RSS (proceso + hijos) y un REQ honesto limit=1 antes,
tras 20 sesiones en una conexión y tras otras 20 en una segunda.
Sirve para medir el tope de registros por conexión antes/después.
"""
import hashlib
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from negentropy_proto import Negentropy  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 50_000
SESIONES = 20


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


def rss_mb(pid):
    """RSS total del proceso y sus descendientes, en MiB."""
    hijos = {pid}
    cambio = True
    while cambio:
        cambio = False
        for nombre in os.listdir("/proc"):
            if not nombre.isdigit() or int(nombre) in hijos:
                continue
            try:
                with open(f"/proc/{nombre}/stat") as f:
                    ppid = int(f.read().rsplit(") ", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            if ppid in hijos:
                hijos.add(int(nombre))
                cambio = True
    total = 0
    for p in hijos:
        try:
            with open(f"/proc/{p}/status") as f:
                for linea in f:
                    if linea.startswith("VmRSS:"):
                        total += int(linea.split()[1])
        except OSError:
            pass
    return total / 1024


def req_honesto(ws, sub):
    t0 = time.perf_counter()
    ws.enviar(["REQ", sub, {"kinds": [1], "limit": 1}])
    while ws.recibir()[0] != "EOSE":
        pass
    ms = (time.perf_counter() - t0) * 1000
    ws.enviar(["CLOSE", sub])
    return ms


def abrir_sesiones(ws, mensaje, prefijo):
    abiertas = rechazadas = 0
    t0 = time.perf_counter()
    for i in range(SESIONES):
        ws.enviar(["NEG-OPEN", f"{prefijo}{i}", {"kinds": [1]}, mensaje])
        m = ws.recibir()
        if m[0] == "NEG-MSG":
            abiertas += 1
        else:
            rechazadas += 1
            print(f"  rechazo {prefijo}{i}: {m}")
    return abiertas, rechazadas, time.perf_counter() - t0


def main():
    tmp = tempfile.mkdtemp(prefix="banco_neg_sesiones_")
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
                honesto = WsCliente(url)
                break
            except OSError:
                if time.time() > fin or proc.poll() is not None:
                    raise RuntimeError("relay no levantó")
                time.sleep(0.2)
        mensaje = Negentropy([]).initiate().hex()
        print(f"base: RSS {rss_mb(proc.pid):.0f} MiB, "
              f"REQ honesto {req_honesto(honesto, 'r0'):.2f} ms")
        for nro in (1, 2):
            ws = WsCliente(url)
            a, r, seg = abrir_sesiones(ws, mensaje, f"c{nro}s")
            time.sleep(0.5)
            print(f"conexión {nro}: {a} sesiones abiertas, {r} rechazadas "
                  f"en {seg:.2f} s; RSS {rss_mb(proc.pid):.0f} MiB, "
                  f"REQ honesto {req_honesto(honesto, f'r{nro}'):.2f} ms")
            if nro == 1:
                ws1 = ws
            else:
                ws.cerrar()
        ws1.cerrar()
        honesto.cerrar()
    finally:
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
