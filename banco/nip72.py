"""Banco Python NIP-72 contra el relay Dart.

Comunidades moderadas: definición 34550 completa con
reemplazo por autor+d, post 1111 de primer nivel con raíz
A/K=34550, aprobación 4550 de moderador y de cualquiera
(el cliente decide qué honra), aprobación solo-a de un
direccionable sin embebido y cross-post a dos comunidades,
filtros #a/#e. Rechazos sin guardar: definición sin d,
moderador con marca admin, relay http, aprobación sin a
de comunidad, sin post, content vacío con e, embebido de
otro id o protegido. NIP-11 declara 72 (con 65/66 declarados).

Uso: python3 banco/nip72.py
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
        duena, mod, ana, beto, lector = (Cliente(url) for _ in range(5))
        ahora = int(time.time())
        coord = f"34550:{duena.claves.publica}:dart"
        coord2 = f"34550:{beto.claves.publica}:rust"

        def definicion(nombre):
            return [["d", "dart"], ["name", nombre],
                    ["description", "Comunidad de Dart y Nostr"],
                    ["image", "https://ejemplo.org/dart.png", "256x256"],
                    ["rules", "Sin spam"],
                    ["p", duena.claves.publica,
                     "wss://relay.ejemplo.org", "moderator"],
                    ["p", mod.claves.publica, "", "moderator"],
                    ["relay", "wss://relay.ejemplo.org", "requests"],
                    ["relay", "wss://relay.ejemplo.org", "approvals"]]

        lector.ws.enviar(["REQ", "vivo", {"kinds": [34550]}])
        assert lector.ws.recibir()[0] == "EOSE"
        def1 = crear_evento(duena.claves, "", kind=34550, creado=ahora,
                            tags=definicion("Dart en español"))
        assert duena.publicar(def1)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == def1["id"], m
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  definición 34550 en vivo")

        def2 = crear_evento(duena.claves, "", kind=34550,
                            creado=ahora + 10,
                            tags=definicion("Dart y Nostr"))
        assert duena.publicar(def2)[2] is True
        evs, _ = lector.pedir({"kinds": [34550], "#d": ["dart"]})
        assert [e["id"] for e in evs] == [def2["id"]], evs
        print("  reemplazo por autor+d: queda la versión nueva")

        def_beto = crear_evento(
            beto.claves, "", kind=34550, creado=ahora,
            tags=[["d", "rust"], ["name", "Rust"],
                  ["p", beto.claves.publica, "", "moderator"]])
        assert beto.publicar(def_beto)[2] is True

        post = crear_evento(
            ana.claves, "¡Hola!", kind=1111, creado=ahora + 20,
            tags=[["A", coord, "wss://relay.ejemplo.org"],
                  ["a", coord, "wss://relay.ejemplo.org"],
                  ["P", duena.claves.publica],
                  ["p", duena.claves.publica],
                  ["K", "34550"], ["k", "34550"]])
        assert ana.publicar(post)[2] is True

        aprobacion = crear_evento(
            mod.claves, json.dumps(post), kind=4550, creado=ahora + 21,
            tags=[["a", coord, "wss://relay.ejemplo.org"],
                  ["e", post["id"], "wss://relay.ejemplo.org"],
                  ["p", ana.claves.publica], ["k", "1111"]])
        assert mod.publicar(aprobacion)[2] is True
        print("  aprobación 4550 del moderador con post embebido")

        # Cualquiera puede aprobar, y a dos comunidades.
        aprobacion_beto = crear_evento(
            beto.claves, json.dumps(post), kind=4550, creado=ahora + 22,
            tags=[["a", coord], ["a", coord2], ["e", post["id"]],
                  ["p", ana.claves.publica], ["k", "1111"]])
        assert beto.publicar(aprobacion_beto)[2] is True
        print("  aprobación de cualquiera, cross-post a 2 comunidades")

        articulo = crear_evento(
            ana.claves, "Texto", kind=30023, creado=ahora + 23,
            tags=[["d", "guia"], ["title", "Guía"]])
        assert ana.publicar(articulo)[2] is True
        aprobacion_a = crear_evento(
            mod.claves, "", kind=4550, creado=ahora + 24,
            tags=[["a", coord],
                  ["a", f"30023:{ana.claves.publica}:guia"],
                  ["p", ana.claves.publica], ["k", "30023"]])
        assert mod.publicar(aprobacion_a)[2] is True
        print("  aprobación solo-a sin embebido")

        evs, _ = lector.pedir({"kinds": [4550], "#a": [coord]})
        assert {e["id"] for e in evs} == {
            aprobacion["id"], aprobacion_beto["id"],
            aprobacion_a["id"]}, evs
        evs, _ = lector.pedir({"kinds": [4550], "#e": [post["id"]]})
        assert {e["id"] for e in evs} == {
            aprobacion["id"], aprobacion_beto["id"]}, evs
        print("  filtros #a de comunidad y #e de post")

        protegido = crear_evento(ana.claves, "secreto", kind=1,
                                 creado=ahora + 30, tags=[["-"]])
        apr = [["a", coord], ["e", post["id"]],
               ["p", ana.claves.publica], ["k", "1111"]]
        invalidos = [
            ("definición sin d", duena, 34550, "",
             [["name", "Sin d"]]),
            ("moderador marca admin", duena, 34550, "",
             [["d", "x"], ["p", mod.claves.publica, "", "admin"]]),
            ("relay http", duena, 34550, "",
             [["d", "y"],
              ["relay", "https://relay.ejemplo.org", "requests"]]),
            ("aprobación sin comunidad", mod, 4550, json.dumps(post),
             apr[1:]),
            ("aprobación sin post", mod, 4550, "",
             [["a", coord], ["p", ana.claves.publica]]),
            ("content vacío con e", mod, 4550, "", apr),
            ("embebido de otro id", mod, 4550, json.dumps(articulo),
             apr),
            ("embebido protegido", mod, 4550, json.dumps(protegido),
             [["a", coord], ["e", protegido["id"]],
              ["p", ana.claves.publica], ["k", "1"]]),
        ]
        for i, (nombre, quien, kind, contenido, tags) in \
                enumerate(invalidos):
            ev = crear_evento(quien.claves, contenido, kind=kind,
                              creado=ahora + 40 + i, tags=tags)
            ok = quien.publicar(ev)
            assert ok[2] is False and "NIP-72" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [34550, 4550]})
        assert {e["id"] for e in evs} == {
            def2["id"], def_beto["id"], aprobacion["id"],
            aprobacion_beto["id"], aprobacion_a["id"]}, evs
        print("  guardados solo los válidos")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 72 in nips and 65 in nips and 66 in nips

        for c in (duena, mod, ana, beto, lector):
            c.cerrar()
        print("NIP-72 banco Python (comunidades moderadas): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
