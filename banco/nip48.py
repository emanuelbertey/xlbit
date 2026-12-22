"""Banco Python NIP-48 contra el relay Dart.

Eventos puenteados con tag proxy: ejemplo activitypub de
la spec, atproto, rss con guid, web, protocolo custom y
artículo 30023, en vivo y por REQ; nota sin proxy entra
igual. Rechazos sin guardar: proxy duplicado, forma
distinta de 3 elementos, protocolo no token minúscula e
id que no cumple el formato de su protocolo. NIP-11
declara 48 (con 65/66 declarados).

Uso: python3 banco/nip48.py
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

        lector.ws.enviar(["REQ", "vivo", {"kinds": [1, 30023],
                          "authors": [ana.claves.publica,
                                      beto.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        validos = []
        casos = [
            ("activitypub de la spec", ana, 1, "I'm vegan btw",
             [["proxy",
               "https://gleasonator.com/objects/"
               "8f6fac53-4f66-4c6e-ac7d-92e5e78c3e79",
               "activitypub"]]),
            ("atproto", beto, 1, "puenteado atproto",
             [["proxy",
               "at://did:plc:zhbjlbmir5dganqhueg7y4i3/"
               "app.bsky.feed.post/3jt5hlibeol2i",
               "atproto"]]),
            ("rss", beto, 1, "puenteado rss",
             [["proxy",
               "https://soapbox.pub/rss/feed.xml#"
               "https%3A%2F%2Fsoapbox.pub%2Fblog%2F"
               "mostr-fediverse-nostr-bridge",
               "rss"]]),
            ("web", beto, 1, "puenteado web",
             [["proxy", "https://twitter.com/jack/status/20",
               "web"]]),
            ("custom", beto, 1, "puenteado custom",
             [["proxy", "!evento123:ejemplo.org", "matrix"]]),
            ("artículo 30023", ana, 30023, "artículo puenteado",
             [["d", "puenteado"], ["title", "Puenteado"],
              ["proxy", "https://ejemplo.org/articulo/1", "web"]]),
        ]
        for i, (nombre, quien, kind, contenido, tags) in \
                enumerate(casos):
            ev = crear_evento(quien.claves, contenido, kind=kind,
                              creado=ahora + i, tags=tags)
            assert quien.publicar(ev)[2] is True, nombre
            m = lector.ws.recibir()
            assert m[2]["id"] == ev["id"], (nombre, m)
            validos.append(ev["id"])
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  en vivo: activitypub/atproto/rss/web/custom "
              "y artículo 30023")

        comun = crear_evento(beto.claves, "nota común", kind=1,
                             creado=ahora + 10)
        assert beto.publicar(comun)[2] is True
        validos.append(comun["id"])

        evs, _ = lector.pedir({"kinds": [1, 30023],
                               "authors": [ana.claves.publica,
                                           beto.claves.publica]})
        assert {e["id"] for e in evs} == set(validos), evs
        print(f"  REQ kinds 1/30023: {len(validos)} guardados")

        invalidos = [
            ("proxy duplicado",
             [["proxy", "https://ejemplo.org/1", "web"],
              ["proxy", "https://ejemplo.org/2", "web"]]),
            ("sin protocolo",
             [["proxy", "https://ejemplo.org/1"]]),
            ("protocolo con mayúscula",
             [["proxy", "https://ejemplo.org/1", "ActivityPub"]]),
            ("activitypub id no URL",
             [["proxy", "objeto-123", "activitypub"]]),
            ("web con credenciales",
             [["proxy", "https://user:secreto@ejemplo.org/1",
               "web"]]),
            ("rss sin fragmento guid",
             [["proxy", "https://ejemplo.org/feed.xml", "rss"]]),
            ("atproto no AT URI",
             [["proxy", "https://bsky.app/profile/x/post/1",
               "atproto"]]),
            ("atproto parte vacía",
             [["proxy", "at://did:plc:abc123//rkey1", "atproto"]]),
            ("custom id con espacios",
             [["proxy", "id con espacios", "matrix"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, "puente roto", kind=1,
                              creado=ahora + 20 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-48" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1, 30023],
                               "authors": [ana.claves.publica,
                                           beto.claves.publica]})
        assert {e["id"] for e in evs} == set(validos), evs
        print(f"  guardados solo los {len(validos)} válidos")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 48 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-48 banco Python (proxy): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
