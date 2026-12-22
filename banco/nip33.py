"""Banco Python NIP-33 contra el relay Dart.

Direccionables (kind 30000-39999) por coordenada
kind:pubkey:d: v2 reemplaza a v1 en vivo y por REQ #d, una
vieja tardía no pisa ni se difunde, otra d y otro autor
conviven, en empate de created_at gana el id menor, cita con
tag a filtrable por #a, borde 39999 reemplaza y 40000 regular
guarda todo, borrado por coordenada NIP-09 con tumba (zombie
blocked, renacida más nueva entra). NIP-11 declara 33
(con 65/66 declarados).

Uso: python3 banco/nip33.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

KIND = 32123


def direccionable(cliente, contenido, creado, d="cosa", kind=KIND,
                  tags=None):
    if tags is None:
        tags = [["d", d]]
    return crear_evento(cliente.claves, contenido, kind=kind,
                        creado=creado, tags=tags)


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {"kinds": [KIND]}])
        assert lector.ws.recibir()[0] == "EOSE"

        v1 = direccionable(ana, "v1", ahora)
        assert ana.publicar(v1)[2] is True
        assert lector.ws.recibir()[2]["id"] == v1["id"]
        v2 = direccionable(ana, "v2", ahora + 10)
        assert ana.publicar(v2)[2] is True
        assert lector.ws.recibir()[2]["id"] == v2["id"]

        vieja = direccionable(ana, "vieja", ahora + 5)
        ok = ana.publicar(vieja)
        assert ok[2] is True and "duplicate" in ok[3], ok
        marca = direccionable(ana, "marca", ahora + 11, d="marca")
        assert ana.publicar(marca)[2] is True
        assert lector.ws.recibir()[2]["id"] == marca["id"], \
            "la vieja no se difundió en vivo"
        print("  v2 reemplaza a v1; vieja tardía duplicate sin difundir")

        otra_d = direccionable(ana, "otra", ahora + 12, d="otra")
        de_beto = direccionable(beto, "de beto", ahora + 13)
        assert ana.publicar(otra_d)[2] is True
        assert beto.publicar(de_beto)[2] is True
        for e in (otra_d, de_beto):
            assert lector.ws.recibir()[2]["id"] == e["id"]
        lector.ws.enviar(["CLOSE", "vivo"])

        evs, _ = lector.pedir({"kinds": [KIND],
                               "authors": [ana.claves.publica],
                               "#d": ["cosa"]})
        assert [e["id"] for e in evs] == [v2["id"]], evs
        evs, _ = lector.pedir({"kinds": [KIND], "#d": ["cosa"]})
        assert {e["id"] for e in evs} == {v2["id"], de_beto["id"]}, evs
        print("  REQ #d: solo v2 de Ana; otra d y otro autor conviven")

        candidatos = sorted(
            (direccionable(ana, f"empate {i}", ahora + 20, d="empate")
             for i in range(4)),
            key=lambda e: e["id"])
        menor, mayor = candidatos[0], candidatos[-1]
        assert ana.publicar(mayor)[2] is True
        assert ana.publicar(menor)[2] is True
        ok = ana.publicar(candidatos[1])
        assert "duplicate" in ok[3], ok
        evs, _ = lector.pedir({"kinds": [KIND], "#d": ["empate"]})
        assert [e["id"] for e in evs] == [menor["id"]], evs
        print("  empate de created_at: gana el id menor")

        sin_d = direccionable(ana, "sin d", ahora + 30, tags=[])
        d_vacio = direccionable(ana, "d vacío", ahora + 31,
                                tags=[["d", ""]])
        assert ana.publicar(sin_d)[2] is True
        assert ana.publicar(d_vacio)[2] is True
        evs, _ = lector.pedir({"kinds": [KIND],
                               "authors": [ana.claves.publica]})
        ids = {e["id"] for e in evs}
        assert d_vacio["id"] in ids and sin_d["id"] not in ids, evs
        print("  sin d y d vacío comparten coordenada")

        coordenada = f"{KIND}:{ana.claves.publica}:cosa"
        cita = crear_evento(beto.claves, "miren esto", kind=1,
                            creado=ahora + 50,
                            tags=[["a", coordenada]])
        assert beto.publicar(cita)[2] is True
        evs, _ = lector.pedir({"kinds": [1], "#a": [coordenada]})
        assert [e["id"] for e in evs] == [cita["id"]], evs
        print("  cita tag a filtrable por #a")

        borde1 = direccionable(ana, "borde v1", ahora + 60,
                               d="borde", kind=39999)
        borde2 = direccionable(ana, "borde v2", ahora + 61,
                               d="borde", kind=39999)
        assert ana.publicar(borde1)[2] is True
        assert ana.publicar(borde2)[2] is True
        evs, _ = lector.pedir({"kinds": [39999], "#d": ["borde"]})
        assert [e["id"] for e in evs] == [borde2["id"]], evs
        reg1 = direccionable(ana, "regular v1", ahora + 62, kind=40000)
        reg2 = direccionable(ana, "regular v2", ahora + 63, kind=40000)
        assert ana.publicar(reg1)[2] is True
        assert ana.publicar(reg2)[2] is True
        evs, _ = lector.pedir({"kinds": [40000], "#d": ["cosa"]})
        assert {e["id"] for e in evs} == {reg1["id"], reg2["id"]}, evs
        print("  borde 39999 reemplaza; 40000 regular guarda todo")

        borrado = crear_evento(ana.claves, "fuera", kind=5,
                               creado=ahora + 70,
                               tags=[["a", coordenada],
                                     ["k", str(KIND)]])
        assert ana.publicar(borrado)[2] is True
        evs, _ = lector.pedir({"kinds": [KIND],
                               "authors": [ana.claves.publica],
                               "#d": ["cosa"]})
        assert evs == [], evs
        zombie = direccionable(ana, "zombie", ahora + 65)
        ok = ana.publicar(zombie)
        assert ok[2] is False and ("borrado" in ok[3]
                                   or "deleted" in ok[3]), ok
        renacida = direccionable(ana, "renacida", ahora + 71)
        assert ana.publicar(renacida)[2] is True
        evs, _ = lector.pedir({"kinds": [KIND],
                               "authors": [ana.claves.publica],
                               "#d": ["cosa"]})
        assert [e["id"] for e in evs] == [renacida["id"]], evs
        print("  borrado por coordenada: tumba bloquea zombie, "
              "renacida entra")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 33 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-33 banco Python (direccionables): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
