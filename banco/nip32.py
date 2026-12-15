"""Banco Python NIP-32 etiquetas kind 1985 contra el relay Dart.

Ana publica una nota; Beto la etiqueta (L/l + e/p, licencia),
asocia pubkeys a un tema #t y etiqueta sin L (ugc implícito).
Un lector suscrito a #l=MIT la recibe en vivo; filtros #L/#e
devuelven lo guardado; auto-reporte L/l en kind 1 de Ana se
filtra por #l. Rechazos: sin l, sin objetivo, l sin marca con
L presente, marca no declarada, e no hex64. NIP-11 declara 32
(con 65/66 declarados).

Uso: python3 banco/nip32.py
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
        ana, beto, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())

        nota = crear_evento(ana.claves, "nota a etiquetar", creado=ahora)
        assert ana.publicar(nota)[2] is True

        lector.ws.enviar(["REQ", "etiquetas",
                          {"kinds": [1985], "#l": ["MIT"]}])
        assert lector.ws.recibir()[0] == "EOSE"

        validos = [
            ("licencia", [["L", "license"], ["l", "MIT", "license"],
                          ["e", nota["id"]],
                          ["p", ana.claves.publica]], "licencia MIT"),
            ("tema", [["L", "#t"], ["l", "permies", "#t"],
                      ["p", ana.claves.publica],
                      ["p", beto.claves.publica]], ""),
            ("ugc", [["l", "favorito"], ["e", nota["id"]]], ""),
        ]
        ids = []
        for i, (nombre, tags, contenido) in enumerate(validos):
            ev = crear_evento(beto.claves, contenido, kind=1985,
                              tags=tags, creado=ahora + 1 + i)
            assert beto.publicar(ev)[2] is True, nombre
            if nombre == "licencia":
                vivo = lector.ws.recibir()
                assert vivo[0] == "EVENT" and vivo[1] == "etiquetas", vivo
                assert vivo[2]["id"] == ev["id"], vivo
                print(f"  en vivo etiqueta licencia: {vivo[2]['tags']}")
            ids.append(ev["id"])
        lector.ws.enviar(["CLOSE", "etiquetas"])

        evs, _ = lector.pedir({"kinds": [1985], "#L": ["license"]})
        assert [e["id"] for e in evs] == [ids[0]], evs
        evs, _ = lector.pedir({"kinds": [1985], "#e": [nota["id"]]})
        assert {e["id"] for e in evs} == {ids[0], ids[2]}, evs
        print("  filtros #L/#e: OK")

        # Auto-reporte: kind 1 con L/l ISO-639-1.
        auto = crear_evento(ana.claves, "Beautiful day in Milan!",
                            tags=[["L", "ISO-639-1"],
                                  ["l", "en", "ISO-639-1"]],
                            creado=ahora + 5)
        assert ana.publicar(auto)[2] is True
        evs, _ = lector.pedir({"kinds": [1], "#l": ["en"]})
        assert [e["id"] for e in evs] == [auto["id"]], evs
        print("  auto-reporte kind 1 por #l: OK")

        invalidos = [
            ("sin l", [["L", "license"], ["e", nota["id"]]]),
            ("sin objetivo", [["L", "license"],
                              ["l", "MIT", "license"]]),
            ("l sin marca con L", [["L", "license"], ["l", "MIT"],
                                   ["e", nota["id"]]]),
            ("marca no declarada", [["L", "license"],
                                    ["l", "MIT", "otra"],
                                    ["e", nota["id"]]]),
            ("e no hex64", [["l", "x"], ["e", "xyz"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(beto.claves, nombre, kind=1985, tags=tags,
                              creado=ahora + 10 + i)
            ok = beto.publicar(ev)
            assert ok[2] is False and "NIP-32" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1985],
                               "authors": [beto.claves.publica]})
        assert len(evs) == 3, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 32 in nips and 65 in nips and 66 in nips

        ana.cerrar(); beto.cerrar(); lector.cerrar()
        print("NIP-32 banco Python (etiquetas kind 1985): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
