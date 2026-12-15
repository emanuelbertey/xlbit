"""Banco Python NIP-58 insignias contra el relay Dart.

Ana define la insignia bravery (30009), premia a Beto y Carla
(kind 8, en vivo por #p para un lector), Beto la exhibe en su
perfil 10008 (par a/e + referencia a su set 30008). Filtros
#a/#p/#d devuelven lo guardado. Rechazos: 30009 sin d, premio
de otro emisor, premio sin p, perfil con a sin e. NIP-11
declara 58 (con 65/66 declarados).

Uso: python3 banco/nip58.py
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
        ana, beto, carla, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "premios",
                          {"kinds": [8], "#p": [beto.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        definicion = crear_evento(
            ana.claves, "", kind=30009, creado=ahora, tags=[
                ["d", "bravery"],
                ["name", "Medal of Bravery"],
                ["description",
                 "Awarded to users demonstrating bravery"],
                ["image", "https://example.com/bravery.png",
                 "1024x1024"],
                ["thumb", "https://example.com/bravery_256.png",
                 "256x256"],
            ])
        assert ana.publicar(definicion)[2] is True
        coord = f"30009:{ana.claves.publica}:bravery"

        premio = crear_evento(
            ana.claves, "", kind=8, creado=ahora + 1, tags=[
                ["a", coord],
                ["p", beto.claves.publica, "ws://127.0.0.1"],
                ["p", carla.claves.publica],
            ])
        assert ana.publicar(premio)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[1] == "premios", vivo
        assert vivo[2]["id"] == premio["id"], vivo
        print(f"  en vivo premio kind 8: {vivo[2]['tags']}")
        lector.ws.enviar(["CLOSE", "premios"])

        conjunto = crear_evento(
            beto.claves, "", kind=30008, creado=ahora + 2, tags=[
                ["d", "logros"],
                ["title", "Mis logros"],
                ["a", coord],
                ["e", premio["id"], "ws://127.0.0.1"],
            ])
        assert beto.publicar(conjunto)[2] is True
        perfil = crear_evento(
            beto.claves, "", kind=10008, creado=ahora + 3, tags=[
                ["a", coord],
                ["e", premio["id"], "ws://127.0.0.1"],
                ["a", f"30008:{beto.claves.publica}:logros"],
            ])
        assert beto.publicar(perfil)[2] is True

        evs, _ = lector.pedir({"kinds": [8], "#a": [coord]})
        assert [e["id"] for e in evs] == [premio["id"]], evs
        evs, _ = lector.pedir({"kinds": [8],
                               "#p": [carla.claves.publica]})
        assert [e["id"] for e in evs] == [premio["id"]], evs
        evs, _ = lector.pedir({"kinds": [30008], "#d": ["logros"]})
        assert [e["id"] for e in evs] == [conjunto["id"]], evs
        evs, _ = lector.pedir({"kinds": [10008],
                               "authors": [beto.claves.publica]})
        assert [e["id"] for e in evs] == [perfil["id"]], evs
        print("  filtros #a/#p/#d + perfil: OK")

        invalidos = [
            ("30009 sin d", ana, 30009, [["name", "Sin d"]]),
            ("premio de otro emisor", ana, 8,
             [["a", f"30009:{carla.claves.publica}:bravery"],
              ["p", beto.claves.publica]]),
            ("premio sin p", ana, 8, [["a", coord]]),
            ("perfil a sin e", beto, 10008, [["a", coord]]),
        ]
        for i, (nombre, cliente, kind, tags) in enumerate(invalidos):
            ev = crear_evento(cliente.claves, "", kind=kind,
                              tags=tags, creado=ahora + 10 + i)
            ok = cliente.publicar(ev)
            assert ok[2] is False and "NIP-58" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [10008],
                               "authors": [beto.claves.publica]})
        assert [e["id"] for e in evs] == [perfil["id"]], evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 58 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-58 banco Python (insignias 30009/8/10008/30008): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
