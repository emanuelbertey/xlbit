"""Prueba NIP-45 con usuarios Python por WebSocket contra el relay Dart.

Levanta el relay solo (SQLite e identidad temporales), o usa --url.
Dos usuarios publican notas y una reacción; un tercero cuenta con
COUNT por kind, autor, tag #e/#t y filtros OR sin duplicar, prueba
el rechazo con CLOSED y que COUNT no suscribe (no llega difusión).

Uso:
  python3 banco/nip45.py
  python3 banco/nip45.py --url ws://127.0.0.1:7777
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
    tmp = tempfile.mkdtemp(prefix="banco_nip45_")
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

    def contar(self, *filtros):
        self.q += 1
        qid = f"nip45-{self.q}"
        self.ws.enviar(["COUNT", qid, *filtros])
        m = self.ws.recibir()
        print(f"  COUNT {filtros} -> {m}")
        assert m[0] == "COUNT" and m[1] == qid, m
        assert m[2]["approximate"] is False, m
        return m[2]["count"]


def correr(url):
    ana = Cliente(url)
    beto = Cliente(url)
    lector = Cliente(url)

    mate = f"mate-{ana.claves.publica[:12]}"  # único: DB con mugre
    nota1 = crear_evento(ana.claves, "uno", tags=[["t", mate]])
    nota2 = crear_evento(ana.claves, "dos")
    nota3 = crear_evento(beto.claves, "tres", tags=[["t", mate]])
    reaccion = crear_evento(beto.claves, "+", kind=7,
                            tags=[["e", nota1["id"]],
                                  ["p", ana.claves.publica]])
    ana.publicar(nota1)
    ana.publicar(nota2)
    beto.publicar(nota3)
    beto.publicar(reaccion)

    autores = [ana.claves.publica, beto.claves.publica]
    assert lector.contar({"kinds": [1], "authors": autores}) == 3
    assert lector.contar({"kinds": [7], "#e": [nota1["id"]]}) == 1
    assert lector.contar({"authors": [ana.claves.publica]}) == 2
    assert lector.contar({"#t": [mate]}) == 2
    # OR sin duplicar (nota1 matchea los dos filtros) y limit no recorta.
    assert lector.contar({"kinds": [1], "authors": autores},
                         {"authors": [ana.claves.publica]}) == 3
    assert lector.contar({"kinds": [1], "authors": autores,
                          "limit": 1}) == 3
    assert lector.contar({"kinds": [9999],
                          "authors": autores}) == 0

    print("filtro inválido: debe cerrar con CLOSED")
    lector.ws.enviar(["COUNT", "malo", {"kinds": ["uno"]}])
    m = lector.ws.recibir()
    print(f"  -> {m}")
    assert m[0] == "CLOSED" and m[1] == "malo", m

    print("COUNT no suscribe: publicar no empuja EVENT al lector")
    ana.publicar(crear_evento(ana.claves, "cuatro"))
    assert lector.contar({"kinds": [1], "authors": autores}) == 4  # si hubiera EVENT, rompe acá

    for c in (ana, beto, lector):
        c.ws.cerrar()
    print("NIP-45 banco Python: OK")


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
