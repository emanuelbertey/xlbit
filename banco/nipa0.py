"""Banco Python NIP-A0 contra el relay Dart.

Mensajes de voz: raíz kind 1222 del ejemplo de la spec
(content URL .mp4 + imeta url/waveform/duration), voz sin
imeta con t/g y respuesta kind 1244 con estructura NIP-22
(primer nivel raíz=padre y anidada sobre otra 1244), en
vivo y por REQ; hilo por #E, directas por #e. Rechazos sin
guardar: content que no es URL directa, imeta de otro
audio o con m no de audio, 1244 sin raíz/padre/K/P, padre
ajeno que no es voz ni comentario. NIP-11 declara A0 en
supported_nip_extensions (65/66 no).

Uso: python3 banco/nipa0.py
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

        lector.ws.enviar(["REQ", "vivo", {"kinds": [1222, 1244]}])
        assert lector.ws.recibir()[0] == "EOSE"

        url_raiz = ("https://blossom.primal.net/"
                    "5fe7df0e46ee6b14b5a8b8b92939e84e3ca5e3950eb6"
                    "30299742325d5ed9891b.mp4")
        raiz = crear_evento(
            ana.claves, url_raiz, kind=1222, creado=ahora, tags=[[
                "imeta",
                f"url {url_raiz}",
                "m audio/mp4",
                "waveform 0 7 35 8 100 100 49 8 4 16 8 10 7 2 20 10",
                "duration 8",
            ]])
        assert ana.publicar(raiz)[2] is True
        m = lector.ws.recibir()
        assert m[2]["id"] == raiz["id"] and m[2]["content"] == url_raiz

        simple = crear_evento(
            beto.claves, "https://example.com/voz.ogg", kind=1222,
            creado=ahora + 1,
            tags=[["t", "saludo"], ["g", "u4pruydqqvj"]])
        assert beto.publicar(simple)[2] is True
        assert lector.ws.recibir()[2]["id"] == simple["id"]

        pub_ana = ana.claves.publica
        pub_beto = beto.claves.publica
        respuesta = crear_evento(
            beto.claves, "https://example.com/respuesta.m4a",
            kind=1244, creado=ahora + 2, tags=[
                ["E", raiz["id"], "", pub_ana],
                ["K", "1222"],
                ["P", pub_ana],
                ["e", raiz["id"], "", pub_ana],
                ["k", "1222"],
                ["p", pub_ana],
            ])
        assert beto.publicar(respuesta)[2] is True
        assert lector.ws.recibir()[2]["id"] == respuesta["id"]

        anidada = crear_evento(
            ana.claves, "https://example.com/otra.m4a", kind=1244,
            creado=ahora + 3, tags=[
                ["E", raiz["id"], "", pub_ana],
                ["K", "1222"],
                ["P", pub_ana],
                ["e", respuesta["id"], "", pub_beto],
                ["k", "1244"],
                ["p", pub_beto],
                ["imeta", "url https://example.com/otra.m4a",
                 "duration 3"],
            ])
        assert ana.publicar(anidada)[2] is True
        assert lector.ws.recibir()[2]["id"] == anidada["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  en vivo: raíz spec, simple, respuesta y anidada")

        evs, _ = lector.pedir({"kinds": [1244], "#E": [raiz["id"]]})
        assert {e["id"] for e in evs} == {respuesta["id"],
                                          anidada["id"]}, evs
        evs, _ = lector.pedir({"kinds": [1244], "#e": [raiz["id"]]})
        assert [e["id"] for e in evs] == [respuesta["id"]], evs
        evs, _ = lector.pedir({"kinds": [1222, 1244]})
        assert {e["id"] for e in evs} == {
            raiz["id"], simple["id"], respuesta["id"],
            anidada["id"]}, evs
        print("  REQ #E hilo: 2; #e directas: 1; kinds: 4")

        invalidos = [
            ("content texto", 1222, "escuchá esto", []),
            ("content vacío", 1222, "", []),
            ("content URL con texto", 1222,
             "mirá https://example.com/voz.m4a", []),
            ("content no http", 1222,
             "ftp://example.com/voz.m4a", []),
            ("imeta de otro audio", 1222,
             "https://example.com/voz.m4a",
             [["imeta", "url https://example.com/otro.m4a",
               "duration 3"]]),
            ("imeta m de imagen", 1222,
             "https://example.com/voz.m4a",
             [["imeta", "url https://example.com/voz.m4a",
               "m image/jpeg"]]),
            ("1244 sin raíz", 1244, "https://example.com/r.m4a",
             [["e", raiz["id"], "", pub_ana], ["k", "1222"],
              ["p", pub_ana]]),
            ("1244 sin padre", 1244, "https://example.com/r.m4a",
             [["E", raiz["id"], "", pub_ana], ["K", "1222"],
              ["P", pub_ana]]),
            ("1244 sin K", 1244, "https://example.com/r.m4a",
             [["E", raiz["id"], "", pub_ana], ["P", pub_ana],
              ["e", raiz["id"], "", pub_ana], ["k", "1222"],
              ["p", pub_ana]]),
            ("1244 sin P", 1244, "https://example.com/r.m4a",
             [["E", raiz["id"]], ["K", "1222"],
              ["e", raiz["id"], "", pub_ana], ["k", "1222"],
              ["p", pub_ana]]),
            ("1244 padre nota ajena", 1244,
             "https://example.com/r.m4a",
             [["E", raiz["id"], "", pub_ana], ["K", "1222"],
              ["P", pub_ana], ["e", simple["id"], "", pub_beto],
              ["k", "1"], ["p", pub_beto]]),
            ("1244 e no hex64", 1244, "https://example.com/r.m4a",
             [["E", raiz["id"], "", pub_ana], ["K", "1222"],
              ["P", pub_ana], ["e", "no-es-id"], ["k", "1222"],
              ["p", pub_ana]]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=kind,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-A0" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1222, 1244]})
        assert {e["id"] for e in evs} == {
            raiz["id"], simple["id"], respuesta["id"],
            anidada["id"]}, evs
        print("  guardados solo los 4 válidos")

        info = info11(url)
        ext = info["supported_nip_extensions"]
        print(f"  supported_nip_extensions: {ext}")
        assert "A0" in ext
        assert 65 not in info["supported_nips"]
        assert 66 not in info["supported_nips"]

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-A0 banco Python (voz 1222/1244): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
