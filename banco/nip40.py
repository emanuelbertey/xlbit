"""Prueba NIP-40 con usuarios Python por WebSocket contra el relay Dart.

Levanta el relay solo (SQLite e identidad temporales), o usa --url.
Un usuario publica: ya expirado (rechazo), tag mal formado (rechazo),
con vencimiento corto (entra, vence y deja de servirse) y sin
expiración (queda). Otro usuario lee por REQ y comprueba lo mismo.

Uso:
  python3 banco/nip40.py
  python3 banco/nip40.py --url ws://127.0.0.1:7777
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
    tmp = tempfile.mkdtemp(prefix="banco_nip40_")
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
        print(f"  OK tags={evento['tags']} -> {ok[2]} {ok[3]}")
        return ok

    def pedir_ids(self, filtro):
        self.sub += 1
        sub = f"nip40-{self.sub}"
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
    lector = Cliente(url)
    ahora = int(time.time())

    print("ya expirado al publicar: debe rechazar")
    muerta = crear_evento(autor.claves, "ya venció",
                          tags=[["expiration", str(ahora - 10)]])
    ok = autor.publicar(muerta)
    assert ok[2] is False and "expir" in ok[3], ok  # expired/expirado

    print("tag expiration mal formado: debe rechazar")
    rota = crear_evento(autor.claves, "tag roto",
                        tags=[["expiration", "mañana"]])
    ok = autor.publicar(rota)
    assert ok[2] is False and "expiration" in ok[3], ok

    print("vence en 2 s + eterna: entran y el lector las ve")
    vence = int(time.time()) + 2
    efimera = crear_evento(autor.claves, "vence pronto",
                           tags=[["expiration", str(vence)]])
    eterna = crear_evento(autor.claves, "eterna")
    assert autor.publicar(efimera)[2] is True
    assert autor.publicar(eterna)[2] is True
    ids = lector.pedir_ids({"kinds": [1],
                            "authors": [autor.claves.publica]})
    assert set(ids) == {efimera["id"], eterna["id"]}, ids

    espera = vence + 1.3 - time.time()
    if espera > 0:
        print(f"esperando el vencimiento ({espera:.1f} s)...")
        time.sleep(espera)
    print("vencida: ya no se sirve, la eterna queda, no resucita")
    assert lector.pedir_ids({"kinds": [1],
                             "authors": [autor.claves.publica]}) == [eterna["id"]]
    assert autor.publicar(efimera)[2] is False

    autor.ws.cerrar()
    lector.ws.cerrar()
    print("NIP-40 banco Python: OK")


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
