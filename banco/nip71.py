"""Banco Python NIP-71 video contra el relay Dart.

Ana publica un kind 21 completo (variante mp4 + HLS con el
MIME del ejemplo de la spec + pista de audio `l es ISO-639-1
ov` con waveform, text-track, segment, origin, p, t/r; llega
en vivo), Beto un corto 22 mínimo y un direccionable 34235
que edita con el mismo `d` (reemplaza, se consulta por `#d`).
Rechazos: sin title, sin imeta, solo audio, direccionable sin
d, segment roto, p roto. NIP-11 declara 71 (con 65/66 declarados).

Uso: python3 banco/nip71.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def imeta_video(url, dim):
    return ["imeta", f"url {url}", "m video/mp4", f"x {'a' * 64}",
            f"dim {dim}", "duration 29.223", "bitrate 2500000",
            "image https://example.com/puerto-poster.jpg",
            "fallback https://mirror.example.com/puerto.mp4",
            "service nip96"]


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "videos",
                          {"kinds": [21, 22, 34235, 34236]}])
        assert lector.ws.recibir()[0] == "EOSE"

        normal = crear_evento(
            ana.claves, "El puerto en video", kind=21, creado=ahora,
            tags=[
                ["title", "Puerto al atardecer"],
                ["published_at", str(ahora)],
                ["alt", "Barcos amarrados al atardecer"],
                ["duration", "29.223"],
                imeta_video("https://example.com/puerto-1080.mp4",
                            "1920x1080"),
                ["imeta", "url https://example.com/puerto.m3u8",
                 "m application/x-mpegURL", f"x {'b' * 64}",
                 "duration 29.21"],
                ["imeta", "url https://example.com/puerto-es.mp3",
                 "m audio/mp3", f"x {'c' * 64}", "l es ISO-639-1 ov",
                 "waveform 0 12 40 87 40 12 0", "duration 29.24"],
                ["text-track", "https://example.com/puerto-es.vtt",
                 "captions", "es"],
                ["segment", "00:00:00.000", "00:00:10.500", "Llegada",
                 "https://example.com/segmento.jpg"],
                ["content-warning", "ninguno, es de prueba"],
                ["origin", "youtube", "abc123",
                 "https://youtube.com/watch?v=abc123"],
                ["p", beto.claves.publica, "wss://relay.example.com"],
                ["t", "puerto"],
                ["r", "https://example.com/puerto"],
            ])
        assert ana.publicar(normal)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == normal["id"], vivo
        print(f"  en vivo video 21: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "videos"])

        corto = crear_evento(
            beto.claves, "", kind=22, creado=ahora + 1,
            tags=[["title", "Ola"],
                  imeta_video("https://example.com/ola.mp4", "720x1280")])
        assert beto.publicar(corto)[2] is True

        def direccionable(titulo, url_video, creado):
            return crear_evento(
                beto.claves, titulo, kind=34235, creado=creado,
                tags=[["d", "puerto-2026"], ["title", titulo],
                      ["t", "puerto"], ["p", ana.claves.publica],
                      imeta_video(url_video, "1920x1080")])

        editable = direccionable(
            "Puerto", "https://example.com/puerto-v1.mp4", ahora + 2)
        assert beto.publicar(editable)[2] is True
        editado = direccionable(
            "Puerto corregido", "https://example.com/puerto-v2.mp4",
            ahora + 3)
        assert beto.publicar(editado)[2] is True

        evs, _ = lector.pedir({"kinds": [34235], "#d": ["puerto-2026"]})
        assert {e["id"] for e in evs} == {editado["id"]}, evs
        print("  direccionable 34235 reemplaza por d: OK")

        base = [["title", "Video"],
                ["imeta", "url https://example.com/x.mp4",
                 "m video/mp4", f"x {'1' * 64}"]]
        invalidos = [
            ("sin title", 21, base[1:]),
            ("sin imeta", 21, base[:1]),
            ("solo audio", 22,
             [["title", "Video"],
              ["imeta", "url https://example.com/x.mp3",
               "m audio/mp3"]]),
            ("direccionable sin d", 34235, base),
            ("segment roto", 21,
             base + [["segment", "00:00:10.000", "00:00:05.000",
                      "Mal"]]),
            ("p roto", 21, base + [["p", "xyz"]]),
        ]
        for i, (nombre, kind, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, "video roto", kind=kind,
                              tags=tags, creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-71" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [21, 22, 34235, 34236]})
        assert {e["id"] for e in evs} == {
            normal["id"], corto["id"], editado["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 71 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-71 banco Python (video): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
