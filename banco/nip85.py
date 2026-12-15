"""Banco Python NIP-85 contra el relay Dart.

Aserciones de confianza: proveedor firma 30382 sobre Ana
(rank 89 del ejemplo de la spec, followers, temas t libres,
hint p) y la reemplaza por rank 91, 30383 sobre una nota,
30384 sobre un artículo direccionable y 30385 sobre un ISBN
con su k NIP-73, en vivo y por REQ (#d/#k). Ana declara
proveedores 10040 públicos (dos para 30382:rank) y otro
usuario su lista privada cifrada NIP-44, que descifra.
Rechazos sin guardar: rank 101, followers en 30383, sin
resultado, 30385 sin k, 10040 con tag de otro kind, relay
http o lista en texto plano. NIP-11 declara 85 (con 65/66 declarados).

Uso: python3 banco/nip85.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from nip44 import cifrar, clave_conversacion, descifrar  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        prov, otro, ana, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {
            "kinds": [30382, 30383, 30384, 30385, 10040]}])
        assert lector.ws.recibir()[0] == "EOSE"

        sobre_ana = crear_evento(
            prov.claves, "", kind=30382, creado=ahora, tags=[
                ["d", ana.claves.publica],
                ["p", ana.claves.publica, "wss://relay.example.com"],
                ["rank", "89"],
                ["followers", "1234"],
                ["t", "Bitcoin"],
                ["t", "open source"],
            ])
        assert prov.publicar(sobre_ana)[2] is True
        assert lector.ws.recibir()[2]["id"] == sobre_ana["id"]

        sobre_ana_v2 = crear_evento(
            prov.claves, "", kind=30382, creado=ahora + 1, tags=[
                ["d", ana.claves.publica],
                ["rank", "91"],
            ])
        assert prov.publicar(sobre_ana_v2)[2] is True
        assert lector.ws.recibir()[2]["id"] == sobre_ana_v2["id"]

        nota = crear_evento(ana.claves, "nota calificada", kind=1,
                            creado=ahora + 2)
        assert ana.publicar(nota)[2] is True
        coordenada = f"30023:{ana.claves.publica}:mi-articulo"
        validos = [
            crear_evento(prov.claves, "", kind=30383,
                         creado=ahora + 3, tags=[
                             ["d", nota["id"]],
                             ["e", nota["id"]],
                             ["rank", "70"],
                             ["comment_cnt", "3"],
                         ]),
            crear_evento(prov.claves, "", kind=30384,
                         creado=ahora + 4, tags=[
                             ["d", coordenada],
                             ["a", coordenada,
                              "wss://relay.example.com"],
                             ["rank", "55"],
                         ]),
            crear_evento(prov.claves, "", kind=30385,
                         creado=ahora + 5, tags=[
                             ["d", "isbn:9783161484100"],
                             ["k", "isbn"],
                             ["rank", "80"],
                         ]),
        ]
        for ev in validos:
            assert prov.publicar(ev)[2] is True, ev
            assert lector.ws.recibir()[2]["id"] == ev["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  en vivo: 30382 x2 (reemplazo), 30383, 30384, 30385")

        proveedores = crear_evento(
            ana.claves, "", kind=10040, creado=ahora + 6, tags=[
                ["30382:rank", prov.claves.publica,
                 "wss://nip85.example.com"],
                ["30382:rank", otro.claves.publica,
                 "wss://otro.example.com"],
                ["30382:zap_amt_sent", prov.claves.publica,
                 "wss://nip85.example.com"],
            ])
        assert ana.publicar(proveedores)[2] is True

        lista_privada = json.dumps(
            [["30383:rank", prov.claves.publica,
              "wss://nip85.example.com"]])
        conv = clave_conversacion(otro.claves.d, otro.claves.publica)
        privado = crear_evento(
            otro.claves, cifrar(conv, lista_privada), kind=10040,
            creado=ahora + 7)
        assert otro.publicar(privado)[2] is True

        evs, _ = lector.pedir({"kinds": [30382],
                               "#d": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [sobre_ana_v2["id"]], evs
        evs, _ = lector.pedir({"kinds": [30385], "#k": ["isbn"]})
        assert [e["id"] for e in evs] == [validos[2]["id"]], evs
        evs, _ = lector.pedir({"kinds": [10040]})
        assert {e["id"] for e in evs} == {
            proveedores["id"], privado["id"]}, evs
        servido = next(e for e in evs if e["id"] == privado["id"])
        assert descifrar(conv, servido["content"]) == lista_privada
        print("  REQ: reemplazo vigente, #d/#k exactos, 10040 "
              "público y privado descifra")

        invalidos = [
            ("rank 101", 30382,
             [["d", ana.claves.publica], ["rank", "101"]], ""),
            ("followers en 30383", 30383,
             [["d", nota["id"]], ["followers", "1"]], ""),
            ("sin resultado", 30382,
             [["d", ana.claves.publica], ["alt", "aserción"]], ""),
            ("30385 sin k", 30385,
             [["d", "isbn:9783161484100"], ["rank", "1"]], ""),
            ("10040 tag de otro kind", 10040,
             [["30383:followers", prov.claves.publica,
               "wss://x.example.com"]], ""),
            ("10040 relay http", 10040,
             [["30382:rank", prov.claves.publica,
               "https://x.example.com"]], ""),
            ("10040 lista en texto plano", 10040, [], lista_privada),
        ]
        for i, (nombre, kind, tags, content) in enumerate(invalidos):
            ev = crear_evento(prov.claves, content, kind=kind,
                              creado=ahora + 20 + i, tags=tags)
            ok = prov.publicar(ev)
            assert ok[2] is False and "NIP-85" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir(
            {"kinds": [30382, 30383, 30384, 30385, 10040]})
        assert {e["id"] for e in evs} == {
            sobre_ana_v2["id"], validos[0]["id"], validos[1]["id"],
            validos[2]["id"], proveedores["id"], privado["id"]}, evs
        print("  guardados solo los 6 válidos vigentes")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 85 in nips and 65 in nips and 66 in nips

        for c in (prov, otro, ana, lector):
            c.cerrar()
        print("NIP-85 banco Python (aserciones de confianza): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
