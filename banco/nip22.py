"""Banco Python NIP-22 comentarios contra el relay Dart.

Ana publica un artículo kind 30023; un lector se suscribe al hilo
por raíz `#A` y recibe en vivo el comentario de primer nivel de
Beto (A/K/P = a/k/p) y la respuesta de Carla (raíz A, padre
e/k=1111/p). Comentario sobre URL externa (I/K=web = i/k), REQ
`#A` hilo completo, `#e` respuestas directas, `#I` externo, y
rechazos: sin raíz, kind 1, K que no coincide con la coordenada y
padre distinto de la raíz sin ser 1111. NIP-11 declara 22.

Uso: python3 banco/nip22.py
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

        articulo = crear_evento(ana.claves, "# Mate", kind=30023,
                                creado=ahora, tags=[["d", "mate"]])
        assert ana.publicar(articulo)[2] is True
        coord = f"30023:{ana.claves.publica}:mate"

        lector.ws.enviar(["REQ", "hilo",
                          {"kinds": [1111], "#A": [coord]}])
        assert lector.ws.recibir()[0] == "EOSE"

        primero = crear_evento(
            beto.claves, "buen artículo", kind=1111, creado=ahora + 1,
            tags=[["A", coord], ["K", "30023"],
                  ["P", ana.claves.publica],
                  ["a", coord], ["k", "30023"],
                  ["p", ana.claves.publica]])
        assert beto.publicar(primero)[2] is True
        m = lector.ws.recibir()
        print(f"  en vivo #A: {m[2]['content']!r}")
        assert m[0] == "EVENT" and m[2]["id"] == primero["id"], m

        respuesta = crear_evento(
            carla.claves, "coincido", kind=1111, creado=ahora + 2,
            tags=[["A", coord], ["K", "30023"],
                  ["P", ana.claves.publica],
                  ["e", primero["id"], "", beto.claves.publica],
                  ["k", "1111"], ["p", beto.claves.publica]])
        assert carla.publicar(respuesta)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == respuesta["id"], m
        lector.ws.enviar(["CLOSE", "hilo"])

        externo = crear_evento(
            beto.claves, "qué buena página", kind=1111,
            creado=ahora + 3,
            tags=[["I", "https://ejemplo.test/mate"], ["K", "web"],
                  ["i", "https://ejemplo.test/mate"], ["k", "web"]])
        assert beto.publicar(externo)[2] is True

        evs, _ = lector.pedir({"kinds": [1111], "#A": [coord]})
        print(f"  hilo #A: {[e['content'] for e in evs]}")
        assert {e["id"] for e in evs} == \
            {primero["id"], respuesta["id"]}, evs
        evs, _ = lector.pedir({"kinds": [1111], "#e": [primero["id"]]})
        assert [e["id"] for e in evs] == [respuesta["id"]], evs
        evs, _ = lector.pedir(
            {"kinds": [1111], "#I": ["https://ejemplo.test/mate"]})
        assert [e["id"] for e in evs] == [externo["id"]], evs

        rotos = [
            # Sin raíz (solo padre).
            crear_evento(beto.claves, "x", kind=1111, creado=ahora + 4,
                         tags=[["a", coord], ["k", "30023"],
                               ["p", ana.claves.publica]]),
            # Comentar una nota kind 1: prohibido, va por NIP-10.
            crear_evento(
                beto.claves, "x", kind=1111, creado=ahora + 5,
                tags=[["E", articulo["id"], "", ana.claves.publica],
                      ["K", "1"], ["P", ana.claves.publica],
                      ["e", articulo["id"], "", ana.claves.publica],
                      ["k", "1"], ["p", ana.claves.publica]]),
            # K no coincide con el kind de la coordenada.
            crear_evento(
                beto.claves, "x", kind=1111, creado=ahora + 6,
                tags=[["A", coord], ["K", "30024"],
                      ["P", ana.claves.publica],
                      ["a", coord], ["k", "30023"],
                      ["p", ana.claves.publica]]),
            # Padre distinto de la raíz y no es otro comentario.
            crear_evento(
                beto.claves, "x", kind=1111, creado=ahora + 7,
                tags=[["A", coord], ["K", "30023"],
                      ["P", ana.claves.publica],
                      ["e", articulo["id"], "", ana.claves.publica],
                      ["k", "30023"], ["p", ana.claves.publica]]),
        ]
        for roto in rotos:
            ok = beto.publicar(roto)
            assert ok[2] is False and "NIP-22" in ok[3], ok

        evs, _ = lector.pedir({"kinds": [1111]})
        assert len(evs) == 3, evs

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 22 in info["supported_nips"], info

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-22 banco Python (hilo #A en vivo, respuesta, "
              "externo, rechazos): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
