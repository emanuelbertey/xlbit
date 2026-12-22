"""Banco Python NIP-25 reacciones contra el relay Dart.

Ana publica una nota; un lector se suscribe a kind 7 #e de la
nota y recibe en vivo el like `+` de Beto, el dislike `-` de
Carla y el emoji custom `:mate:` con tag emoji. Reacción a un
direccionable kind 30023 con tag a, externa kind 17 con k/i,
REQ #e/#a/#i, y rechazos: kind 7 sin e, e roto, shortcode sin
tag emoji y kind 17 sin i. NIP-11 declara 25.

Uso: python3 banco/nip25.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, carla, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        nota = crear_evento(ana.claves, "mate amargo para todos",
                            creado=ahora)
        assert ana.publicar(nota)[2] is True

        lector.ws.enviar(["REQ", "reacciones",
                          {"kinds": [7], "#e": [nota["id"]]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def reaccion(cliente, contenido, dt, extra=()):
            ev = crear_evento(
                cliente.claves, contenido, kind=7, creado=ahora + dt,
                tags=[["e", nota["id"], "", ana.claves.publica],
                      ["p", ana.claves.publica], ["k", "1"], *extra])
            assert cliente.publicar(ev)[2] is True
            m = lector.ws.recibir()
            print(f"  en vivo #e: {m[2]['content']!r}")
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            return ev

        like = reaccion(beto, "+", 1)
        dislike = reaccion(carla, "-", 2)
        custom = reaccion(beto, ":mate:", 3, extra=[
            ["emoji", "mate", "https://ejemplo.test/mate.png"]])
        lector.ws.enviar(["CLOSE", "reacciones"])

        articulo = crear_evento(ana.claves, "# Mate", kind=30023,
                                creado=ahora + 4, tags=[["d", "mate"]])
        assert ana.publicar(articulo)[2] is True
        coord = f"30023:{ana.claves.publica}:mate"
        a_articulo = crear_evento(
            beto.claves, "🧉", kind=7, creado=ahora + 5,
            tags=[["e", articulo["id"]], ["a", coord],
                  ["p", ana.claves.publica], ["k", "30023"]])
        assert beto.publicar(a_articulo)[2] is True

        externa = crear_evento(
            carla.claves, "⭐", kind=17, creado=ahora + 6,
            tags=[["k", "web"], ["i", "https://ejemplo.test/mate"]])
        assert carla.publicar(externa)[2] is True

        evs, _ = lector.pedir({"kinds": [7], "#e": [nota["id"]]})
        print(f"  reacciones a la nota: {[e['content'] for e in evs]}")
        assert {e["id"] for e in evs} == \
            {like["id"], dislike["id"], custom["id"]}, evs
        evs, _ = lector.pedir({"kinds": [7], "#a": [coord]})
        assert [e["id"] for e in evs] == [a_articulo["id"]], evs
        evs, _ = lector.pedir({"kinds": [17],
                               "#i": ["https://ejemplo.test/mate"],
                               "authors": [carla.claves.publica]})
        assert [e["id"] for e in evs] == [externa["id"]], evs

        rotas = [
            crear_evento(beto.claves, "+", kind=7, creado=ahora + 7),
            crear_evento(beto.claves, "+", kind=7, creado=ahora + 8,
                         tags=[["e", "no-hex"]]),
            crear_evento(beto.claves, ":mate:", kind=7, creado=ahora + 9,
                         tags=[["e", nota["id"]]]),
            crear_evento(beto.claves, "+", kind=17, creado=ahora + 10,
                         tags=[["k", "web"]]),
        ]
        for rota in rotas:
            ok = beto.publicar(rota)
            assert ok[2] is False and "NIP-25" in ok[3], ok

        evs, _ = lector.pedir({"kinds": [7, 17], "authors": [beto.claves.publica, carla.claves.publica]})
        assert len(evs) == 5, evs

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 25 in info["supported_nips"], info

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-25 banco Python (like/dislike/emoji, externa, "
              "rechazos): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
