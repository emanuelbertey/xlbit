"""Banco Python NIP-CC contra el relay Dart.

Geocaching: el dueño publica el tesoro 37516 del ejemplo
de la spec (geohashes g en prefijos, D/T/S, hint, image,
relay preferido r ws(s), verification) y lo edita; una
buscadora deja log encontrado 7516 verificado con el 7517
embebido firmado por la clave de verificación (finder =
autora, naddr = el tesoro), otro deja log dnf 1111 y la
colección 37517 agrupa el tesoro. Rechazos sin guardar:
37516 sin name/g, D fuera de rango, geohash no prefijo,
dos mission, first-to-find sin verification, F sin
first-to-find; 7516 prueba de otro finder; 1111 archived
ajeno; 37517 theme desconocido. NIP-11 declara CC en
extensiones (con 65/66 declarados).

Uso: python3 banco/nipcc.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from nip19 import codificar, tlv  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def npub(cliente):
    return codificar("npub", bytes.fromhex(cliente.claves.publica))


def naddr(d, autor_hex, kind):
    return codificar("naddr", tlv(0, d.encode())
                     + tlv(2, bytes.fromhex(autor_hex))
                     + tlv(3, kind.to_bytes(4, "big")))


def main():
    proc, url = arrancar_relay()
    try:
        duenio, buscadora = Cliente(url), Cliente(url)
        otro, lector = Cliente(url), Cliente(url)
        verificacion = Cliente(url)  # solo aporta su clave
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {"kinds": [37516, 7516]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def tags_tesoro(nombre):
            return [["d", "first-treasure-1748619568668"],
                    ["name", nombre],
                    ["g", "u4x"], ["g", "u4xs"], ["g", "u4xsu"],
                    ["g", "u4xsu6"], ["g", "u4xsu6r"],
                    ["g", "u4xsu6ry"], ["g", "u4xsu6ryb"],
                    ["D", "1"], ["T", "1"], ["S", "small"],
                    ["t", "traditional"],
                    ["hint", "In the branches"],
                    ["image", "https://blossom.primal.net/ej.jpg"],
                    ["r", "wss://relay.example"],
                    ["verification", verificacion.claves.publica]]

        tesoro = crear_evento(duenio.claves, "The first treasure!",
                              kind=37516, creado=ahora,
                              tags=tags_tesoro("First Treasure"))
        assert duenio.publicar(tesoro)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == tesoro["id"], m
        print("  tesoro 37516 en vivo")

        tesoro2 = crear_evento(duenio.claves, "The first treasure!",
                               kind=37516, creado=ahora + 10,
                               tags=tags_tesoro("First Treasure (v2)"))
        assert duenio.publicar(tesoro2)[2] is True
        assert lector.ws.recibir()[2]["id"] == tesoro2["id"]
        print("  edición 37516 reemplaza por d")

        coord = (f"37516:{duenio.claves.publica}:"
                 "first-treasure-1748619568668")
        destino = naddr("first-treasure-1748619568668",
                        duenio.claves.publica, 37516)
        prueba = crear_evento(
            verificacion.claves,
            f"Geocache verification for {npub(buscadora)}",
            kind=7517, creado=ahora + 11,
            tags=[["a", f"{buscadora.claves.publica}:{destino}"]])
        assert buscadora.publicar(prueba)[2] is True
        log = crear_evento(
            buscadora.claves, "Found it! Great hiding spot.",
            kind=7516, creado=ahora + 12,
            tags=[["a", coord],
                  ["verification", json.dumps(prueba)]])
        assert buscadora.publicar(log)[2] is True
        assert lector.ws.recibir()[2]["id"] == log["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  log 7516 verificado con 7517 embebido en vivo")

        def tags_log(tipo):
            return [["A", coord], ["K", "37516"],
                    ["P", duenio.claves.publica],
                    ["a", coord], ["k", "37516"],
                    ["p", duenio.claves.publica], ["t", tipo]]

        dnf = crear_evento(otro.claves, "No lo encontré.",
                           kind=1111, creado=ahora + 13,
                           tags=tags_log("dnf"))
        assert otro.publicar(dnf)[2] is True
        coleccion = crear_evento(
            otro.claves, "Explore!", kind=37517,
            creado=ahora + 14,
            tags=[["d", "ren-fest-hunt"],
                  ["title", "Texas Ren Fest Treasure Hunt"],
                  ["g", "u4x"], ["g", "u4xs"],
                  ["theme", "adventure"], ["map", "adventure"],
                  ["a", coord]])
        assert otro.publicar(coleccion)[2] is True
        print("  log dnf 1111 y colección 37517")

        evs, _ = lector.pedir({"kinds": [37516], "#g": ["u4xsu6ry"]})
        assert [e["id"] for e in evs] == [tesoro2["id"]], evs
        evs, _ = lector.pedir({"kinds": [7516], "#a": [coord]})
        assert [e["id"] for e in evs] == [log["id"]], evs
        evs, _ = lector.pedir({"kinds": [37517], "#a": [coord]})
        assert [e["id"] for e in evs] == [coleccion["id"]], evs
        print("  tesoro/log/colección por REQ #g/#a")

        def sin(nombre):
            return [t for t in tags_tesoro("X") if t[0] != nombre]

        prueba_otro = crear_evento(
            verificacion.claves,
            f"Geocache verification for {npub(otro)}",
            kind=7517, creado=ahora + 15,
            tags=[["a", f"{otro.claves.publica}:{destino}"]])
        invalidos = [
            ("37516 sin name", duenio, 37516, "", sin("name")),
            ("37516 sin g", duenio, 37516, "", sin("g")),
            ("37516 D fuera de rango", duenio, 37516, "",
             [["D", "6"] if t[0] == "D" else t
              for t in tags_tesoro("X")]),
            ("37516 geohash no prefijo", duenio, 37516, "",
             sin("g") + [["g", "u4x"], ["g", "ezjmg"]]),
            ("37516 dos mission", duenio, 37516, "",
             tags_tesoro("X") + [["mission", "una"],
                                 ["mission", "otra"]]),
            ("37516 first-to-find sin verification", duenio,
             37516, "", sin("verification")
             + [["n", "first-to-find"]]),
            ("37516 F sin first-to-find", duenio, 37516, "",
             tags_tesoro("X") + [["F", buscadora.claves.publica]]),
            ("7516 prueba de otro finder", buscadora, 7516,
             "Found!", [["a", coord],
                        ["verification", json.dumps(prueba_otro)]]),
            ("1111 archived ajeno", otro, 1111, "retiro",
             tags_log("archived")),
            ("37517 theme desconocido", otro, 37517, "",
             [["d", "coleccion-x"], ["title", "X"],
              ["theme", "neon"], ["a", coord]]),
        ]
        for i, (nombre, cliente, kind, content, tags) in \
                enumerate(invalidos):
            ev = crear_evento(cliente.claves, content, kind=kind,
                              creado=ahora + 100 + i, tags=tags)
            ok = cliente.publicar(ev)
            assert ok[2] is False and "NIP-CC" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [37516]})
        assert [e["id"] for e in evs] == [tesoro2["id"]], evs
        print("  guardado solo el tesoro válido")

        info = info11(url)
        print(f"  supported_nip_extensions: "
              f"{info['supported_nip_extensions']}")
        assert "CC" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (duenio, buscadora, otro, lector, verificacion):
            c.cerrar()
        print("NIP-CC banco Python (geocaching): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
