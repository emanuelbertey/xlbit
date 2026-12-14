"""Banco Python NIP-70 contra el relay Dart: protegido (tag ["-"])
sin auth y autenticado como otro se rechaza con AUTH +
auth-required; el autor autenticado (NIP-42) sí lo publica; un
repost kind 6 que lo embebe se rechaza. NIP-11 declara 70."""
import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import urllib.request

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
    tmp = tempfile.mkdtemp(prefix="banco_nip70_")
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

    def publicar_rechazado(self, evento):
        """Protegido sin autor autenticado: AUTH y OK auth-required."""
        self.ws.enviar(["EVENT", evento])
        desafio = self.ws.recibir()
        print(f"  protegido -> {desafio[0]}")
        assert desafio[0] == "AUTH", desafio
        ok = self.ws.recibir()
        print(f"  -> {ok}")
        assert ok[0] == "OK" and ok[1] == evento["id"] and ok[2] is False, ok
        assert ok[3].startswith("auth-required:"), ok
        return desafio[1]

    def autenticar(self, desafio):
        ev = crear_evento(self.claves, "", kind=22242,
                          tags=[["relay", "ws://127.0.0.1"],
                                ["challenge", desafio]])
        self.ws.enviar(["AUTH", ev])
        ok = self.ws.recibir()
        print(f"  AUTH -> {ok}")
        assert ok[0] == "OK" and ok[2] is True, ok

    def publicar(self, evento):
        self.ws.enviar(["EVENT", evento])
        ok = self.ws.recibir()
        print(f"  EVENT kind {evento['kind']} -> {ok}")
        return ok

    def ids_guardados(self, filtro, qid):
        self.ws.enviar(["REQ", qid, filtro])
        ids = []
        while True:
            m = self.ws.recibir()
            if m[0] == "EOSE":
                break
            assert m[0] == "EVENT", m
            ids.append(m[2]["id"])
        self.ws.enviar(["CLOSE", qid])
        return ids


def correr(url):
    ana, beto, anon = Cliente(url), Cliente(url), Cliente(url)
    protegido = crear_evento(ana.claves, "solo para este relay",
                             tags=[["-"]])

    # Anónimo y Beto autenticado como Beto: no entra, no se guarda.
    anon.publicar_rechazado(protegido)
    desafio = beto.publicar_rechazado(protegido)
    beto.autenticar(desafio)
    beto.publicar_rechazado(protegido)
    assert anon.ids_guardados({"ids": [protegido["id"]]}, "a") == []

    # Ana se autentica con el desafío del rechazo y republica: entra.
    desafio = ana.publicar_rechazado(protegido)
    ana.autenticar(desafio)
    ok = ana.publicar(protegido)
    assert ok[2] is True, ok
    assert anon.ids_guardados({"ids": [protegido["id"]]}, "b") == [
        protegido["id"]]

    # Repost kind 6 embebiendo el protegido: rechazado.
    repost = crear_evento(beto.claves, json.dumps(protegido), kind=6,
                          tags=[["e", protegido["id"]]])
    ok = beto.publicar(repost)
    assert ok[2] is False and "NIP-70" in ok[3], ok

    # NIP-11 declara 70.
    http = "http://" + url.removeprefix("ws://") + "/"
    with urllib.request.urlopen(http, timeout=10) as r:
        info = json.load(r)
    print(f"  NIP-11 supported_nips: {info['supported_nips']}")
    assert 70 in info["supported_nips"], info

    for c in (ana, beto, anon):
        c.ws.cerrar()
    print("NIP-70 banco Python: OK")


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
