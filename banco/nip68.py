"""Banco Python NIP-68 fotos contra el relay Dart.

Ana publica un kind 20 completo del ejemplo de la spec (dos
imeta jpeg con thumbhash/blurhash/dim/alt/x/fallback y
annotate-user, content-warning, p etiquetados, m/x sueltos
espejo, t, location, g, L/l; llega en vivo), Beto una mínima
webp sin tags sueltos; se consulta por #m/#x/#g. Rechazos:
sin title, sin imeta, m de video/bmp, annotate-user roto,
m/x sueltos que no espejan, p roto, g roto. NIP-11 declara
68 (con 65/66 declarados).

Uso: python3 banco/nip68.py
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
        hash1, hash2 = "a" * 64, "b" * 64

        lector.ws.enviar(["REQ", "fotos", {"kinds": [20]}])
        assert lector.ws.recibir()[0] == "EOSE"

        completa = crear_evento(
            ana.claves, "La costa al amanecer", kind=20, creado=ahora,
            tags=[
                ["title", "Costa Rica"],
                ["imeta", "url https://nostr.build/i/my-image.jpg",
                 "m image/jpeg",
                 "thumbhash zOcFFIIKmXdCinaXaHcmcHUFSA==",
                 "dim 3024x4032", "alt A scenic photo", f"x {hash1}",
                 "fallback https://nostrcheck.me/alt1.jpg",
                 "fallback https://void.cat/alt1.jpg"],
                ["imeta", "url https://nostr.build/i/my-image2.jpg",
                 "m image/jpeg",
                 "thumbhash zOcFFIIKmXgzmWaXWIcmcFQEGA",
                 "dim 3024x4032", f"x {hash2}",
                 "fallback https://nostrcheck.me/alt2.jpg",
                 f"annotate-user {beto.claves.publica}:0.25:0.75"],
                ["content-warning", "ninguno, es de prueba"],
                ["p", beto.claves.publica, "wss://relay.example.com"],
                ["m", "image/jpeg"],
                ["x", hash1],
                ["x", hash2],
                ["t", "costa"],
                ["location", "Puntarenas, Costa Rica"],
                ["g", "d1r0"],
                ["L", "ISO-639-1"],
                ["l", "es", "ISO-639-1"],
            ])
        assert ana.publicar(completa)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == completa["id"], vivo
        print(f"  en vivo foto 20: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "fotos"])

        minima = crear_evento(
            beto.claves, "", kind=20, creado=ahora + 1,
            tags=[["title", "Ola"],
                  ["imeta", "url https://example.com/ola.webp",
                   "m image/webp"]])
        assert beto.publicar(minima)[2] is True

        for filtro in ({"kinds": [20], "#m": ["image/jpeg"]},
                       {"kinds": [20], "#x": [hash2]},
                       {"kinds": [20], "#g": ["d1r0"]}):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == {completa["id"]}, (filtro, evs)
        print("  filtros #m/#x/#g: OK")

        base = [["title", "Foto"],
                ["imeta", "url https://example.com/x.jpg",
                 "m image/jpeg", f"x {'1' * 64}"]]
        invalidos = [
            ("sin title", base[1:]),
            ("sin imeta", base[:1]),
            ("m de video",
             [["title", "Foto"],
              ["imeta", "url https://example.com/x.mp4",
               "m video/mp4"]]),
            ("m bmp no aceptado",
             [["title", "Foto"],
              ["imeta", "url https://example.com/x.bmp",
               "m image/bmp"]]),
            ("annotate-user fuera de rango",
             [["title", "Foto"],
              ["imeta", "url https://example.com/x.jpg",
               "m image/jpeg",
               f"annotate-user {beto.claves.publica}:1.5:0.5"]]),
            ("m suelto no espeja", base + [["m", "image/png"]]),
            ("x suelto no espeja", base + [["x", "2" * 64]]),
            ("p roto", base + [["p", "xyz"]]),
            ("g roto", base + [["g", "D1R0!"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, "foto rota", kind=20,
                              tags=tags, creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-68" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [20]})
        assert {e["id"] for e in evs} == {
            completa["id"], minima["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 68 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-68 banco Python (fotos): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
