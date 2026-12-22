"""Prueba NIP-09 con usuarios Python por WebSocket contra el relay Dart.

Levanta el relay solo (SQLite e identidad temporales), o usa --url.
Dos usuarios: el autor publica y borra (kind 5, tags e y a), el otro
intenta borrar lo ajeno y debe ser rechazado; lo borrado no resucita.

Uso:
  python3 banco/nip09.py
  python3 banco/nip09.py --url ws://127.0.0.1:7777
"""
import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time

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
    tmp = tempfile.mkdtemp(prefix="banco_nip09_")
    proc = subprocess.Popen(
        [dart, "run", "bin/relay_nostr.dart", str(puerto),
         os.path.join(tmp, "relay.db"), os.path.join(tmp, "identidad.key")],
        cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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


class Cliente:
    def __init__(self, url):
        self.ws = WsCliente(url)
        self.claves = Claves()
        self.sub = 0

    def publicar(self, evento):
        self.ws.enviar(["EVENT", evento])
        ok = self.ws.recibir()
        assert ok[0] == "OK" and ok[1] == evento["id"], ok
        print(f"  OK kind={evento['kind']} -> {ok[2]} {ok[3]}")
        return ok

    def pedir_ids(self, filtro):
        self.sub += 1
        sub = f"nip09-{self.sub}"
        self.ws.enviar(["REQ", sub, filtro])
        ids = []
        while True:
            m = self.ws.recibir()
            if m[0] == "EOSE":
                break
            assert m[0] == "EVENT", m
            ids.append(m[2]["id"])
        self.ws.enviar(["CLOSE", sub])
        return ids


def correr(url):
    autor = Cliente(url)
    otro = Cliente(url)

    print("autor publica nota kind 1")
    nota = crear_evento(autor.claves, "borrame desde python")
    assert autor.publicar(nota)[2] is True
    assert autor.pedir_ids({"kinds": [1], "authors": [autor.claves.publica]}) == [nota["id"]]

    print("otro intenta borrarla (kind 5 tag e): debe rechazar")
    ajeno = crear_evento(otro.claves, "no es mía", kind=5,
                         tags=[["e", nota["id"]], ["k", "1"]])
    assert otro.publicar(ajeno)[2] is False
    assert autor.pedir_ids({"kinds": [1], "authors": [autor.claves.publica]}) == [nota["id"]]

    print("autor la borra: desaparece y no resucita")
    borrado = crear_evento(autor.claves, "me arrepentí", kind=5,
                           tags=[["e", nota["id"]], ["k", "1"]])
    assert autor.publicar(borrado)[2] is True
    assert autor.pedir_ids({"kinds": [1], "authors": [autor.claves.publica]}) == []
    assert autor.pedir_ids({"kinds": [5], "authors": [autor.claves.publica]}) == [borrado["id"]]
    ok = autor.publicar(nota)
    assert ok[2] is False and ok[3].startswith("blocked:"), ok

    print("direccionable 30023 borrado por coordenada a; v2 nueva entra")
    v1 = crear_evento(autor.claves, "versión 1", kind=30023,
                      tags=[["d", "articulo"]])
    assert autor.publicar(v1)[2] is True
    coord = crear_evento(
        autor.claves, "", kind=5,
        tags=[["a", f"30023:{autor.claves.publica}:articulo"]])
    assert autor.publicar(coord)[2] is True
    assert autor.pedir_ids({"kinds": [30023], "authors": [autor.claves.publica]}) == []
    assert autor.publicar(v1)[2] is False
    time.sleep(1.1)  # v2 con created_at posterior al borrado
    v2 = crear_evento(autor.claves, "versión 2", kind=30023,
                      tags=[["d", "articulo"]])
    assert autor.publicar(v2)[2] is True
    assert autor.pedir_ids({"kinds": [30023], "authors": [autor.claves.publica]}) == [v2["id"]]

    autor.ws.cerrar()
    otro.ws.cerrar()
    print("NIP-09 banco Python: OK")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="relay ya corriendo; si no, se levanta uno")
    args = ap.parse_args()
    proc = None
    url = args.url
    if not url:
        proc, url = arrancar_relay()
    try:
        correr(url)
    finally:
        if proc:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
