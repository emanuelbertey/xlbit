"""Banco Python NIP-39 identidades externas contra el relay Dart.

Ana publica su kind 10011 con los reclamos del ejemplo de la
spec (github/twitter/mastodon/telegram) más bluesky, discord y
una plataforma desconocida; llega en vivo y se consulta por
filtro #i y por autor. La lista nueva reemplaza a la anterior y
una vacía retira los reclamos. Beto publica mastodon con
puerto. Rechazos: content no vacío, i sin prueba, plataforma
con mayúscula, prueba rota en github/twitter/telegram/discord
y reclamo repetido. NIP-11 declara 39 (con 65/66 declarados).

Uso: python3 banco/nip39.py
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
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "identidades", {"kinds": [10011]}])
        assert lector.ws.recibir()[0] == "EOSE"

        completa = crear_evento(
            ana.claves, "", kind=10011, creado=ahora,
            tags=[["i", "github:semisol",
                   "9721ce4ee4fceb91c9711ca2a6c9a5ab"],
                  ["i", "twitter:semisol_public", "1619358434134196225"],
                  ["i", "mastodon:bitcoinhackers.org/@semisol",
                   "109775066355589974"],
                  ["i", "telegram:1087295469", "nostrdirectory/770"],
                  ["i", "bluesky:alice.bsky.social", "3jzfcijpj2z2a"],
                  ["i", "discord:alice_42",
                   "111111111111111111/222222222222222222/"
                   "333333333333333333"],
                  ["i", "codeberg:alice", "prueba-123"]])
        assert ana.publicar(completa)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == completa["id"], vivo
        print("  en vivo kind 10011 con 7 reclamos: OK")
        lector.ws.enviar(["CLOSE", "identidades"])

        de_beto = crear_evento(
            beto.claves, "", kind=10011, creado=ahora + 10,
            tags=[["i", "mastodon:example.com:8443/@beto",
                   "109775066355589975"]])
        assert beto.publicar(de_beto)[2] is True

        for filtro, esperado in (
                ({"kinds": [10011], "#i": ["github:semisol"]},
                 {completa["id"]}),
                ({"kinds": [10011], "authors": [beto.claves.publica]},
                 {de_beto["id"]})):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  filtros #i y autor: OK")

        actualizada = crear_evento(
            ana.claves, "", kind=10011, creado=ahora + 30,
            tags=[["i", "github:semisol",
                   "0123456789abcdef0123456789abcdef"]])
        assert ana.publicar(actualizada)[2] is True
        evs, _ = lector.pedir(
            {"kinds": [10011], "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {actualizada["id"]}, evs
        print("  reemplazo de lista 10011: OK")

        invalidos = [
            ("content no vacío", "mis identidades",
             [["i", "github:semisol", "9721ce4e"]]),
            ("i sin prueba", "", [["i", "github:semisol"]]),
            ("plataforma con mayúscula", "",
             [["i", "GitHub:semisol", "9721ce4e"]]),
            ("github prueba no hex", "",
             [["i", "github:semisol", "no-es-un-gist!"]]),
            ("twitter prueba no numérica", "",
             [["i", "twitter:semisol", "tweet-123"]]),
            ("telegram prueba sin canal", "",
             [["i", "telegram:1087295469", "770"]]),
            ("discord prueba incompleta", "",
             [["i", "discord:alice_42",
               "111111111111111111/222222222222222222"]]),
            ("reclamo repetido", "",
             [["i", "github:semisol", "9721ce4e"],
              ["i", "github:SemiSol", "0123456789abcdef"]]),
        ]
        for i, (nombre, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=10011,
                              tags=tags, creado=ahora + 100 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-39" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir(
            {"kinds": [10011], "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {actualizada["id"]}, evs

        retiro = crear_evento(ana.claves, "", kind=10011, tags=[],
                              creado=ahora + 200)
        assert ana.publicar(retiro)[2] is True
        evs, _ = lector.pedir({"kinds": [10011]})
        assert {e["id"] for e in evs} == {retiro["id"], de_beto["id"]}, evs
        print("  retiro con lista vacía: OK")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 39 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-39 banco Python (identidades externas): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
