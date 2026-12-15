"""Banco Python NIP-28 chat público contra el relay Dart.

Ana crea canal 40 (llega en vivo), lo renombra con 41, Beto y
Caro escriben 42 (raíz y reply con mención p) y se consultan
por #e del canal; Ana oculta 43 y silencia 44, filtros #e/#p.
Rechazos: 40 sin JSON/name, picture no http, 41 sin e, 42 sin
root/reply=canal, 43 sin e, 44 dos p. NIP-11 declara 28
(con 65/66 declarados).

Uso: python3 banco/nip28.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, caro, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "canales", {"kinds": [40]}])
        assert lector.ws.recibir()[0] == "EOSE"

        canal = crear_evento(
            ana.claves,
            json.dumps({"name": "Demo Channel",
                        "about": "A test channel.",
                        "picture": "https://placekitten.com/200/200"}),
            kind=40, creado=ahora)
        assert ana.publicar(canal)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == canal["id"], vivo
        print(f"  en vivo canal: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "canales"])

        metadata = crear_evento(
            ana.claves,
            json.dumps({"name": "Demo Channel Renombrado",
                        "about": "A test channel.", "picture": ""}),
            kind=41, creado=ahora + 1, tags=[["e", canal["id"], url]])
        assert ana.publicar(metadata)[2] is True

        mensaje = crear_evento(
            beto.claves, "¡Hola canal!", kind=42, creado=ahora + 2,
            tags=[["e", canal["id"], url, "root"]])
        assert beto.publicar(mensaje)[2] is True
        respuesta = crear_evento(
            caro.claves, "¡Hola Beto!", kind=42, creado=ahora + 3,
            tags=[["e", canal["id"], url, "root"],
                  ["e", mensaje["id"], url, "reply"],
                  ["p", beto.claves.publica]])
        assert caro.publicar(respuesta)[2] is True
        evs, _ = lector.pedir({"kinds": [42], "#e": [canal["id"]]})
        assert {e["id"] for e in evs} == {mensaje["id"], respuesta["id"]}, evs
        print(f"  mensajes por #e canal: {len(evs)}")

        ocultar = crear_evento(
            ana.claves, json.dumps({"reason": "spam"}), kind=43,
            creado=ahora + 4, tags=[["e", respuesta["id"]]])
        assert ana.publicar(ocultar)[2] is True
        silenciar = crear_evento(
            ana.claves, json.dumps({"reason": "spam"}), kind=44,
            creado=ahora + 5, tags=[["p", caro.claves.publica]])
        assert ana.publicar(silenciar)[2] is True
        evs, _ = lector.pedir({"kinds": [43], "#e": [respuesta["id"]]})
        assert {e["id"] for e in evs} == {ocultar["id"]}, evs
        evs, _ = lector.pedir({"kinds": [44], "#p": [caro.claves.publica]})
        assert {e["id"] for e in evs} == {silenciar["id"]}, evs
        print("  ocultar 43 y silenciar 44 consultables")

        invalidos = [
            ("40 sin JSON", 40, "Demo Channel", []),
            ("40 sin name", 40, '{"about":"x"}', []),
            ("40 picture no http", 40,
             '{"name":"x","picture":"ftp://a/b"}', []),
            ("41 sin e", 41, '{"name":"x"}', []),
            ("42 sin root", 42, "hola", [["e", canal["id"]]]),
            ("42 reply es el canal", 42, "hola",
             [["e", canal["id"], "", "root"],
              ["e", canal["id"], "", "reply"]]),
            ("43 sin e", 43, '{"reason":"spam"}', []),
            ("44 dos p", 44, "",
             [["p", beto.claves.publica], ["p", caro.claves.publica]]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=kind,
                              tags=tags, creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-28" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 28 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, caro, lector):
            c.cerrar()
        print("NIP-28 banco Python (canal 40/41/42/43/44): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
