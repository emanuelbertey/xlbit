"""Banco Python NIP-66 contra el relay Dart.

Descubrimiento 30166 de la spec en vivo (d URL, n, N, R
con !, g, l, t, rtt-open) que reemplaza por autor+d, otro
monitor convive, anuncio 10166 (frequency/timeout/c/g), se
sirve por #d. Rechazos sin guardar: sin d, d no URL, rtt no
numérico, n desconocida, R desconocido, content no JSON;
10166 sin frequency, c en mayúscula. NIP-11 declara 65/66.

Uso: python3 banco/nip66.py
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
        monitor, otro, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())
        lector.ws.enviar(["REQ", "vivo", {"kinds": [30166, 10166]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def tags_spec(rtt):
            return [["d", "wss://some.ejemplo.com/"],
                    ["n", "clearnet"], ["N", "40"], ["N", "33"],
                    ["R", "!payment"], ["R", "auth"],
                    ["g", "ww8p1r4t8"], ["l", "en", "ISO-639-1"],
                    ["t", "nsfw"], ["rtt-open", rtt]]

        def descubrimiento(cliente, tags, ts=0, content=""):
            return crear_evento(cliente.claves, content, kind=30166,
                                creado=ahora + ts, tags=tags)

        valido = descubrimiento(
            monitor, tags_spec("234"),
            content=json.dumps({"name": "some",
                                "supported_nips": [1, 40]}))
        assert monitor.publicar(valido)[2] is True
        assert lector.ws.recibir()[2]["id"] == valido["id"]
        print("  descubrimiento 30166 en vivo")

        v2 = descubrimiento(monitor, tags_spec("90"), ts=10)
        assert monitor.publicar(v2)[2] is True
        assert lector.ws.recibir()[2]["id"] == v2["id"]
        de_otro = descubrimiento(otro, tags_spec("300"), ts=11)
        assert otro.publicar(de_otro)[2] is True
        assert lector.ws.recibir()[2]["id"] == de_otro["id"]

        anuncio = crear_evento(monitor.claves, "", kind=10166,
                               creado=ahora + 12, tags=[
                                   ["timeout", "open", "5000"],
                                   ["frequency", "3600"],
                                   ["c", "ws"], ["c", "nip11"],
                                   ["g", "ww8p1r4t8"]])
        assert monitor.publicar(anuncio)[2] is True
        assert lector.ws.recibir()[2]["id"] == anuncio["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  reemplazo por d, otro monitor y anuncio 10166")

        evs, _ = lector.pedir({"kinds": [30166],
                               "#d": ["wss://some.ejemplo.com/"]})
        assert {e["id"] for e in evs} == {v2["id"], de_otro["id"]}, evs

        invalidos = [
            ("sin d", 30166, [["n", "clearnet"]], ""),
            ("d no URL", 30166, [["d", "https://ejemplo.com"]], ""),
            ("rtt", 30166, [["d", "wss://a.ejemplo.com"],
                            ["rtt-open", "rapido"]], ""),
            ("red", 30166, [["d", "wss://a.ejemplo.com"],
                            ["n", "marte"]], ""),
            ("R", 30166, [["d", "wss://a.ejemplo.com"],
                          ["R", "!gratis"]], ""),
            ("content", 30166, [["d", "wss://a.ejemplo.com"]],
             "no json"),
            ("sin frequency", 10166, [["c", "open"]], ""),
            ("c mayúscula", 10166, [["frequency", "60"],
                                    ["c", "OPEN"]], ""),
        ]
        for i, (nombre, kind, tags, content) in enumerate(invalidos):
            ev = crear_evento(monitor.claves, content, kind=kind,
                              creado=ahora + 20 + i, tags=tags)
            ok = monitor.publicar(ev)
            assert ok[2] is False and "NIP-66" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [30166],
                               "authors": [monitor.claves.publica]})
        assert [e["id"] for e in evs] == [v2["id"]], evs
        info = info11(url)
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]
        print("  NIP-11 declara 65 y 66")
        for c in (monitor, otro, lector):
            c.cerrar()
        print("NIP-66 banco Python (monitoreo de relays): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
