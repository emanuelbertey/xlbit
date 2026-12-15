"""Banco Python NIP-69 contra el relay Dart.

Orden P2P 38383: ejemplo de la spec en vivo, buy con rango
fa y pm por comas, reemplazo por autor+kind+d al pasar a
success, REQ por #f y #k/#s/#y/#z. Rechazos sin guardar ni
pisar lo válido: sin d/expiration, k/s/z fuera de enum, f
minúscula, amt decimal, rango fa invertido, pm repetido,
expiration anterior a expires_at, rating no JSON, content
no vacío. NIP-11 declara 69 (con 65/66 declarados).

Uso: python3 banco/nip69.py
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
        ana, lector = Cliente(url), Cliente(url)
        ahora = int(time.time())

        def base():
            return [
                ["d", "orden-1"], ["k", "sell"], ["f", "VES"],
                ["s", "pending"], ["amt", "0"], ["fa", "100"],
                ["pm", "face to face", "bank transfer"],
                ["premium", "1"],
                ["rating", '{"total_reviews":1,'
                           '"total_rating":3.0,"last_rating":3,'
                           '"max_rate":5,"min_rate":1}'],
                ["source", "https://t.me/p2plightning/xxxxxxx"],
                ["network", "mainnet"], ["layer", "lightning"],
                ["name", "Nakamoto"], ["g", "u4pruydqqvj"],
                ["bond", "0"],
                ["expires_at", str(ahora + 3600)],
                ["expiration", str(ahora + 7200)],
                ["y", "lnp2pbot"], ["z", "order"],
            ]

        lector.ws.enviar(["REQ", "vivo", {"kinds": [38383]}])
        assert lector.ws.recibir()[0] == "EOSE"

        ejemplo = crear_evento(ana.claves, "", kind=38383,
                               creado=ahora, tags=base())
        assert ana.publicar(ejemplo)[2] is True
        m = lector.ws.recibir()
        assert m[2]["id"] == ejemplo["id"], m
        assert ["z", "order"] in m[2]["tags"]

        compra = crear_evento(
            ana.claves, "", kind=38383, creado=ahora + 1, tags=[
                ["d", "orden-2"], ["k", "buy"], ["f", "ARS"],
                ["s", "pending"], ["amt", "50000"],
                ["fa", "1000", "5000.50"],
                ["pm", "transferencia, efectivo"],
                ["premium", "-0.5"], ["network", "signet"],
                ["layer", "onchain"],
                ["expires_at", str(ahora + 3600)],
                ["expiration", str(ahora + 3600)],
                ["y", "mostro"], ["z", "order"],
            ])
        assert ana.publicar(compra)[2] is True
        assert lector.ws.recibir()[2]["id"] == compra["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  en vivo: ejemplo spec y buy con rango fa")

        tags = base()
        tags[3] = ["s", "success"]
        success = crear_evento(ana.claves, "", kind=38383,
                               creado=ahora + 2, tags=tags)
        assert ana.publicar(success)[2] is True

        evs, _ = lector.pedir({"kinds": [38383], "#f": ["VES"]})
        assert [e["id"] for e in evs] == [success["id"]], evs
        evs, _ = lector.pedir({"kinds": [38383], "#k": ["buy"],
                               "#s": ["pending"], "#y": ["mostro"],
                               "#z": ["order"]})
        assert [e["id"] for e in evs] == [compra["id"]], evs
        print("  REQ #f solo success; #k/#s/#y/#z la buy")

        def con(nombre, tag):
            return [t for t in base() if t[0] != nombre] + \
                ([tag] if tag else [])

        invalidos = [
            ("sin d", con("d", None), ""),
            ("sin expiration", con("expiration", None), ""),
            ("k fuera de enum", con("k", ["k", "hold"]), ""),
            ("f minúscula", con("f", ["f", "ves"]), ""),
            ("s fuera de enum", con("s", ["s", "open"]), ""),
            ("amt decimal", con("amt", ["amt", "1.5"]), ""),
            ("fa rango invertido", con("fa", ["fa", "500", "100"]), ""),
            ("pm repetido", con("pm", ["pm", "Cash", "cash"]), ""),
            ("z no order", con("z", ["z", "trade"]), ""),
            ("expiration antes que expires_at",
             con("expiration", ["expiration", str(ahora + 60)]), ""),
            ("rating no JSON", con("rating", ["rating", "bueno"]), ""),
            ("content no vacío", base(), "vendo sats"),
        ]
        for i, (nombre, tags_inv, content) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=38383,
                              creado=ahora + 10 + i, tags=tags_inv)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-69" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [38383]})
        assert {e["id"] for e in evs} == {success["id"],
                                          compra["id"]}, evs
        print("  guardadas solo las 2 válidas")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 69 in nips and 65 in nips and 66 in nips

        ana.cerrar(); lector.cerrar()
        print("NIP-69 banco Python (orden P2P): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
