"""Banco Python NIP-42/17 contra el relay Dart."""
import argparse
import base64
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
    tmp = tempfile.mkdtemp(prefix="banco_nip17_")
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


class Cliente:
    def __init__(self, url):
        self.ws = WsCliente(url)
        self.claves = Claves()
        self.q = 0

    def publicar(self, evento):
        self.ws.enviar(["EVENT", evento])
        ok = self.ws.recibir()
        assert ok[0] == "OK" and ok[1] == evento["id"] and ok[2] is True, ok
        return ok

    def buscar(self, filtro):
        self.q += 1
        qid = f"nip17-{self.q}"
        self.ws.enviar(["REQ", qid, filtro])
        contenidos = []
        while True:
            m = self.ws.recibir()
            if m[0] == "EOSE":
                break
            assert m[0] == "EVENT", m
            contenidos.append(m[2]["content"])
        self.ws.enviar(["CLOSE", qid])
        print(f"  REQ {filtro} -> {contenidos}")
        return contenidos

    def pedir(self, filtro, qid):
        self.ws.enviar(["REQ", qid, filtro])
        ids = []
        while True:
            m = self.ws.recibir()
            if m[0] == "AUTH":
                self.desafio = m[1]
                continue
            if m[0] == "EOSE":
                break
            if m[0] == "CLOSED":
                return ("CLOSED", m[2])
            ids.append(m[2]["id"])
        self.ws.enviar(["CLOSE", qid])
        return ids

    def autenticar(self):
        r = self.pedir({"kinds": [1059]}, "auth")
        assert isinstance(r, tuple) and r[0] == "CLOSED", r
        ev = crear_evento(self.claves, "", kind=22242,
                          tags=[["relay", "ws://127.0.0.1"],
                                ["challenge", self.ws.desafio]])
        self.ws.enviar(["AUTH", ev])
        ok = self.ws.recibir()
        print(f"  AUTH -> {ok}")
        assert ok[0] == "OK" and ok[2] is True, ok



def correr(url):
    ana, beto, pub = Cliente(url), Cliente(url), Cliente(url)
    envoltorio = Cliente(url)
    dm = crear_evento(envoltorio.claves, base64.b64encode(bytes([2]) + bytes(98)).decode(), kind=1059,
                      tags=[["p", ana.claves.publica]])
    pub.publicar(dm)
    anonimo = Cliente(url)
    # Acotado al autor del envoltorio: la DB puede traer mugre de
    # otras corridas; lo que se prueba es que el DM no se filtra.
    del_dm = {"kinds": [1059], "authors": [envoltorio.claves.publica]}
    r = anonimo.pedir(del_dm, "a")               # amplio no filtra
    assert r == [] or (isinstance(r, tuple) and r[0] == "CLOSED"), r
    r = anonimo.pedir({"ids": [dm["id"]]}, "a2")
    assert r == [] or (isinstance(r, tuple) and r[0] == "CLOSED"), r
    beto.autenticar()
    assert beto.pedir(del_dm, "b") == []         # no destinatario
    ana.autenticar()
    assert ana.pedir(del_dm, "d") == [dm["id"]]
    for c in (ana, beto, pub, anonimo, envoltorio):
        c.ws.cerrar()
    print("NIP-17 banco Python: OK")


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
