"""Banco Python NIP-84 destacados contra el relay Dart.

Ana resalta un fragmento del artículo 30023 de Beto (a+e,
p author/editor, context, llega en vivo), Carla hace un
quote highlight de una URL (r source, r/p mention, comment),
Beto resalta un libro por i NIP-73 con r en texto libre y
Ana un audio 1063 con content vacío y fuente e; texto sin
fuente entra (SHOULD). Se consulta por #a/#r/#i/#p.
Rechazos: sin contenido ni fuente, comment sin fuente,
context/comment duplicados, e/a/i/r/p rotos, rol p en
3.er elemento, dos r source, quote con p sin rol o r sin
marca, mention sin comment. NIP-11 declara 84 (con 65/66 declarados).

Uso: python3 banco/nip84.py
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

        lector.ws.enviar(["REQ", "destacados", {"kinds": [9802]}])
        assert lector.ws.recibir()[0] == "EOSE"

        articulo = crear_evento(
            beto.claves,
            "# Relay\n\nUn relay guarda eventos firmados y los "
            "sirve a quien los pide por filtro.",
            kind=30023, creado=ahora,
            tags=[["d", "relay"], ["title", "Relay"]])
        assert beto.publicar(articulo)[2] is True

        destacado = crear_evento(
            ana.claves, "guarda eventos firmados", kind=9802,
            creado=ahora + 10,
            tags=[["a", f"30023:{beto.claves.publica}:relay",
                   "wss://relay.example.com"],
                  ["e", articulo["id"], "wss://relay.example.com",
                   beto.claves.publica],
                  ["p", beto.claves.publica,
                   "wss://relay.example.com", "author"],
                  ["p", carla.claves.publica,
                   "wss://relay.example.com", "editor"],
                  ["context", "Un relay guarda eventos firmados "
                   "y los sirve a quien los pide por filtro."]])
        assert ana.publicar(destacado)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == destacado["id"], vivo
        print(f"  en vivo destacado 9802: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "destacados"])

        cita = crear_evento(
            carla.claves, "la firma es la identidad", kind=9802,
            creado=ahora + 20,
            tags=[["r", "https://example.com/firmas", "source"],
                  ["r", "https://example.com/otra", "mention"],
                  ["p", beto.claves.publica, "", "author"],
                  ["p", ana.claves.publica, "", "mention"],
                  ["comment", "Esto que dice Beto, mirá Ana, "
                   "es la clave."]])
        assert carla.publicar(cita)[2] is True

        libro = crear_evento(
            beto.claves,
            "El Aleph es uno de los puntos del espacio que "
            "contiene todos los puntos.",
            kind=9802, creado=ahora + 30,
            tags=[["i", "isbn:9789500766697"],
                  ["r", "El Aleph, Jorge Luis Borges (1949)"],
                  ["p", ana.claves.publica]])
        assert beto.publicar(libro)[2] is True

        audio = crear_evento(
            beto.claves, "", kind=1063, creado=ahora + 40,
            tags=[["url", "https://example.com/charla.mp3"],
                  ["m", "audio/mpeg"], ["x", "a" * 64],
                  ["ox", "a" * 64]])
        assert beto.publicar(audio)[2] is True
        destacado_audio = crear_evento(
            ana.claves, "", kind=9802, creado=ahora + 41,
            tags=[["e", audio["id"]],
                  ["comment", "El minuto 12 es imperdible."]])
        assert ana.publicar(destacado_audio)[2] is True

        pelado = crear_evento(
            carla.claves, "frase suelta que me gustó", kind=9802,
            creado=ahora + 50, tags=[])
        assert carla.publicar(pelado)[2] is True

        for filtro, esperado in (
                ({"kinds": [9802],
                  "#a": [f"30023:{beto.claves.publica}:relay"]},
                 {destacado["id"]}),
                ({"kinds": [9802],
                  "#r": ["https://example.com/firmas"]},
                 {cita["id"]}),
                ({"kinds": [9802], "#i": ["isbn:9789500766697"]},
                 {libro["id"]}),
                ({"kinds": [9802], "#p": [carla.claves.publica]},
                 {destacado["id"]})):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  filtros #a/#r/#i/#p, quote, externo y media: OK")

        base = [["r", "https://example.com/fuente"]]
        invalidos = [
            ("sin contenido ni fuente", "", []),
            ("comment sin fuente", "frase",
             [["comment", "miren esto"]]),
            ("context duplicado", "frase",
             base + [["context", "uno"], ["context", "dos"]]),
            ("comment duplicado", "frase",
             [["r", "https://example.com/fuente", "source"],
              ["comment", "uno"], ["comment", "dos"]]),
            ("e roto", "frase", base + [["e", "xyz"]]),
            ("a roto", "frase",
             base + [["a", "30023:no-es-pubkey:relay"]]),
            ("i sin tipo", "frase", base + [["i", "9789500766697"]]),
            ("r marca rota", "frase",
             [["r", "https://example.com/fuente", "original"]]),
            ("dos r source", "frase",
             [["r", "https://example.com/una", "source"],
              ["r", "https://example.com/otra", "source"],
              ["comment", "cita"]]),
            ("p rol en 3.er elemento", "frase",
             base + [["p", beto.claves.publica, "author"]]),
            ("quote p sin rol", "frase",
             [["r", "https://example.com/fuente", "source"],
              ["p", beto.claves.publica], ["comment", "cita"]]),
            ("quote r sin marca", "frase",
             base + [["comment", "cita"]]),
            ("mention sin comment", "frase",
             base + [["p", ana.claves.publica, "", "mention"]]),
        ]
        for i, (nombre, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=9802,
                              tags=tags, creado=ahora + 100 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-84" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [9802]})
        assert {e["id"] for e in evs} == {
            destacado["id"], cita["id"], libro["id"],
            destacado_audio["id"], pelado["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 84 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-84 banco Python (destacados): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
