"""Levanta el relay local para un test del banco y cliente base.

El banco prueba la conformidad completa del motor Dart
(86 NIPs), así que arranca con NDART_ENGINE=dart salvo que
el entorno o env_extra pidan otro motor: el default del
ejecutable es nostr+c, que declara sus propios NIPs y no
es lo que estos tests miden. Para correr un test contra el
motor C: NDART_ENGINE=nostr+c python3 banco/nipXX.py."""
import atexit
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def arrancar_relay(env_extra=None):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    dart = os.path.expanduser("~/workspace/flutter/bin/dart")
    if not os.path.exists(dart):
        dart = "dart"
    tmp = tempfile.mkdtemp(prefix="banco_relay_")
    # Sin limpieza cada corrida dejaba ~5 MB en /tmp; con los dos
    # relojes corriendo el tmpfs de 512 MB se llenó y un relay murió
    # al arrancar (No space left on device, 2026-12-13).
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
    env = dict(os.environ, **{
        k: v.replace("{puerto}", str(puerto))
        for k, v in (env_extra or {}).items()})
    env.setdefault("NDART_ENGINE", "dart")
    proc = subprocess.Popen(
        [dart, "run", "bin/relay_nostr.dart", str(puerto),
         os.path.join(tmp, "relay.db"), os.path.join(tmp, "identidad.key")],
        cwd=RAIZ, env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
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


def info11(url):
    http = "http://" + url.removeprefix("ws://") + "/"
    with urllib.request.urlopen(http, timeout=10) as r:
        return json.load(r)


class Cliente:
    def __init__(self, url):
        self.url = url
        self.ws = WsCliente(url)
        self.claves = Claves()
        self.q = 0

    def publicar(self, evento):
        self.ws.enviar(["EVENT", evento])
        m = self.ws.recibir()
        if m[0] == "AUTH":  # protegido: desafío antes del OK
            self.desafio = m[1]
            m = self.ws.recibir()
        print(f"  EVENT kind {evento['kind']} -> {m}")
        return m

    def desafiar(self):
        """Devuelve el desafío AUTH (llega al conectar)."""
        if not self.ws.desafio:
            self.ws.enviar(["REQ", "auth", {"kinds": [1059]}])
            m = self.ws.recibir()
            assert m[0] == "CLOSED", m
        assert self.ws.desafio, "sin desafío AUTH"
        self.desafio = self.ws.desafio
        return self.desafio

    def autenticar(self, desafio=None):
        desafio = desafio or getattr(self, "desafio", None) or self.ws.desafio
        ev = crear_evento(self.claves, "", kind=22242,
                          tags=[["relay", self.url],
                                ["challenge", desafio]])
        self.ws.enviar(["AUTH", ev])
        m = self.ws.recibir()
        print(f"  AUTH -> {m}")
        assert m[0] == "OK" and m[2] is True, m
        return m

    def pedir(self, filtro):
        """REQ y devuelve (eventos, eose) hasta EOSE."""
        self.q += 1
        qid = f"q{self.q}"
        self.ws.enviar(["REQ", qid, filtro])
        eventos = []
        while True:
            m = self.ws.recibir()
            if m[0] == "EOSE":
                self.ws.enviar(["CLOSE", qid])
                return eventos, m
            if m[0] == "AUTH":
                self.desafio = m[1]
                continue
            if m[0] == "CLOSED":
                return eventos, m
            assert m[0] == "EVENT", m
            eventos.append(m[2])

    def cerrar(self):
        self.ws.cerrar()
