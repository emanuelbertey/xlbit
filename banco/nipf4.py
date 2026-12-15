"""Banco Python NIP-F4 contra el relay Dart.

Podcasts: el podcast (su propio par de claves) publica
metadata 10154 con autores p host/editor y websites, la
edita y reemplaza; episodio 54 con dos audios (media type
audio/mpeg y audio/ogg; codecs=opus) en vivo; la autora
declara authored 10064 y una oyente favoritos 10054 con
p+url, consultables por #p. Rechazos sin guardar: 10154
sin title, rol inválido, autor repetido y content no
vacío; 54 sin audio, audio repetido y media type no
audio; 10064 con url; 10054 con url rota. NIP-11 declara
F4 en extensiones (con 65/66 declarados).

Uso: python3 banco/nipf4.py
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
        podcast, autora, editor = Cliente(url), Cliente(url), Cliente(url)
        oyente, lector = Cliente(url), Cliente(url)
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {"kinds": [54, 10154]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def tags_meta(titulo):
            return [["title", titulo],
                    ["image", "https://example.com/portada.jpg"],
                    ["description", "Charlas de relay y mate."],
                    ["website", "https://example.com"],
                    ["p", autora.claves.publica, "host"],
                    ["p", editor.claves.publica, "editor"]]

        meta = crear_evento(podcast.claves, "", kind=10154,
                            creado=ahora, tags=tags_meta("Relay y Mate"))
        assert podcast.publicar(meta)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == meta["id"], m
        print("  metadata 10154 en vivo")

        meta2 = crear_evento(podcast.claves, "", kind=10154,
                             creado=ahora + 10,
                             tags=tags_meta("Relay y Mate II"))
        assert podcast.publicar(meta2)[2] is True
        assert lector.ws.recibir()[2]["id"] == meta2["id"]
        print("  edición 10154 reemplaza")

        episodio = crear_evento(
            podcast.claves, "# Episodio 1\nNotas.", kind=54,
            creado=ahora + 20,
            tags=[["title", "Episodio 1: el relay"],
                  ["image", "https://example.com/ep1.jpg"],
                  ["description", "Primer episodio."],
                  ["audio", "https://example.com/ep1.mp3", "audio/mpeg"],
                  ["audio", "https://example.com/ep1.ogg",
                   "audio/ogg; codecs=opus"],
                  ["t", "nostr"]])
        assert podcast.publicar(episodio)[2] is True
        assert lector.ws.recibir()[2]["id"] == episodio["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  episodio 54 con dos audios en vivo")

        authored = crear_evento(
            autora.claves, "", kind=10064, creado=ahora + 30,
            tags=[["p", podcast.claves.publica]])
        assert autora.publicar(authored)[2] is True
        favoritos = crear_evento(
            oyente.claves, "", kind=10054, creado=ahora + 31,
            tags=[["p", podcast.claves.publica],
                  ["url", "https://example.com/feed.xml"]])
        assert oyente.publicar(favoritos)[2] is True

        evs, _ = lector.pedir({"kinds": [10154],
                               "authors": [podcast.claves.publica]})
        assert [e["id"] for e in evs] == [meta2["id"]], evs
        evs, _ = lector.pedir({"kinds": [10054, 10064],
                               "#p": [podcast.claves.publica]})
        assert {e["id"] for e in evs} == {
            authored["id"], favoritos["id"]}, evs
        print("  authored 10064 y favoritos 10054 por #p")

        invalidos = [
            ("10154 sin title", podcast, 10154, "",
             [["image", "https://example.com/p.jpg"],
              ["description", "x"]]),
            ("10154 rol inválido", podcast, 10154, "",
             tags_meta("A") + [["p", oyente.claves.publica, "productor"]]),
            ("10154 autor repetido", podcast, 10154, "",
             tags_meta("A") + [["p", autora.claves.publica, "cohost"]]),
            ("10154 content no vacío", podcast, 10154, "hola",
             tags_meta("A")),
            ("54 sin audio", podcast, 54, "notas",
             [["title", "Episodio"]]),
            ("54 audio repetido", podcast, 54, "notas",
             [["title", "Episodio"],
              ["audio", "https://example.com/ep.mp3", "audio/mpeg"],
              ["audio", "https://example.com/ep.mp3"]]),
            ("54 media type no audio", podcast, 54, "notas",
             [["title", "Episodio"],
              ["audio", "https://example.com/ep.mp3", "video/mp4"]]),
            ("10064 con url", autora, 10064, "",
             [["url", "https://example.com"]]),
            ("10054 url rota", oyente, 10054, "",
             [["url", "example.com/feed"]]),
        ]
        for i, (nombre, cliente, kind, content, tags) in enumerate(
                invalidos):
            ev = crear_evento(cliente.claves, content, kind=kind,
                              creado=ahora + 100 + i, tags=tags)
            ok = cliente.publicar(ev)
            assert ok[2] is False and "NIP-F4" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [54]})
        assert [e["id"] for e in evs] == [episodio["id"]], evs
        print("  guardadas solo las válidas")

        info = info11(url)
        print(f"  supported_nip_extensions: "
              f"{info['supported_nip_extensions']}")
        assert "F4" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (podcast, autora, editor, oyente, lector):
            c.cerrar()
        print("NIP-F4 banco Python (podcasts): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
