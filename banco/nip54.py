"""Banco Python NIP-54 wiki contra el relay Dart.

Ana publica el artículo kind 30818 del ejemplo de la spec
(d wiki + title, llega en vivo) y su bitcoin, lo edita con
el mismo d y reemplaza; Beto escribe su propio bitcoin con
fork a la de Ana (coexisten), Carla difiere con defer y un
artículo con d no ASCII (ñoño); redirect 30819 btc ->
bitcoin y merge 818 de Beto con e base + e source. Se
consulta por #d/#p/#a. Rechazos: d sin normalizar
(mayúsculas/espacios/puntuación/guiones), sin contenido,
fork en un solo tag, autorreferencia, redirect a sí mismo,
merge sin source o con p que no es el destino. NIP-11
declara 54 (con 65/66 declarados).

Uso: python3 banco/nip54.py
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

        lector.ws.enviar(["REQ", "wiki", {"kinds": [30818]}])
        assert lector.ws.recibir()[0] == "EOSE"

        articulo = crear_evento(
            ana.claves,
            "A wiki is a hypertext publication collaboratively "
            "edited and managed by its own audience.",
            kind=30818, creado=ahora,
            tags=[["d", "wiki"], ["title", "Wiki"]])
        assert ana.publicar(articulo)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == articulo["id"], vivo
        print(f"  en vivo artículo wiki 30818: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "wiki"])

        tags_bitcoin = [["d", "bitcoin"], ["title", "Bitcoin"],
                        ["summary", "Moneda digital descentralizada"]]
        bitcoin_v1 = crear_evento(
            ana.claves, "Bitcoin es una [criptomoneda][].",
            kind=30818, tags=tags_bitcoin, creado=ahora + 10)
        assert ana.publicar(bitcoin_v1)[2] is True
        bitcoin_v2 = crear_evento(
            ana.claves,
            "Bitcoin es una [criptomoneda][] inventada por "
            "[Satoshi Nakamoto][].",
            kind=30818, tags=tags_bitcoin, creado=ahora + 20)
        assert ana.publicar(bitcoin_v2)[2] is True

        bitcoin_beto = crear_evento(
            beto.claves, "Mi versión de Bitcoin, con el límite de bloque.",
            kind=30818, creado=ahora + 30,
            tags=[["d", "bitcoin"],
                  ["title", "Bitcoin (versión de Beto)"],
                  ["a", f"30818:{ana.claves.publica}:bitcoin",
                   "wss://relay.example.com", "fork"],
                  ["e", bitcoin_v2["id"], "wss://relay.example.com",
                   "fork"]])
        assert beto.publicar(bitcoin_beto)[2] is True

        bitcoin_carla = crear_evento(
            carla.claves, "La versión de Ana es mejor que la mía.",
            kind=30818, creado=ahora + 40,
            tags=[["d", "bitcoin"],
                  ["a", f"30818:{ana.claves.publica}:bitcoin", "", "defer"],
                  ["e", bitcoin_v2["id"], "", "defer"]])
        assert carla.publicar(bitcoin_carla)[2] is True
        nono = crear_evento(
            carla.claves, "Un ñoño es un niño en rioplatense.",
            kind=30818, creado=ahora + 41,
            tags=[["d", "ñoño"], ["title", "Ñoño"]])
        assert carla.publicar(nono)[2] is True

        redirect = crear_evento(
            beto.claves, "", kind=30819, creado=ahora + 50,
            tags=[["d", "btc"],
                  ["a", f"30818:{ana.claves.publica}:bitcoin",
                   "wss://relay.example.com"]])
        assert beto.publicar(redirect)[2] is True

        merge = crear_evento(
            beto.claves, "I added information about the block size limit",
            kind=818, creado=ahora + 60,
            tags=[["a", f"30818:{ana.claves.publica}:bitcoin",
                   "wss://relay.example.com"],
                  ["e", bitcoin_v2["id"], "wss://relay.example.com"],
                  ["p", ana.claves.publica],
                  ["e", bitcoin_beto["id"], "wss://relay.example.com",
                   "source"]])
        assert beto.publicar(merge)[2] is True

        for filtro, esperado in (
                ({"kinds": [30818], "#d": ["bitcoin"]},
                 {bitcoin_v2["id"], bitcoin_beto["id"],
                  bitcoin_carla["id"]}),
                ({"kinds": [30818], "#d": ["ñoño"]}, {nono["id"]}),
                ({"kinds": [30819], "#d": ["btc"]}, {redirect["id"]}),
                ({"kinds": [818], "#p": [ana.claves.publica]},
                 {merge["id"]}),
                ({"kinds": [818],
                  "#a": [f"30818:{ana.claves.publica}:bitcoin"]},
                 {merge["id"]})):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  filtros #d/#p/#a, fork/defer, redirect y merge: OK")

        base = [["d", "tema-roto"], ["title", "Tema"]]
        invalidos = [
            ("sin contenido", 30818, "", base),
            ("d con mayúsculas", 30818, "texto",
             [["d", "Bitcoin"], ["title", "Tema"]]),
            ("d con espacios", 30818, "texto",
             [["d", "proof of work"], ["title", "Tema"]]),
            ("d con puntuación", 30818, "texto",
             [["d", "what's-up?"], ["title", "Tema"]]),
            ("d con guiones repetidos", 30818, "texto",
             [["d", "proof--of-work"], ["title", "Tema"]]),
            ("fork solo en a", 30818, "texto",
             base + [["a", f"30818:{beto.claves.publica}:bitcoin",
                      "", "fork"],
                     ["e", "b" * 64]]),
            ("autorrefencia", 30818, "texto",
             base + [["a", f"30818:{ana.claves.publica}:tema-roto"]]),
            ("redirect a sí mismo", 30819, "",
             [["d", "bitcoin"],
              ["a", f"30818:{ana.claves.publica}:bitcoin"]]),
            ("merge sin source", 818, "merge",
             [["a", f"30818:{ana.claves.publica}:bitcoin"],
              ["p", ana.claves.publica],
              ["e", "b" * 64]]),
            ("merge p no es el destino", 818, "merge",
             [["a", f"30818:{ana.claves.publica}:bitcoin"],
              ["p", carla.claves.publica],
              ["e", "b" * 64, "", "source"]]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=kind, tags=tags,
                              creado=ahora + 100 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-54" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [30818, 30819, 818]})
        assert {e["id"] for e in evs} == {
            articulo["id"], bitcoin_v2["id"], bitcoin_beto["id"],
            bitcoin_carla["id"], nono["id"], redirect["id"],
            merge["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 54 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-54 banco Python (wiki): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
