"""Banco Python NIP-92 adjuntos imeta contra el relay Dart.

Ana publica nota kind 1 con foto completa (campos NIP-94) y
video (duration/bitrate/waveform de NIP-71), llega en vivo;
Beto perfil kind 0 con imeta de picture/banner y nota mínima
url+m sin la URL en el content. Rechazos: solo url, sin url,
dos imeta misma url, x roto, fallback igual a url, dim rota.
NIP-11 declara 92 (con 65/66 declarados).

Uso: python3 banco/nip92.py
"""
import json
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
        foto = "https://example.com/puerto.jpg"
        video = "https://example.com/puerto.mp4"
        infohash = "c" * 40

        lector.ws.enviar(["REQ", "notas", {"kinds": [1],
                                           "authors": [ana.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        nota = crear_evento(
            ana.claves, f"El puerto hoy {foto} y en video {video}",
            kind=1, creado=ahora,
            tags=[
                ["imeta",
                 f"url {foto}",
                 "m image/jpeg",
                 f"x {'a' * 64}",
                 f"ox {'b' * 64}",
                 "size 123456",
                 "dim 1920x1080",
                 f"magnet magnet:?xt=urn:btih:{infohash}",
                 f"i {infohash}",
                 "blurhash LEHV6nWB2yk8pyo0adR*.7kCMdnj",
                 f"thumb https://example.com/puerto-thumb.jpg {'d' * 64}",
                 "image https://example.com/puerto-preview.jpg",
                 "summary Puerto al atardecer",
                 "alt Barcos amarrados al atardecer",
                 "fallback https://mirror.example.com/puerto.jpg",
                 "fallback https://otro.example.com/puerto.jpg",
                 "service nip96"],
                ["imeta",
                 f"url {video}",
                 "m video/mp4",
                 f"x {'e' * 64}",
                 "dim 1280x720",
                 "duration 29.223",
                 "bitrate 2500000",
                 "waveform 0 12 40 87 40 12 0"],
                ["t", "puerto"],
            ])
        assert ana.publicar(nota)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == nota["id"], vivo
        print(f"  en vivo nota con imeta: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "notas"])

        picture = "https://example.com/avatar.jpg"
        banner = "https://example.com/banner.webp"
        perfil = crear_evento(
            beto.claves,
            json.dumps({"name": "beto", "picture": picture,
                        "banner": banner}),
            kind=0, creado=ahora + 1,
            tags=[
                ["imeta", f"url {picture}", "m image/jpeg",
                 f"x {'f' * 64}", "dim 400x400",
                 "fallback https://mirror.example.com/avatar.jpg"],
                ["imeta", f"url {banner}", "m image/webp",
                 "dim 1500x500", "alt Banner del puerto"],
            ])
        assert beto.publicar(perfil)[2] is True

        minima = crear_evento(
            beto.claves, "sin link en el texto", kind=1,
            creado=ahora + 2,
            tags=[["imeta", "url https://example.com/suelta.png",
                   "m image/png"]])
        assert beto.publicar(minima)[2] is True

        evs, _ = lector.pedir({"kinds": [0],
                               "authors": [beto.claves.publica]})
        assert {e["id"] for e in evs} == {perfil["id"]}, evs
        print("  perfil con imeta picture/banner: OK")

        base = ["imeta", "url https://example.com/x.jpg",
                "m image/jpeg", f"x {'1' * 64}"]
        invalidas = [
            ("solo url", [["imeta", "url https://example.com/x.jpg"]]),
            ("sin url", [["imeta", "m image/jpeg", f"x {'1' * 64}"]]),
            ("dos imeta misma url", [base, base]),
            ("x roto", [[e if not e.startswith("x ") else "x xyz"
                         for e in base]]),
            ("dim rota", [base + ["dim 1920*1080"]]),
            ("fallback igual a url",
             [base + ["fallback https://example.com/x.jpg"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidas):
            ev = crear_evento(ana.claves, "https://example.com/x.jpg",
                              kind=1, tags=tags, creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-92" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1], "authors": [
            ana.claves.publica, beto.claves.publica]})
        assert {e["id"] for e in evs} == {nota["id"], minima["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 92 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-92 banco Python (adjuntos imeta): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
