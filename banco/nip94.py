"""Banco Python NIP-94 metadata de archivos contra el relay Dart.

Ana publica kind 1063 completo (url/m/x/ox/size/dim/magnet/i/
blurhash/thumb/image/summary/alt/fallback/service, llega en
vivo), Beto uno mínimo (solo los cuatro obligatorios);
consultas por #x/#m/#i. Rechazos: sin ox, MIME en mayúscula,
x roto, dim rota, fallback igual a url, size roto. NIP-11
declara 94 (con 65/66 declarados).

Uso: python3 banco/nip94.py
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
        hash_archivo = "a" * 64
        infohash = "c" * 40

        lector.ws.enviar(["REQ", "archivos", {"kinds": [1063],
                                              "authors": [ana.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        completo = crear_evento(
            ana.claves, "Foto del puerto", kind=1063, creado=ahora,
            tags=[
                ["url", "https://example.com/puerto.jpg"],
                ["m", "image/jpeg"],
                ["x", hash_archivo],
                ["ox", "b" * 64],
                ["size", "123456"],
                ["dim", "1920x1080"],
                ["magnet", f"magnet:?xt=urn:btih:{infohash}"],
                ["i", infohash],
                ["blurhash", "LEHV6nWB2yk8pyo0adR*.7kCMdnj"],
                ["thumb", "https://example.com/puerto-thumb.jpg",
                 "d" * 64],
                ["image", "https://example.com/puerto-preview.jpg"],
                ["summary", "Puerto al atardecer"],
                ["alt", "Barcos amarrados al atardecer"],
                ["fallback", "https://mirror.example.com/puerto.jpg"],
                ["service", "nip96"],
            ])
        assert ana.publicar(completo)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == completo["id"], vivo
        print(f"  en vivo archivo: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "archivos"])

        minimo = crear_evento(
            beto.claves, "", kind=1063, creado=ahora + 1, tags=[
                ["url", "https://example.com/notas.txt"],
                ["m", "text/plain; charset=utf-8"],
                ["x", "e" * 64],
                ["ox", "e" * 64],
            ])
        assert beto.publicar(minimo)[2] is True

        for filtro in ({"kinds": [1063], "#x": [hash_archivo],
                        "authors": [ana.claves.publica]},
                       {"kinds": [1063], "#m": ["image/jpeg"],
                        "authors": [ana.claves.publica]},
                       {"kinds": [1063], "#i": [infohash],
                        "authors": [ana.claves.publica]}):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == {completo["id"]}, (filtro, evs)
        print("  consultas #x/#m/#i: OK")

        base = [["url", "https://example.com/x.bin"],
                ["m", "application/octet-stream"],
                ["x", "f" * 64], ["ox", "f" * 64]]
        invalidas = [
            ("sin ox", [t for t in base if t[0] != "ox"]),
            ("m en mayúscula",
             [[t[0], "Image/JPEG"] if t[0] == "m" else t for t in base]),
            ("x roto",
             [[t[0], "xyz"] if t[0] == "x" else t for t in base]),
            ("dim rota", base + [["dim", "1920*1080"]]),
            ("size roto", base + [["size", "12.5"]]),
            ("fallback igual a url",
             base + [["fallback", "https://example.com/x.bin"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidas):
            ev = crear_evento(ana.claves, "x", kind=1063, tags=tags,
                              creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-94" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1063], "authors": [
            ana.claves.publica, beto.claves.publica]})
        assert {e["id"] for e in evs} == {completo["id"], minimo["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 94 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-94 banco Python (metadata kind 1063): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
