"""Banco Python NIP-73 contenido externo contra el relay Dart.

Ana publica notas kind 1 con tipos de la tabla de la spec
(web/isbn/geo/osm/iso3166/isan/doi/#/podcast/bitcoin/
ethereum), llega en vivo por #k y se consulta por #i/#k;
Beto reacciona kind 17 a un episodio podcast y Ana comenta
kind 1111 con raíz I/K. Rechazos: i sin k, k que no
coincide/huérfano, url con fragmento, isbn con guiones,
geo/doi/hashtag en mayúscula, iso3166 en minúscula, tipo
fuera de tabla. NIP-11 declara 73 (con 65/66 declarados).

Uso: python3 banco/nip73.py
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

        lector.ws.enviar(["REQ", "externos",
                          {"kinds": [1], "#k": ["isbn"]}])
        assert lector.ws.recibir()[0] == "EOSE"

        casos = [
            ("https://myblog.example.com/post/2012-03-27/hello-world",
             "web"),
            ("isbn:9780765382030", "isbn"),
            ("geo:ezs42e44yx96", "geo"),
            ("osm:node:240949599", "osm"),
            ("iso3166:US-CA", "iso3166"),
            ("isan:0000-0000-401A-0000-7", "isan"),
            ("doi:10.1000/xyz123", "doi"),
            ("#nostr", "#"),
            ("podcast:guid:c90e609a-df1e-596a-bd5e-57bcc8aad6cc",
             "podcast:guid"),
            ("bitcoin:tx:a1075db55d416d3ca199f55b6084e2115b9345e16"
             "c5cf302fc80e9d5fbf5d48d", "bitcoin:tx"),
            ("ethereum:1:address:0xd8da6bf26964af9d7eed9e03e53415d"
             "37aa96045", "ethereum:address"),
        ]
        ids = {}
        for n, (externo, tipo) in enumerate(casos):
            nota = crear_evento(
                ana.claves, f"sobre {externo}", kind=1,
                creado=ahora + n,
                tags=[["i", externo], ["k", tipo]])
            assert ana.publicar(nota)[2] is True, externo
            ids[externo] = nota["id"]
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and \
            vivo[2]["id"] == ids["isbn:9780765382030"], vivo
        print(f"  {len(casos)} tipos de la tabla, isbn en vivo: OK")
        lector.ws.enviar(["CLOSE", "externos"])

        for filtro, esperado in (
                ({"#i": ["isbn:9780765382030"]},
                 {ids["isbn:9780765382030"]}),
                ({"kinds": [1], "#k": ["osm"]},
                 {ids["osm:node:240949599"]})):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  filtros #i exacto y #k de tipo: OK")

        reaccion = crear_evento(
            beto.claves, "+", kind=17, creado=ahora + 100,
            tags=[["k", "podcast:item:guid"],
                  ["i", "podcast:item:guid:PC20-229",
                   "https://fountain.fm/episode/DQqBg5sD3qFGMCZoSuLF"]])
        assert beto.publicar(reaccion)[2] is True

        episodio = "podcast:item:guid:d98d189b-dc7b-45b1-8720-d4b98690f31f"
        comentario = crear_evento(
            ana.claves, "gran episodio", kind=1111,
            creado=ahora + 110,
            tags=[["I", episodio], ["K", "podcast:item:guid"],
                  ["i", episodio], ["k", "podcast:item:guid"]])
        assert ana.publicar(comentario)[2] is True
        evs, _ = lector.pedir({"#I": [episodio]})
        assert {e["id"] for e in evs} == {comentario["id"]}, evs
        print("  reacción 17 y comentario I/K por #I: OK")

        invalidos = [
            ("i sin k", [["i", "isbn:9780765382030"]]),
            ("k no coincide",
             [["i", "isbn:9780765382030"], ["k", "web"]]),
            ("k huérfano", [["k", "web"]]),
            ("url con fragmento",
             [["i", "https://example.com/post#s"], ["k", "web"]]),
            ("isbn con guiones",
             [["i", "isbn:978-0-7653-8203-0"], ["k", "isbn"]]),
            ("geo mayúscula", [["i", "geo:EZS42"], ["k", "geo"]]),
            ("iso3166 minúscula",
             [["i", "iso3166:ve"], ["k", "iso3166"]]),
            ("doi mayúscula",
             [["i", "doi:10.1000/XYZ123"], ["k", "doi"]]),
            ("hashtag mayúscula", [["i", "#Nostr"], ["k", "#"]]),
            ("tipo fuera de tabla",
             [["i", "github:semisol"], ["k", "github"]]),
        ]
        for n, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, f"roto {nombre}", kind=1,
                              tags=tags, creado=ahora + 200 + n)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-73" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"authors": [ana.claves.publica],
                               "kinds": [1]})
        assert len(evs) == len(casos), evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 73 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-73 banco Python (contenido externo): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
