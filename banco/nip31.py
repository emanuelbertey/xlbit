"""Banco Python NIP-31 contra el relay Dart.

Tag alt con resumen legible en un kind custom (7777) en
vivo y por REQ tal cual; sin alt entra igual (SHOULD del
cliente, spec unrecommended) y resumen largo también.
Rechazos sin guardar: alt duplicado, sin valor, tercer
elemento, vacío, solo espacios y con control. NIP-11
declara 31 (con 65/66 declarados).

Uso: python3 banco/nip31.py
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

        lector.ws.enviar(["REQ", "vivo", {"kinds": [7777]}])
        assert lector.ws.recibir()[0] == "EOSE"

        con_alt = crear_evento(
            ana.claves, '{"jugada":"e4"}', kind=7777,
            tags=[["alt", "Partida de ajedrez: Ana jugó e4"]],
            creado=ahora)
        assert ana.publicar(con_alt)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == con_alt["id"], m
        assert ["alt", "Partida de ajedrez: Ana jugó e4"] in \
            m[2]["tags"], m
        print("  kind custom con alt en vivo")

        sin_alt = crear_evento(
            beto.claves, '{"jugada":"e5"}', kind=7777,
            creado=ahora + 1)
        assert beto.publicar(sin_alt)[2] is True
        assert lector.ws.recibir()[2]["id"] == sin_alt["id"]

        largo = crear_evento(
            ana.claves, "{}", kind=7777,
            tags=[["alt", "Resumen " + "muy " * 100 + "largo"]],
            creado=ahora + 2)
        assert ana.publicar(largo)[2] is True
        assert lector.ws.recibir()[2]["id"] == largo["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  sin alt y alt largo entran igual")

        evs, _ = lector.pedir({"kinds": [7777]})
        assert {e["id"] for e in evs} == {
            con_alt["id"], sin_alt["id"], largo["id"]}, evs

        invalidos = [
            ("alt duplicado", [["alt", "uno"], ["alt", "dos"]]),
            ("alt sin valor", [["alt"]]),
            ("tercer elemento", [["alt", "resumen", "extra"]]),
            ("alt vacío", [["alt", ""]]),
            ("alt solo espacios", [["alt", "   "]]),
            ("alt con control", [["alt", "resumen\tcon tab"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(
                ana.claves, "{}", kind=7777, tags=tags,
                creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-31" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [7777]})
        assert {e["id"] for e in evs} == {
            con_alt["id"], sin_alt["id"], largo["id"]}, evs
        print("  los inválidos no se guardaron")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 31 in info["supported_nips"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-31 banco Python (resumen alt): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
