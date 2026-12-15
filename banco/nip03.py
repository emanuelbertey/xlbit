"""Banco Python NIP-03 contra el relay Dart.

Atestación OpenTimestamps kind 1040: se arma un .ots con
la estructura real (magia, versión 1, digest sha256 = id
sellado, append/sha256 y atestación de Bitcoin) y entra
en vivo, se sirve por #e/#k; con pendiente además de
Bitcoin también entra (SHOULD). Rechazos sin guardar:
sin e/k, digest de otro evento, solo pendiente, base64
que no es .ots, árbol truncado. NIP-11 declara 3
(con 65/66 declarados).

Uso: python3 banco/nip03.py
"""
import base64
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

MAGIA = bytes.fromhex(
    "004f70656e54696d657374616d7073000050726f6f6600"
    "bf89e2e884e89294")


def varuint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v == 0:
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def varbytes(datos):
    return varuint(len(datos)) + datos


def bitcoin(altura):
    return (b"\x00" + bytes.fromhex("0588960d73d71901")
            + varbytes(varuint(altura)))


def pendiente(uri):
    return (b"\x00" + bytes.fromhex("83dfe30d2ef90c8e")
            + varbytes(varbytes(uri.encode())))


def ots(id_hex, arbol=None, digest=None):
    if arbol is None:
        arbol = b"\xf0" + varbytes(b"\xab" * 32) + b"\x08" + bitcoin(810391)
    crudo = (MAGIA + varuint(1) + b"\x08"
             + (digest or bytes.fromhex(id_hex)) + arbol)
    return base64.b64encode(crudo).decode()


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        nota = crear_evento(ana.claves, "esto existía en el bloque 810391",
                            kind=1, creado=ahora, tags=[])
        assert ana.publicar(nota)[2] is True

        lector.ws.enviar(["REQ", "vivo", {"kinds": [1040]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def en_vivo(autor, ev):
            assert autor.publicar(ev)[2] is True, ev
            m = lector.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            return ev

        sello = en_vivo(beto, crear_evento(
            beto.claves, ots(nota["id"]), kind=1040, creado=ahora + 1,
            tags=[["e", nota["id"], "wss://relay.example"], ["k", "1"]]))
        con_pendiente = en_vivo(ana, crear_evento(
            ana.claves,
            ots(nota["id"], arbol=b"\xff"
                + pendiente("https://alice.btc.calendar.opentimestamps.org")
                + bitcoin(810391)),
            kind=1040, creado=ahora + 2,
            tags=[["e", nota["id"]], ["k", "1"]]))
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  sello y sello con pendiente en vivo")

        evs, _ = lector.pedir({"kinds": [1040], "#e": [nota["id"]]})
        assert {e["id"] for e in evs} == {sello["id"], con_pendiente["id"]}, evs
        evs, _ = lector.pedir({"kinds": [1040], "#k": ["1"]})
        assert {e["id"] for e in evs} == {sello["id"], con_pendiente["id"]}, evs
        print("  REQ #e y #k")

        bueno = ots(nota["id"])
        invalidos = [
            ("sin e", bueno, [["k", "1"]]),
            ("sin k", bueno, [["e", nota["id"]]]),
            ("digest de otro evento",
             ots(nota["id"], digest=bytes.fromhex(sello["id"])),
             [["e", nota["id"]], ["k", "1"]]),
            ("solo pendiente",
             ots(nota["id"], arbol=pendiente(
                 "https://alice.btc.calendar.opentimestamps.org")),
             [["e", nota["id"]], ["k", "1"]]),
            ("base64 que no es .ots",
             base64.b64encode(b"hola").decode(),
             [["e", nota["id"]], ["k", "1"]]),
            ("árbol truncado",
             base64.b64encode(base64.b64decode(bueno)[:70]).decode(),
             [["e", nota["id"]], ["k", "1"]]),
        ]
        for i, (nombre, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=1040,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-03" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1040]})
        assert {e["id"] for e in evs} == {sello["id"], con_pendiente["id"]}, evs
        print("  guardados solo los válidos")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 3 in info["supported_nips"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-03 banco Python (atestación OTS): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
