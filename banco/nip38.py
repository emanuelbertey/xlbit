"""Banco Python NIP-38 estados contra el relay Dart.

Ana publica general con enlace r (en vivo por #d para un
lector), music con r spotify: y expiration futuro (convive),
actualiza general (reemplaza por autor+d) y lo limpia con
content vacío. Beto publica con enlace p. Filtros #d/#p/#r.
Rechazos: sin d, dos enlaces, r sin esquema, p roto. NIP-11
declara 38 (con 65/66 declarados).

Uso: python3 banco/nip38.py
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

        lector.ws.enviar(["REQ", "estados",
                          {"kinds": [30315], "#d": ["general"]}])
        assert lector.ws.recibir()[0] == "EOSE"

        general = crear_evento(
            ana.claves, "Working on a new project", kind=30315,
            creado=ahora, tags=[["d", "general"],
                                ["r", "https://nostr.world"]])
        assert ana.publicar(general)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == general["id"], vivo
        print(f"  en vivo estado general: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "estados"])

        music = crear_evento(
            ana.claves, "Intergalactic - Beastie Boys", kind=30315,
            creado=ahora + 1, tags=[
                ["d", "music"],
                ["r", "spotify:search:Intergalactic%20-%20Beastie%20Boys"],
                ["expiration", str(ahora + 3600)],
            ])
        assert ana.publicar(music)[2] is True
        evs, _ = lector.pedir({"kinds": [30315],
                               "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {general["id"], music["id"]}, evs

        general2 = crear_evento(ana.claves, "Out of office", kind=30315,
                                creado=ahora + 2, tags=[["d", "general"]])
        assert ana.publicar(general2)[2] is True
        limpio = crear_evento(ana.claves, "", kind=30315,
                              creado=ahora + 3, tags=[["d", "general"]])
        assert ana.publicar(limpio)[2] is True
        evs, _ = lector.pedir({"kinds": [30315], "#d": ["general"]})
        assert [e["id"] for e in evs] == [limpio["id"]], evs
        assert evs[0]["content"] == ""
        print("  reemplazo por autor+d + limpieza: OK")

        de_beto = crear_evento(
            beto.claves, "Con Ana", kind=30315, creado=ahora + 4,
            tags=[["d", "general"],
                  ["p", ana.claves.publica, "ws://127.0.0.1"]])
        assert beto.publicar(de_beto)[2] is True
        evs, _ = lector.pedir({"kinds": [30315],
                               "#p": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [de_beto["id"]], evs
        evs, _ = lector.pedir({"kinds": [30315], "#r": [
            "spotify:search:Intergalactic%20-%20Beastie%20Boys"]})
        assert [e["id"] for e in evs] == [music["id"]], evs
        print("  filtros #d/#p/#r: OK")

        invalidos = [
            ("sin d", []),
            ("dos enlaces", [["d", "general"],
                             ["r", "https://example.com"],
                             ["p", ana.claves.publica]]),
            ("r sin esquema", [["d", "general"], ["r", "example.com"]]),
            ("p roto", [["d", "general"], ["p", "xyz"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, "hola", kind=30315,
                              tags=tags, creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-38" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 38 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-38 banco Python (estados 30315 general/music): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
