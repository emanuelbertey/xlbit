"""Banco Python NIP-7D contra el relay Dart.

Hilos de foro kind 11: ejemplo de la spec (title +
content) en vivo, hilo sin title (SHOULD, entra), hilo
con hashtag t, respuestas NIP-22 kind 1111 con raíz
E/K=11/P (primer nivel y anidada sobre otro comentario),
REQ kinds [11], #E para todo el hilo y #t. Rechazos sin
guardar: content vacío, title duplicado/vacío/con
salto/con elementos de más. NIP-11 declara 7D en
extensiones (con 65/66 declarados).

Uso: python3 banco/nip7d.py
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
        # Filtros acotados a los autores del test: la DB de la
        # auditoría 100 usuarios no está vacía.
        autores = [ana.claves.publica, beto.claves.publica,
                   carla.claves.publica]
        lector.ws.enviar(["REQ", "vivo", {"kinds": [11, 1111],
                                          "authors": autores}])
        assert lector.ws.recibir()[0] == "EOSE"

        def en_vivo(autor, ev):
            assert autor.publicar(ev)[2] is True, ev
            m = lector.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            return ev

        hilo = en_vivo(ana, crear_evento(
            ana.claves, "Good morning", kind=11, creado=ahora,
            tags=[["title", "GM"]]))
        sin_titulo = en_vivo(beto, crear_evento(
            beto.claves, "¿Alguien probó el relay nuevo?",
            kind=11, creado=ahora + 1, tags=[]))
        con_tags = en_vivo(ana, crear_evento(
            ana.claves, "Contá cómo te fue con el foro.",
            kind=11, creado=ahora + 2,
            tags=[["title", "Experiencias con el foro"],
                  ["t", "nostr"], ["p", beto.claves.publica]]))

        def ambito(raiz, autor_raiz, padre=None, autor_padre=None):
            p = padre or raiz
            ap = autor_padre or autor_raiz
            return [["E", raiz["id"], "wss://relay.example",
                     autor_raiz.claves.publica],
                    ["K", "11"], ["P", autor_raiz.claves.publica],
                    ["e", p["id"], "wss://relay.example",
                     ap.claves.publica],
                    ["k", "11" if padre is None else "1111"],
                    ["p", ap.claves.publica]]

        respuesta = en_vivo(beto, crear_evento(
            beto.claves, "Cool beans", kind=1111,
            creado=ahora + 3, tags=ambito(hilo, ana)))
        anidada = en_vivo(carla, crear_evento(
            carla.claves, "Totalmente de acuerdo.", kind=1111,
            creado=ahora + 4,
            tags=ambito(hilo, ana, respuesta, beto)))
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  hilo/sin título/con tags/respuestas en vivo")

        evs, _ = lector.pedir({"kinds": [11], "authors": autores})
        assert {e["id"] for e in evs} == {
            hilo["id"], sin_titulo["id"], con_tags["id"]}, evs
        evs, _ = lector.pedir({"kinds": [1111],
                               "#E": [hilo["id"]]})
        assert {e["id"] for e in evs} == {
            respuesta["id"], anidada["id"]}, evs
        evs, _ = lector.pedir({"kinds": [11], "#t": ["nostr"],
                               "authors": autores})
        assert [e["id"] for e in evs] == [con_tags["id"]], evs
        print("  REQ kinds [11], #E todo el hilo, #t")

        invalidos = [
            ("content vacío", "", [["title", "GM"]]),
            ("title duplicado", "texto",
             [["title", "Uno"], ["title", "Dos"]]),
            ("title vacío", "texto", [["title", ""]]),
            ("title con salto", "texto",
             [["title", "Primera\nsegunda"]]),
            ("title con elementos de más", "texto",
             [["title", "GM", "extra"]]),
        ]
        for i, (nombre, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=11,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-7D" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [11], "authors": autores})
        assert {e["id"] for e in evs} == {
            hilo["id"], sin_titulo["id"], con_tags["id"]}, evs
        print("  guardados solo los válidos")

        info = info11(url)
        print(f"  extensiones: {info['supported_nip_extensions']}")
        assert "7D" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-7D banco Python (hilos de foro): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
