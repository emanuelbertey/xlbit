"""Banco Python NIP-A3 contra el relay Dart.

Destinos de pago payto kind 10133: ejemplo de la spec
en vivo, versión nueva que reemplaza (tipos comunes,
mismo tipo con dos direcciones, dirección con esquema),
otro autor que convive y lista vaciada con un 10133 sin
payto. Rechazos sin guardar ni pisar la válida: tipo en
mayúscula, dirección con espacios, tag incompleto, par
repetido y payto mal formado en una nota. NIP-11 declara
A3 en extensiones (con 65/66 declarados).

Uso: python3 banco/nipa3.py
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
        lector.ws.enviar(["REQ", "vivo", {"kinds": [10133]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def en_vivo(autor, ev):
            assert autor.publicar(ev)[2] is True, ev
            m = lector.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            return ev

        spec = en_vivo(ana, crear_evento(
            ana.claves, "", kind=10133, creado=ahora, tags=[
                ["payto", "bitcoin",
                 "bc1qxq66e0t8d7ugdecwnmv58e90tpry23nc84pg9k"],
                ["payto", "nano",
                 "nano_1dctqbmqxfppo9pswbm6kg9d4s4mbraqn8i4m7ob9gnzz91aurmuho48jx3c"],
                ["payto", "unknowntype",
                 "l7tbta5b9xze6ckkfc99uohzxd009b0r"],
            ]))
        v2 = en_vivo(ana, crear_evento(
            ana.claves, "", kind=10133, creado=ahora + 1, tags=[
                ["payto", "lightning", "ana@ejemplo.com"],
                ["payto", "cashme", "$ana"],
                ["payto", "bitcoin", "bc1qprimera"],
                ["payto", "bitcoin", "bc1qsegunda"],
                ["payto", "bitcoincash", "bitcoincash:qejemplo"],
            ]))
        de_beto = en_vivo(beto, crear_evento(
            beto.claves, "", kind=10133, creado=ahora + 2, tags=[
                ["payto", "paypal", "beto.ejemplo"],
            ]))
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  ejemplo spec/v2/otro autor en vivo")

        evs, _ = lector.pedir({"kinds": [10133],
                               "authors": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [v2["id"]], evs
        assert spec["id"] != v2["id"]
        evs, _ = lector.pedir({"kinds": [10133]})
        assert {e["id"] for e in evs} == {v2["id"], de_beto["id"]}, evs
        print("  reemplazo por autor, solo la última versión")

        invalidos = [
            ("tipo en mayúscula", 10133,
             [["payto", "Bitcoin", "bc1qejemplo"]]),
            ("dirección con espacios", 10133,
             [["payto", "paypal", "ana ejemplo"]]),
            ("tag incompleto", 10133, [["payto", "bitcoin"]]),
            ("par exacto repetido", 10133,
             [["payto", "bitcoin", "bc1qejemplo"],
              ["payto", "bitcoin", "bc1qejemplo"]]),
            ("payto mal formado en nota", 1,
             [["payto", "LIGHTNING", "ana@ejemplo.com"]]),
        ]
        for i, (nombre, kind, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, "", kind=kind,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-A3" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [10133],
                               "authors": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [v2["id"]], evs
        print("  rechazos no pisaron la lista válida")

        vacia = crear_evento(ana.claves, "", kind=10133,
                             creado=ahora + 30, tags=[])
        assert ana.publicar(vacia)[2] is True
        evs, _ = lector.pedir({"kinds": [10133],
                               "authors": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [vacia["id"]], evs
        assert evs[0]["tags"] == []
        print("  lista vaciada con 10133 sin payto")

        info = info11(url)
        print(f"  extensiones: {info['supported_nip_extensions']}")
        assert "A3" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-A3 banco Python (destinos de pago payto): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
