"""Banco Python NIP-18 reposts contra el relay Dart.

Ana publica una nota; un lector se suscribe a kind 6/16 #e de la
nota y recibe en vivo el repost kind 6 de Beto con el JSON embebido.
Kind 6 con content vacío, kind 16 genérico de un artículo 30023 con
k/a, quote repost kind 1 con tag q (REQ #q), y rechazos: sin e,
e roto, URL de relay trucha, embebido distinto del tag e, kind 6 de
no-kind-1, kind 16 de kind 1, kind 16 de direccionable sin a ni
JSON, q roto. NIP-11 declara 18.

Uso: python3 banco/nip18.py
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

        nota = crear_evento(ana.claves, "nota para repostear",
                            creado=ahora)
        assert ana.publicar(nota)[2] is True

        lector.ws.enviar(["REQ", "reposts",
                          {"kinds": [6, 16], "#e": [nota["id"]]}])
        assert lector.ws.recibir()[0] == "EOSE"

        repost = crear_evento(
            beto.claves, json.dumps(nota), kind=6, creado=ahora + 1,
            tags=[["e", nota["id"], url], ["p", ana.claves.publica]])
        assert beto.publicar(repost)[2] is True
        m = lector.ws.recibir()
        print(f"  en vivo #e: kind {m[2]['kind']} id {m[2]['id'][:8]}…")
        assert m[0] == "EVENT" and m[2]["id"] == repost["id"], m
        lector.ws.enviar(["CLOSE", "reposts"])

        vacio = crear_evento(
            beto.claves, "", kind=6, creado=ahora + 2,
            tags=[["e", nota["id"], url], ["p", ana.claves.publica]])
        assert beto.publicar(vacio)[2] is True

        evs, _ = lector.pedir({"kinds": [6], "#e": [nota["id"]]})
        assert {e["id"] for e in evs} == {repost["id"], vacio["id"]}, evs
        print(f"  REQ #e: {len(evs)} reposts kind 6")

        articulo = crear_evento(
            ana.claves, "# Mate", kind=30023, creado=ahora + 3,
            tags=[["d", "mate"], ["title", "Mate"]])
        assert ana.publicar(articulo)[2] is True
        coord = f"30023:{ana.claves.publica}:mate"
        generico = crear_evento(
            beto.claves, json.dumps(articulo), kind=16,
            creado=ahora + 4,
            tags=[["e", articulo["id"], url],
                  ["p", ana.claves.publica],
                  ["k", "30023"], ["a", coord]])
        assert beto.publicar(generico)[2] is True
        evs, _ = lector.pedir({"kinds": [16], "#a": [coord]})
        assert [e["id"] for e in evs] == [generico["id"]], evs
        evs, _ = lector.pedir({"kinds": [16], "#k": ["30023"]})
        assert [e["id"] for e in evs] == [generico["id"]], evs
        print("  kind 16 genérico por #a y #k: OK")

        cita = crear_evento(
            beto.claves, "esto, tal cual", creado=ahora + 5,
            tags=[["q", nota["id"], url, ana.claves.publica]])
        assert beto.publicar(cita)[2] is True
        evs, _ = lector.pedir({"kinds": [1], "#q": [nota["id"]]})
        assert [e["id"] for e in evs] == [cita["id"]], evs
        print("  quote repost por #q: OK")

        otra = crear_evento(ana.claves, "otra nota", creado=ahora + 6)
        rotos = [
            crear_evento(beto.claves, "", kind=6, creado=ahora + 7),
            crear_evento(beto.claves, "", kind=6, creado=ahora + 8,
                         tags=[["e", "no-es-hex"]]),
            crear_evento(beto.claves, "", kind=6, creado=ahora + 9,
                         tags=[["e", nota["id"],
                                "https://no-es-relay.test"]]),
            crear_evento(beto.claves, json.dumps(otra), kind=6,
                         creado=ahora + 10,
                         tags=[["e", nota["id"], url]]),
            crear_evento(beto.claves, json.dumps(articulo), kind=6,
                         creado=ahora + 11,
                         tags=[["e", articulo["id"], url]]),
            crear_evento(beto.claves, json.dumps(nota), kind=16,
                         creado=ahora + 12,
                         tags=[["e", nota["id"], url], ["k", "1"]]),
            crear_evento(beto.claves, "", kind=16, creado=ahora + 13,
                         tags=[["e", articulo["id"], url],
                               ["k", "30023"]]),
            crear_evento(beto.claves, "cita rota", creado=ahora + 14,
                         tags=[["q", "no-es-hex"]]),
        ]
        for roto in rotos:
            ok = beto.publicar(roto)
            assert ok[2] is False and "NIP-18" in ok[3], ok
        evs, _ = lector.pedir({"kinds": [6, 16]})
        assert len(evs) == 3, evs
        print(f"  {len(rotos)} rechazos NIP-18, ninguno guardado")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 18 in info["supported_nips"], info

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-18 banco Python (kind 6/16, quote q, rechazos): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
