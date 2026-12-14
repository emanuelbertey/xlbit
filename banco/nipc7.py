"""Prueba NIP-C7 con usuarios Python por WebSocket contra el relay Dart.

Cuatro usuarios chatean kind 9 en el canal #h=general: suscripción
en vivo, mensajes, respuesta citando al padre con tag q, historial
por REQ kinds[9]+#h, respuestas por filtro #q, otro canal que no se
mezcla, y rechazos (kind 9 vacío, tag q mal formado). Levanta el
relay solo (SQLite e identidad temporales), o usa --url.

Uso:
  python3 banco/nipc7.py
  python3 banco/nipc7.py --url ws://127.0.0.1:7777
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
    tmp = tempfile.mkdtemp(prefix="banco_nipc7_")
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


class Usuario:
    def __init__(self, nombre, url):
        self.nombre = nombre
        self.url = url
        self.ws = WsCliente(url)
        self.claves = Claves()
        self.q = 0

    def publicar(self, evento, ok_esperado=True):
        self.ws.enviar(["EVENT", evento])
        ok = self.ws.recibir()
        assert ok[0] == "OK" and ok[1] == evento["id"], ok
        assert ok[2] is ok_esperado, ok
        print(f"  {self.nombre} EVENT kind{evento['kind']} "
              f"{evento['content'][:30]!r} -> OK {ok[2]} {ok[3]}")
        return ok

    def chat(self, texto, canal="general", respuesta_a=None):
        tags = [["h", canal]]
        if respuesta_a is not None:
            tags.append(["q", respuesta_a["id"], self.url,
                         respuesta_a["pubkey"]])
        return crear_evento(self.claves, texto, kind=9, tags=tags)

    def pedir(self, filtro):
        self.q += 1
        qid = f"c7-{self.nombre}-{self.q}"
        self.ws.enviar(["REQ", qid, filtro])
        eventos = []
        while True:
            m = self.ws.recibir()
            if m[0] == "EOSE":
                break
            assert m[0] == "EVENT", m
            eventos.append(m[2])
        self.ws.enviar(["CLOSE", qid])
        print(f"  {self.nombre} REQ {filtro} -> "
              f"{[e['content'][:30] for e in eventos]}")
        return eventos


def correr(url):
    ana, beto, caro, dario = (Usuario(n, url)
                              for n in ("ana", "beto", "caro", "dario"))

    # Caro escucha el canal en vivo.
    caro.ws.enviar(["REQ", "chat", {"kinds": [9], "#h": ["general"]}])
    assert caro.ws.recibir()[0] == "EOSE"

    hola = ana.chat("hola chat")
    ana.publicar(hola)
    en_vivo = caro.ws.recibir()
    assert en_vivo[0] == "EVENT" and en_vivo[2]["id"] == hola["id"], en_vivo
    print(f"  caro recibió en vivo: {en_vivo[2]['content']!r}")

    respuesta = beto.chat("nostr:nevent1ejemplo\nhola ana",
                          respuesta_a=hola)
    beto.publicar(respuesta)
    en_vivo = caro.ws.recibir()
    assert en_vivo[2]["id"] == respuesta["id"], en_vivo
    print("  caro recibió la respuesta q en vivo")

    dario.publicar(dario.chat("buenas, soy dario"))
    en_vivo = caro.ws.recibir()
    assert en_vivo[2]["content"] == "buenas, soy dario", en_vivo

    # Otro canal no entra en general.
    ana.publicar(ana.chat("esto es de otro canal", canal="privado"))

    historial = ana.pedir({"kinds": [9], "#h": ["general"]})
    contenidos = [e["content"] for e in historial]
    assert len(historial) == 3, contenidos
    assert "esto es de otro canal" not in contenidos, contenidos

    respuestas = ana.pedir({"kinds": [9], "#q": [hola["id"]]})
    assert [e["id"] for e in respuestas] == [respuesta["id"]], respuestas

    privado = ana.pedir({"kinds": [9], "#h": ["privado"]})
    assert [e["content"] for e in privado] == ["esto es de otro canal"]

    # Rechazos C7.
    ana.publicar(crear_evento(ana.claves, "   ", kind=9), ok_esperado=False)
    ana.publicar(crear_evento(ana.claves, "respuesta rota", kind=9,
                              tags=[["q", "no-es-hex"]]),
                 ok_esperado=False)

    for u in (ana, beto, caro, dario):
        u.ws.cerrar()
    print("NIP-C7 banco Python: OK (4 usuarios, chat kind 9, "
          "respuesta q, historial #h, filtro #q)")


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
