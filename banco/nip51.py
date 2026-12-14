"""Banco Python NIP-51 listas contra el relay Dart.

Ana publica mute list 10000 (p/t/word + privados cifrados en
content) y la reemplaza; bookmark sets 30003 que coexisten por
`d` y se actualizan sin pisarse; un lector suscrito por `#d`
recibe en vivo el follow set 30000; DM relays 10050 y kind mute
set 30007 (d=kind). Rechazos: set sin d, ítem fuera de lugar,
relay no ws, privados en texto plano. NIP-11 declara 51 y no 65
(kind 10002/NIP-65 excluido por orden de Emanuel).

Uso: python3 banco/nip51.py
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
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        nota = crear_evento(beto.claves, "nota guardable", kind=1,
                            creado=ahora)
        assert beto.publicar(nota)[2] is True

        mute1 = crear_evento(
            ana.claves, "QmxvYiBjaWZyYWRvIE5JUC00NA==", kind=10000,
            creado=ahora + 1,
            tags=[["p", beto.claves.publica], ["t", "spam"],
                  ["word", "cripto"], ["e", nota["id"]]])
        assert ana.publicar(mute1)[2] is True
        mute2 = crear_evento(ana.claves, "", kind=10000,
                             creado=ahora + 2, tags=[["t", "spam"]])
        assert ana.publicar(mute2)[2] is True
        evs, _ = lector.pedir({"authors": [ana.claves.publica],
                               "kinds": [10000]})
        print(f"  mute vigente: {[e['id'][:8] for e in evs]}")
        assert [e["id"] for e in evs] == [mute2["id"]], evs

        dm = crear_evento(
            ana.claves, "", kind=10050, creado=ahora + 3,
            tags=[["relay", "wss://relay.example.com"]])
        assert ana.publicar(dm)[2] is True

        coord = f"30023:{beto.claves.publica}:mate"
        lecturas = crear_evento(
            ana.claves, "", kind=30003, creado=ahora + 4,
            tags=[["d", "lecturas"], ["title", "Para leer"],
                  ["e", nota["id"]], ["a", coord]])
        otros = crear_evento(
            ana.claves, "", kind=30003, creado=ahora + 5,
            tags=[["d", "otros"], ["e", nota["id"]]])
        assert ana.publicar(lecturas)[2] is True
        assert ana.publicar(otros)[2] is True
        lecturas2 = crear_evento(
            ana.claves, "", kind=30003, creado=ahora + 6,
            tags=[["d", "lecturas"], ["a", coord]])
        assert ana.publicar(lecturas2)[2] is True
        evs, _ = lector.pedir({"authors": [ana.claves.publica],
                               "kinds": [30003]})
        assert {e["id"] for e in evs} == {lecturas2["id"],
                                          otros["id"]}, evs
        evs, _ = lector.pedir({"kinds": [30003], "#d": ["lecturas"]})
        assert [e["id"] for e in evs] == [lecturas2["id"]], evs

        lector.ws.enviar(["REQ", "amigos",
                          {"kinds": [30000], "#d": ["amigos"]}])
        assert lector.ws.recibir()[0] == "EOSE"
        amigos = crear_evento(
            ana.claves, "", kind=30000, creado=ahora + 7,
            tags=[["d", "amigos"], ["title", "Amigos"],
                  ["p", beto.claves.publica]])
        assert ana.publicar(amigos)[2] is True
        m = lector.ws.recibir()
        print(f"  en vivo #d=amigos: {m[2]['kind']} {m[2]['id'][:8]}")
        assert m[0] == "EVENT" and m[2]["id"] == amigos["id"], m
        lector.ws.enviar(["CLOSE", "amigos"])

        mute_kind = crear_evento(
            ana.claves, "", kind=30007, creado=ahora + 8,
            tags=[["d", "1"], ["p", beto.claves.publica]])
        assert ana.publicar(mute_kind)[2] is True

        rotos = [
            crear_evento(ana.claves, "", kind=30000, creado=ahora + 10,
                         tags=[["p", beto.claves.publica]]),
            crear_evento(ana.claves, "", kind=10003, creado=ahora + 11,
                         tags=[["p", beto.claves.publica]]),
            crear_evento(ana.claves, "", kind=30002, creado=ahora + 12,
                         tags=[["d", "mis-relays"],
                               ["relay", "https://relay.example.com"]]),
            crear_evento(
                ana.claves,
                json.dumps([["p", beto.claves.publica]]),
                kind=10000, creado=ahora + 13, tags=[]),
        ]
        for roto in rotos:
            ok = ana.publicar(roto)
            assert ok[2] is False and "NIP-51" in ok[3], ok

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 51 in info["supported_nips"], info
        assert 65 not in info["supported_nips"], info

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-51 banco Python (mute reemplazable, sets por d, "
              "en vivo #d, rechazos): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
