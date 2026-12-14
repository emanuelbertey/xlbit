"""Conformidad NIP-01 con usuarios Python contra el relay Dart.

Hex64 exacto, CLOSED/OK, limit 0, listas vacias.
Uso: python3 banco/nip01.py [--url ws://...]
"""
import argparse
import os
import socket
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def arrancar_relay():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    dart = os.path.expanduser("~/workspace/flutter/bin/dart")
    if not os.path.exists(dart):
        dart = "dart"
    tmp = tempfile.mkdtemp(prefix="banco_nip01_")
    proc = subprocess.Popen(
        [dart, "run", "bin/relay_nostr.dart", str(puerto),
         os.path.join(tmp, "relay.db"), os.path.join(tmp, "identidad.key")],
        cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    import time
    fin = time.time() + 60
    while time.time() < fin:
        try:
            with socket.create_connection(("127.0.0.1", puerto), timeout=1):
                return proc, f"ws://127.0.0.1:{puerto}"
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError(f"relay murió:\n{proc.stdout.read()}")
            time.sleep(0.2)
    proc.kill()
    raise RuntimeError("relay no levantó en 60 s")



def correr(url):
    ana = WsCliente(url); claves = Claves()
    nota = crear_evento(claves, "hola nip01")
    ana.enviar(["EVENT", nota]); ok = ana.recibir()
    assert ok[0] == "OK" and ok[2] is True, ok
    ana.enviar(["EVENT", nota]); dup = ana.recibir()
    assert dup[2] is True and dup[3].startswith("duplicate:"), dup
    ana.enviar(["EVENT", {"id": nota["id"], "kind": "x"}]); mal = ana.recibir()
    assert mal[0] == "OK" and mal[2] is False, mal
    print("OK/duplicate/invalid:", ok[2], dup[3], mal[3])
    for sub, filtro in [("p", {"authors": [claves.publica[:8]]}),
                        ("q", {"#ee": [nota["id"]]}),
                        ("r", {"#e": [nota["id"][:10]]})]:
        ana.enviar(["REQ", sub, filtro]); m = ana.recibir()
        assert m[0] == "CLOSED", m
        print("REQ rechazado CLOSED:", filtro, "->", m[2])
    ana.enviar(["REQ", "sin-filtros"]); m = ana.recibir()
    assert m[0] == "CLOSED", m
    ana.enviar(["REQ", "vacio", {"kinds": []}]); m = ana.recibir()
    assert m[0] == "EOSE", m
    ana.enviar(["REQ", "cero", {"kinds": [1], "limit": 0}]); m = ana.recibir()
    assert m[0] == "EOSE", m
    otra = crear_evento(claves, "en vivo")
    ana.enviar(["EVENT", otra])
    msgs = [ana.recibir(), ana.recibir()]
    assert {m[0] for m in msgs} == {"OK", "EVENT"}, msgs
    assert [m for m in msgs if m[0] == "EVENT"][0][1] == "cero", msgs
    ana.cerrar()
    print("NIP-01 banco Python: OK")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    args = ap.parse_args()
    proc = None; url = args.url
    if not url:
        proc, url = arrancar_relay()
    try:
        correr(url)
    finally:
        if proc:
            proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
