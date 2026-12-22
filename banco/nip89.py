"""Banco Python NIP-89 manejadores de app contra el relay Dart.

La app Zapstr publica su ficha kind 31990 completa (k 31337 y
30023, plantillas web nevent/nprofile/genérica, ios, android,
latest/next a manifiestos 35128, metadata en content; llega en
vivo), otra app una ficha mínima con content vacío, y Ana
recomienda ambas con kind 31989 (d=31337, tag a con hint y
plataforma, con plataforma sola y con hueco de hint) y publica
una nota kind 1 con tag client. Se consulta como manda la
spec: REQ 31989 #d=[31337] y REQ 31990 #k=[31337]/[30023].
Rechazos: d no-kind en 31989, a que no apunta a 31990, a
repetido, ficha sin k, k repetido/roto, web no-http, entidad
rota, latest que no es 35128, content no-JSON, client roto.
NIP-11 declara 89 (con 65/66 declarados).

Uso: python3 banco/nip89.py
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
        app, otra, ana, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "fichas", {"kinds": [31990],
                                           "authors": [app.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        ficha = crear_evento(
            app.claves,
            json.dumps({"name": "Zapstr",
                        "about": "Música en Nostr",
                        "picture": "https://zapstr.example.com/i.png",
                        "website": "https://zapstr.example.com"}),
            kind=31990, creado=ahora,
            tags=[["d", "zapstr"],
                  ["k", "31337"], ["k", "30023"],
                  ["latest", f"35128:{app.claves.publica}:sitio",
                   "wss://relay.example.com"],
                  ["next", f"35128:{app.claves.publica}:sitio-v2"],
                  ["web", "https://zapstr.example.com/a/<bech32>",
                   "naddr"],
                  ["web", "https://zapstr.example.com/p/<bech32>",
                   "nprofile"],
                  ["web", "https://zapstr.example.com/e/<bech32>"],
                  ["ios", "zapstr://e/<bech32>"],
                  ["android", "https://zapstr.example.com/e/<bech32>"]])
        assert app.publicar(ficha)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == ficha["id"], vivo
        print("  en vivo ficha 31990 Zapstr (k 31337/30023)")
        lector.ws.enviar(["CLOSE", "fichas"])

        # Ficha mínima: content vacío = usar el kind 0 del autor.
        minima = crear_evento(
            otra.claves, "", kind=31990, creado=ahora + 10,
            tags=[["d", "otra-app"], ["k", "31337"],
                  ["web", "https://otra.example.com/<bech32>"]])
        assert otra.publicar(minima)[2] is True

        # Ana recomienda ambas para kind 31337: hint+plataforma,
        # plataforma sola en el tercer elemento y hueco de hint.
        coord_app = f"31990:{app.claves.publica}:zapstr"
        coord_otra = f"31990:{otra.claves.publica}:otra-app"
        recomendacion = crear_evento(
            ana.claves, "", kind=31989, creado=ahora + 20,
            tags=[["d", "31337"],
                  ["a", coord_app, "wss://relay.example.com", "web"],
                  ["a", coord_app, "ios"],
                  ["a", coord_otra, "", "android"]])
        assert ana.publicar(recomendacion)[2] is True

        # Nota con tag client apuntando a la ficha.
        nota = crear_evento(
            ana.claves, "escuchando un tema", kind=1,
            creado=ahora + 30,
            tags=[["client", "Zapstr", coord_app,
                   "wss://relay.example.com"]])
        assert ana.publicar(nota)[2] is True

        for filtro, esperado in (
                ({"kinds": [31989], "#d": ["31337"],
                  "authors": [ana.claves.publica]},
                 {recomendacion["id"]}),
                ({"kinds": [31990], "#k": ["31337"],
                  "authors": [app.claves.publica, otra.claves.publica]},
                 {ficha["id"], minima["id"]}),
                ({"kinds": [31990], "#k": ["30023"],
                  "authors": [app.claves.publica, otra.claves.publica]},
                 {ficha["id"]}),
                ({"kinds": [1], "authors": [ana.claves.publica]},
                 {nota["id"]})):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  REQ 31989 #d y 31990 #k de la spec: OK")

        invalidos = [
            ("d no-kind en 31989", "", 31989,
             [["d", "musica"], ["a", coord_app]]),
            ("d con cero a la izquierda", "", 31989,
             [["d", "031337"], ["a", coord_app]]),
            ("a no apunta a 31990", "", 31989,
             [["d", "31337"],
              ["a", f"30023:{app.claves.publica}:zapstr"]]),
            ("a repetido misma plataforma", "", 31989,
             [["d", "31337"], ["a", coord_app, "web"],
              ["a", coord_app, "web"]]),
            ("a hint http", "", 31989,
             [["d", "31337"],
              ["a", coord_app, "https://relay.example.com", "web"]]),
            ("ficha sin k", "", 31990, [["d", "sin-k"]]),
            ("k repetido", "", 31990,
             [["d", "x"], ["k", "31337"], ["k", "31337"]]),
            ("k roto", "", 31990, [["d", "x"], ["k", "kind-1"]]),
            ("web no-http", "", 31990,
             [["d", "x"], ["k", "1"],
              ["web", "ftp://example.com/<bech32>"]]),
            ("entidad rota", "", 31990,
             [["d", "x"], ["k", "1"],
              ["web", "https://example.com/<bech32>", "NEvent"]]),
            ("latest no es 35128", "", 31990,
             [["d", "x"], ["k", "1"],
              ["latest", f"31990:{app.claves.publica}:sitio"]]),
            ("content no-JSON", "Zapstr", 31990,
             [["d", "x"], ["k", "1"]]),
            ("client dirección rota", "nota", 1,
             [["client", "Zapstr", "no-es-coordenada"]]),
            ("client hint roto", "nota", 1,
             [["client", "Zapstr", coord_app,
               "https://relay.example.com"]]),
        ]
        for i, (nombre, content, kind, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=kind,
                              tags=tags, creado=ahora + 100 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-89" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [31990], "authors": [
            app.claves.publica, otra.claves.publica]})
        assert {e["id"] for e in evs} == {ficha["id"], minima["id"]}, evs
        evs, _ = lector.pedir({"kinds": [31989],
                               "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {recomendacion["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 89 in nips and 65 in nips and 66 in nips

        for c in (app, otra, ana, lector):
            c.cerrar()
        print("NIP-89 banco Python (manejadores de app): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
