"""Banco Python NIP-35 torrents contra el relay Dart.

Ana publica un índice kind 2003 completo (title, x info hash
v1, file con path/tamaño, tracker udp/http, categorías t
movie/HD/4k, referencias i tcat/newznab/imdb/tmdb/ttvdb/mal/
anilist), llega en vivo por #x y se consulta por #t/#i; Beto
comenta kind 2004 con e root y Ana responde root+reply.
Rechazos: sin title/x/file, x no SHA-1, file tamaño roto o
path con .., tracker roto, categoría con espacios, i de
catálogo roto, comentario sin e o reply sin root. NIP-11
declara 35 (con 65/66 declarados).

Uso: python3 banco/nip35.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

INFO_HASH = "da39a3ee5e6b4b0d3255bfef95601890afd80709"


def tags_torrent():
    return [
        ["title", "Película de ejemplo (2026)"],
        ["x", INFO_HASH],
        ["file", "pelicula/pelicula.mkv", "734003200"],
        ["file", "pelicula/subs/es.srt", "48213"],
        ["tracker", "udp://tracker.example.com:1337/announce"],
        ["tracker", "http://tracker.example.net/announce"],
        ["i", "tcat:video,movie,4k"],
        ["i", "newznab:2045"],
        ["i", "imdb:tt15239678"],
        ["i", "tmdb:movie:693134"],
        ["i", "ttvdb:movie:290272"],
        ["i", "mal:anime:9253"],
        ["i", "anilist:manga:17517"],
        ["t", "movie"],
        ["t", "HD"],
        ["t", "4k"],
    ]


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "torrents",
                          {"kinds": [2003], "#x": [INFO_HASH]}])
        assert lector.ws.recibir()[0] == "EOSE"

        torrent = crear_evento(
            ana.claves, "Descripción larga del torrent.",
            kind=2003, creado=ahora, tags=tags_torrent())
        assert ana.publicar(torrent)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == torrent["id"], vivo
        print("  torrent 2003 completo en vivo por #x: OK")
        lector.ws.enviar(["CLOSE", "torrents"])

        for filtro in ({"kinds": [2003], "#t": ["HD"]},
                       {"#i": ["imdb:tt15239678"]}):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == {torrent["id"]}, (filtro, evs)
        print("  filtros #t categoría y #i catálogo: OK")

        comentario = crear_evento(
            beto.claves, "se baja rápido, gracias", kind=2004,
            creado=ahora + 1,
            tags=[["e", torrent["id"], "", "root", ana.claves.publica],
                  ["p", ana.claves.publica]])
        assert beto.publicar(comentario)[2] is True
        respuesta = crear_evento(
            ana.claves, "de nada", kind=2004, creado=ahora + 2,
            tags=[["e", torrent["id"], "", "root"],
                  ["e", comentario["id"], "", "reply", beto.claves.publica],
                  ["p", beto.claves.publica]])
        assert ana.publicar(respuesta)[2] is True
        evs, _ = lector.pedir({"kinds": [2004], "#e": [torrent["id"]]})
        assert {e["id"] for e in evs} == {comentario["id"],
                                          respuesta["id"]}, evs
        print("  comentarios 2004 root y root+reply por #e: OK")

        def sin(nombre):
            return [t for t in tags_torrent() if t[0] != nombre]

        def reemplaza(nombre, tag):
            return sin(nombre) + [tag]

        invalidos = [
            ("sin title", 2003, "x", sin("title")),
            ("sin x", 2003, "x", sin("x")),
            ("x no SHA-1", 2003, "x", reemplaza("x", ["x", "abc123"])),
            ("sin file", 2003, "x", sin("file")),
            ("file tamaño roto", 2003, "x",
             reemplaza("file", ["file", "a.mkv", "mucho"])),
            ("file path con ..", 2003, "x",
             reemplaza("file", ["file", "../fuera.mkv", "10"])),
            ("tracker roto", 2003, "x",
             tags_torrent() + [["tracker", "tracker.example.com"]]),
            ("categoría con espacios", 2003, "x",
             tags_torrent() + [["t", "ciencia ficción"]]),
            ("i catálogo roto", 2003, "x",
             tags_torrent() + [["i", "imdb:15239678"]]),
            ("comentario sin e", 2004, "hola", []),
            ("comentario reply sin root", 2004, "hola",
             [["e", comentario["id"], "", "reply"]]),
        ]
        for n, (nombre, kind, contenido, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, contenido, kind=kind,
                              tags=tags, creado=ahora + 100 + n)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-35" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [2003, 2004]})
        assert {e["id"] for e in evs} == {torrent["id"],
                                          comentario["id"],
                                          respuesta["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 35 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-35 banco Python (torrents): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
