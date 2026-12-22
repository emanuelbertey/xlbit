"""Banco Python NIP-59 gift wrap contra el relay Dart.

Beto manda a Ana un DM real (rumor 14 sin firmar + sello 13 +
wrap 1059, NIP-44 en las dos capas, dm.py): Ana autenticada lo
recibe y lo abre, Beto autenticado no lo ve. Efímero 21059:
pedir/contar sin auth = auth-required, en vivo solo a Ana y
no queda guardado. Ana borra su wrap con kind 5 y no resucita;
Beto no puede borrarlo. Rechazos: sello 13 suelto, wrap sin p,
content plano, p repetido. NIP-11 declara 59 (con 65/66 declarados).

Uso: python3 banco/nip59.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from dm import abrir_dm, crear_dm  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, pub, anon = (Cliente(url) for _ in range(4))

        wrap = crear_dm(beto.claves, ana.claves.publica,
                        "hola ana, soy beto")
        assert pub.publicar(wrap)[2] is True

        # 21059 sin auth: REQ y COUNT auth-required.
        evs, fin = anon.pedir({"kinds": [21059]})
        assert evs == [] and fin[0] == "CLOSED" \
            and "auth-required" in fin[2], fin
        anon.ws.enviar(["COUNT", "ce", {"kinds": [21059]}])
        m = anon.ws.recibir()
        if m[0] == "AUTH":
            m = anon.ws.recibir()
        assert m[0] == "CLOSED" and "auth-required" in m[2], m
        print("  21059 sin auth: REQ/COUNT auth-required")

        for c in (ana, beto):
            c.desafiar()
            c.autenticar()

        evs, _ = ana.pedir({"kinds": [1059]})
        assert [e["id"] for e in evs] == [wrap["id"]], evs
        remitente, texto = abrir_dm(ana.claves, evs[0])
        assert remitente == beto.claves.publica, remitente
        assert texto == "hola ana, soy beto", texto
        print("  Ana abrió el wrap: rumor de Beto OK")
        evs, _ = beto.pedir({"kinds": [1059]})
        assert evs == [], evs

        # Efímero 21059 en vivo solo a Ana, sin guardar.
        for c, sub in ((ana, "vivo-ana"), (beto, "vivo-beto")):
            c.ws.enviar(["REQ", sub, {"kinds": [21059]}])
            assert c.ws.recibir()[0] == "EOSE"
        efimero = crear_dm(beto.claves, ana.claves.publica,
                           "efímero", kind=21059)
        assert pub.publicar(efimero)[2] is True
        m = ana.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == efimero["id"], m
        evs, _ = beto.pedir({"kinds": [1],
                            "authors": [beto.claves.publica]})
        assert evs == [], evs  # el 21059 en vivo no le llegó
        ana.ws.enviar(["CLOSE", "vivo-ana"])
        beto.ws.enviar(["CLOSE", "vivo-beto"])
        evs, _ = ana.pedir({"kinds": [21059]})
        assert evs == [], evs
        print("  21059 en vivo solo a Ana y no guardado")

        # Borrado del destinatario con kind 5.
        wrap2 = crear_dm(beto.claves, ana.claves.publica, "borrame")
        assert pub.publicar(wrap2)[2] is True
        ok = beto.publicar(crear_evento(
            beto.claves, "", kind=5,
            tags=[["e", wrap2["id"]], ["k", "1059"]]))
        assert ok[2] is False and "NIP-09" in ok[3], ok
        ok = ana.publicar(crear_evento(
            ana.claves, "", kind=5,
            tags=[["e", wrap2["id"]], ["k", "1059"]]))
        assert ok[2] is True, ok
        evs, _ = ana.pedir({"kinds": [1059]})
        assert [e["id"] for e in evs] == [wrap["id"]], evs
        assert pub.publicar(wrap2)[2] is False
        print("  Ana borró su wrap con kind 5 y no resucita")

        payload = wrap["content"]
        invalidos = [
            ("sello suelto",
             crear_evento(beto.claves, payload, kind=13)),
            ("wrap sin p",
             crear_evento(Claves(), payload, kind=1059)),
            ("content plano",
             crear_evento(Claves(), "cifrado", kind=1059,
                          tags=[["p", ana.claves.publica]])),
            ("p repetido",
             crear_evento(Claves(), payload, kind=1059,
                          tags=[["p", ana.claves.publica],
                                ["p", ana.claves.publica]])),
        ]
        for nombre, ev in invalidos:
            ok = pub.publicar(ev)
            assert ok[2] is False and "NIP-59" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 59 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, pub, anon):
            c.cerrar()
        print("NIP-59 banco Python (gift wrap): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
