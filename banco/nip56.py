"""Banco Python NIP-56 reportes kind 1984 contra el relay Dart.

Ana publica una nota; Beto la reporta (e con tipo + p), reporta
el perfil de Ana (p con tipo + L/l) y un blob (x+e+server). Un
moderador suscrito a #p de Ana los recibe en vivo; filtros #e/#x
devuelven lo guardado; la nota reportada sigue servida (sin
moderación automática). Rechazos: sin p, sin tipo, tipo
inventado, x sin e. NIP-11 declara 56 (con 65/66 declarados).

Uso: python3 banco/nip56.py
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
        ana, beto, mod = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())

        nota = crear_evento(ana.claves, "nota objetable", creado=ahora)
        assert ana.publicar(nota)[2] is True

        mod.ws.enviar(["REQ", "reportes",
                       {"kinds": [1984], "#p": [ana.claves.publica]}])
        assert mod.ws.recibir()[0] == "EOSE"

        validos = [
            ("nota", [["e", nota["id"], "illegal"],
                      ["p", ana.claves.publica]], "insulta al rey"),
            ("perfil", [["p", ana.claves.publica, "impersonation"],
                        ["L", "social.nos.ontology"],
                        ["l", "NS-nud", "social.nos.ontology"]], ""),
            ("blob", [["x", "a" * 64, "malware"],
                      ["e", nota["id"], "malware"],
                      ["p", ana.claves.publica],
                      ["server", "https://media.example/blob.bin"]],
             "blob con malware"),
        ]
        ids = []
        for i, (nombre, tags, contenido) in enumerate(validos):
            ev = crear_evento(beto.claves, contenido, kind=1984,
                              tags=tags, creado=ahora + 1 + i)
            assert beto.publicar(ev)[2] is True, nombre
            vivo = mod.ws.recibir()
            assert vivo[0] == "EVENT" and vivo[1] == "reportes", vivo
            assert vivo[2]["id"] == ev["id"], vivo
            ids.append(ev["id"])
            print(f"  en vivo reporte de {nombre}: {vivo[2]['tags']}")
        mod.ws.enviar(["CLOSE", "reportes"])

        evs, _ = mod.pedir({"kinds": [1984], "#e": [nota["id"]]})
        assert {e["id"] for e in evs} == {ids[0], ids[2]}, evs
        evs, _ = mod.pedir({"kinds": [1984], "#x": ["a" * 64]})
        assert [e["id"] for e in evs] == [ids[2]], evs
        print("  filtros #e/#x: OK")

        # Sin moderación automática: la nota sigue servida.
        evs, _ = mod.pedir({"ids": [nota["id"]]})
        assert [e["id"] for e in evs] == [nota["id"]], evs
        print("  nota reportada sigue servida")

        invalidos = [
            ("sin p", [["e", nota["id"], "spam"]]),
            ("sin tipo", [["e", nota["id"]], ["p", ana.claves.publica]]),
            ("tipo inventado", [["p", ana.claves.publica, "feo"]]),
            ("x sin e", [["x", "a" * 64, "malware"],
                         ["p", ana.claves.publica]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(beto.claves, nombre, kind=1984, tags=tags,
                              creado=ahora + 10 + i)
            ok = beto.publicar(ev)
            assert ok[2] is False and "NIP-56" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = mod.pedir({"kinds": [1984],
                            "authors": [beto.claves.publica]})
        assert len(evs) == 3, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 56 in nips and 65 in nips and 66 in nips

        ana.cerrar(); beto.cerrar(); mod.cerrar()
        print("NIP-56 banco Python (reportes kind 1984): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
