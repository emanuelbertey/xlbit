"""Banco Python NIP-24 contra el relay Dart.

Ana publica perfil kind 0 completo (display_name/website/
banner/bot/birthday, llega en vivo), Beto con birthday
parcial y campos deprecados; nota con t minúscula + r web
por #t; nota con t en mayúscula aceptada e indexada en
minúsculas (#t en minúscula la encuentra, ndart 0c7ef95);
estado 30315 con r spotify: (sentido NIP-38).
Rechazos: kind 0 no JSON, website no URL, bot no booleano,
birthday mes 13 / 30 de febrero, r no http.
NIP-11 declara 24 (con 65/66 declarados).

Uso: python3 banco/nip24.py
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
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "perfiles", {"kinds": [0], "authors": [ana.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        perfil = crear_evento(
            ana.claves,
            json.dumps({
                "name": "ana",
                "display_name": "Ana",
                "about": "primera usuaria",
                "picture": "https://example.com/ana.png",
                "website": "https://example.com",
                "banner": "https://example.com/banner.jpg",
                "bot": False,
                "birthday": {"year": 1990, "month": 5, "day": 17},
            }),
            kind=0, creado=ahora)
        assert ana.publicar(perfil)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == perfil["id"], vivo
        print(f"  en vivo perfil: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "perfiles"])

        perfil_beto = crear_evento(
            beto.claves,
            json.dumps({
                "name": "beto",
                "displayName": "Beto",
                "bot": True,
                "birthday": {"month": 12, "day": 25},
            }),
            kind=0, creado=ahora + 1)
        assert beto.publicar(perfil_beto)[2] is True

        nota = crear_evento(
            ana.claves, "miren esto #nostr", kind=1,
            creado=ahora + 2,
            tags=[["t", "nostr"], ["r", "https://example.com/articulo"]])
        assert ana.publicar(nota)[2] is True
        evs, _ = lector.pedir({"kinds": [1], "#t": ["nostr"], "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {nota["id"]}, evs
        print(f"  nota por #t: {len(evs)}")

        # t con mayúscula: se acepta y se indexa en minúsculas,
        # así #t en minúscula encuentra el evento (ndart 0c7ef95).
        nota_mayus = crear_evento(
            ana.claves, "esto es #Bitcoin", kind=1,
            creado=ahora + 4, tags=[["t", "Bitcoin"]])
        assert ana.publicar(nota_mayus)[2] is True
        evs, _ = lector.pedir({"kinds": [1], "#t": ["bitcoin"], "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {nota_mayus["id"]}, evs
        print("  t con mayúscula aceptada, #t bitcoin la encuentra")

        estado = crear_evento(
            ana.claves, "Intergalactic", kind=30315,
            creado=ahora + 3,
            tags=[["d", "music"], ["r", "spotify:search:Intergalactic"]])
        assert ana.publicar(estado)[2] is True

        invalidos = [
            ("kind0 no JSON", 0, "hola", []),
            ("website no URL", 0, '{"website": "example.com"}', []),
            ("bot no booleano", 0, '{"bot": "si"}', []),
            ("birthday mes 13", 0, '{"birthday": {"month": 13}}', []),
            ("birthday 30 de febrero", 0,
             '{"birthday": {"year": 1990, "month": 2, "day": 30}}', []),
            ("r no http", 1, "hola", [["r", "example.com"]]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=kind,
                              tags=tags, creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-24" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        # El perfil válido de Ana sigue guardado.
        evs, _ = lector.pedir(
            {"kinds": [0], "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {perfil["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 24 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-24 banco Python (metadata kind 0, tags t/r): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
