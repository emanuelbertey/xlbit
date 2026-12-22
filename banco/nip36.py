"""Banco Python NIP-36 contra el relay Dart.

Content-warning: nota del ejemplo de la spec (t + L/l de
NIP-32 + aviso con motivo), nota con aviso sin motivo y
artículo 30023 con aviso, en vivo y por REQ; la calificación
se filtra por #L/#l; nota sin aviso entra igual (esconder es
del cliente). Rechazos sin guardar: aviso duplicado, tercer
elemento, motivo vacío o solo espacios. NIP-11 declara 36
(con 65/66 declarados).

Uso: python3 banco/nip36.py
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

        autores = [ana.claves.publica, beto.claves.publica]
        lector.ws.enviar(["REQ", "vivo",
                         {"kinds": [1, 30023], "authors": autores}])
        assert lector.ws.recibir()[0] == "EOSE"

        ejemplo = crear_evento(
            ana.claves, "contenido sensible #hastag\n", kind=1,
            creado=ahora, tags=[
                ["t", "hastag"],
                ["L", "content-warning"],
                ["l", "reason", "content-warning"],
                ["L", "social.nos.ontology"],
                ["l", "NS-nud", "social.nos.ontology"],
                ["content-warning", "motivo de prueba"],
            ])
        assert ana.publicar(ejemplo)[2] is True
        m = lector.ws.recibir()
        assert m[2]["id"] == ejemplo["id"], m
        assert ["content-warning", "motivo de prueba"] in m[2]["tags"]

        sin_motivo = crear_evento(
            beto.claves, "esto se esconde hasta aprobar", kind=1,
            creado=ahora + 1, tags=[["content-warning"]])
        assert beto.publicar(sin_motivo)[2] is True
        assert lector.ws.recibir()[2]["id"] == sin_motivo["id"]

        articulo = crear_evento(
            ana.claves, "artículo con aviso", kind=30023,
            creado=ahora + 2, tags=[
                ["d", "con-aviso"],
                ["title", "Con aviso"],
                ["content-warning", "spoilers del final"],
            ])
        assert ana.publicar(articulo)[2] is True
        assert lector.ws.recibir()[2]["id"] == articulo["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  en vivo: ejemplo spec, sin motivo y artículo 30023")

        comun = crear_evento(beto.claves, "nota común", kind=1,
                             creado=ahora + 3)
        assert beto.publicar(comun)[2] is True

        evs, _ = lector.pedir({"kinds": [1, 30023], "authors": autores})
        assert {e["id"] for e in evs} == {
            ejemplo["id"], sin_motivo["id"], articulo["id"],
            comun["id"]}, evs
        evs, _ = lector.pedir({"kinds": [1], "authors": autores,
                               "#L": ["content-warning"]})
        assert [e["id"] for e in evs] == [ejemplo["id"]], evs
        evs, _ = lector.pedir({"kinds": [1], "authors": autores,
                               "#l": ["reason"]})
        assert [e["id"] for e in evs] == [ejemplo["id"]], evs
        print("  REQ kinds 1/30023: 4; por #L/#l solo el ejemplo")

        invalidos = [
            ("aviso duplicado",
             [["content-warning", "uno"],
              ["content-warning", "dos"]]),
            ("aviso duplicado sin motivo",
             [["content-warning"], ["content-warning"]]),
            ("tercer elemento",
             [["content-warning", "motivo", "extra"]]),
            ("motivo vacío", [["content-warning", ""]]),
            ("motivo solo espacios", [["content-warning", "   "]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, "aviso roto", kind=1,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-36" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1, 30023], "authors": autores})
        assert {e["id"] for e in evs} == {
            ejemplo["id"], sin_motivo["id"], articulo["id"],
            comun["id"]}, evs
        print("  guardados solo los 4 válidos")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 36 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-36 banco Python (content-warning): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
