"""Banco Python NIP-30 contra el relay Dart.

Emoji custom: set 30030 de Beto, nota kind 1 de Ana con dos
:shortcode: (uno con dirección del set), perfil kind 0 con
emoji en el name y comentario kind 1111, en vivo y por REQ;
:shortcode: sin tag es texto y entra. Rechazos sin guardar:
shortcode con punto, URL ftp/sin host, set no 30030, quinto
elemento y shortcode repetido. NIP-11 declara 30 (con 65/66 declarados).

Uso: python3 banco/nip30.py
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

        lector.ws.enviar(["REQ", "vivo",
                          {"kinds": [0, 1, 1111, 30030], "authors": [ana.claves.publica, beto.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        conjunto = crear_evento(
            beto.claves, "", kind=30030, creado=ahora, tags=[
                ["d", "mates"],
                ["emoji", "mate", "https://ejemplo.test/mate.png"],
                ["emoji", "termo-2", "https://ejemplo.test/termo.png"],
            ])
        assert beto.publicar(conjunto)[2] is True
        assert lector.ws.recibir()[2]["id"] == conjunto["id"]

        nota = crear_evento(
            ana.claves, "hola :mate: y :wave_2:", kind=1,
            creado=ahora + 1, tags=[
                ["emoji", "mate", "https://ejemplo.test/mate.png",
                 f"30030:{beto.claves.publica}:mates"],
                ["emoji", "wave_2", "https://ejemplo.test/wave.gif"],
            ])
        assert ana.publicar(nota)[2] is True
        assert lector.ws.recibir()[2]["id"] == nota["id"]

        perfil = crear_evento(
            beto.claves, json.dumps({"name": "Beto :soapbox:"}),
            kind=0, creado=ahora + 2, tags=[
                ["emoji", "soapbox",
                 "https://ejemplo.test/soapbox.png"]])
        assert beto.publicar(perfil)[2] is True
        assert lector.ws.recibir()[2]["id"] == perfil["id"]

        comentario = crear_evento(
            ana.claves, "qué lindo :mate:", kind=1111,
            creado=ahora + 3, tags=[
                ["I", "https://ejemplo.test/mate"], ["K", "web"],
                ["i", "https://ejemplo.test/mate"], ["k", "web"],
                ["emoji", "mate", "https://ejemplo.test/mate.png"],
            ])
        assert ana.publicar(comentario)[2] is True
        assert lector.ws.recibir()[2]["id"] == comentario["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  en vivo: set 30030, nota, perfil y comentario")

        texto = crear_evento(ana.claves,
                             "a las 12:30: vemos :inventado:",
                             kind=1, creado=ahora + 4)
        assert ana.publicar(texto)[2] is True

        evs, _ = lector.pedir({"kinds": [0, 1, 1111, 30030], "authors": [ana.claves.publica, beto.claves.publica]})
        assert {e["id"] for e in evs} == {
            conjunto["id"], nota["id"], perfil["id"],
            comentario["id"], texto["id"]}, evs
        evs, _ = lector.pedir({"kinds": [30030], "#d": ["mates"], "authors": [beto.claves.publica]})
        assert [e["id"] for e in evs] == [conjunto["id"]], evs

        invalidos = [
            ("shortcode con punto",
             [["emoji", "ma.te", "https://ejemplo.test/m.png"]]),
            ("URL ftp",
             [["emoji", "mate", "ftp://ejemplo.test/m.png"]]),
            ("URL sin host", [["emoji", "mate", "https:///m.png"]]),
            ("set no 30030",
             [["emoji", "mate", "https://ejemplo.test/m.png",
               f"30023:{beto.claves.publica}:mates"]]),
            ("quinto elemento",
             [["emoji", "mate", "https://ejemplo.test/m.png",
               "", "extra"]]),
            ("shortcode repetido",
             [["emoji", "mate", "https://ejemplo.test/a.png"],
              ["emoji", "mate", "https://ejemplo.test/b.png"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, ":mate:", kind=1,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-30" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [0, 1], "authors": [ana.claves.publica, beto.claves.publica]})
        assert {e["id"] for e in evs} == {
            nota["id"], texto["id"], perfil["id"]}, evs
        print("  guardados solo los válidos: nota, texto y perfil")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 30 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-30 banco Python (emoji custom 0/1/1111/30030): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
