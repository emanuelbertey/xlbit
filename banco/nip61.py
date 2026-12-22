"""Banco Python NIP-61 nutzaps contra el relay Dart.

Beto publica su info 10019 (relays, mints con unidades,
pubkey P2PK de billetera distinta de su identidad), Ana le
nutzapea una nota con dos proofs P2PK lockeados a esa clave
(uno con dleq); llega en vivo, se pide como manda la spec
(#p + #u, otro mint no lo trae), el cobro queda en historial
7376 cifrado con e redeemed + p de la emisora, y la info se
reemplaza sin que la vieja pise. Rechazos: pubkey = identidad,
info sin mint, nutzap sin proof / proof sin lock P2PK / locks
mezclados / proof repetido / sin u / p duplicado / k sin e,
y p en 7376 sin redeemed. NIP-11 declara 61 (con 65/66 declarados).

Uso: python3 banco/nip61.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from nip44 import cifrar, clave_conversacion  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def proof(billetera, amount=1, nonce="b0" * 32, c="02" + "27" * 32,
          lock=None, dleq=False):
    p = {
        "amount": amount,
        "C": c,
        "id": "000a93d6f8a1d2c4",
        "secret": json.dumps(
            ["P2PK", {"nonce": nonce,
                      "data": "02" + (lock or billetera)}],
            separators=(",", ":")),
    }
    if dleq:
        p["dleq"] = {"e": "aa" * 32, "s": "bb" * 32, "r": "cc" * 32}
    return json.dumps(p, separators=(",", ":"))


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = Cliente(url), Cliente(url), Cliente(url)
        billetera = Claves()  # clave P2PK, no la identidad de Beto
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "nutzaps",
                          {"kinds": [10019, 9321, 7376],
                           "authors": [ana.claves.publica,
                                       beto.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        nota = crear_evento(beto.claves, "gran idea", kind=1,
                            creado=ahora)
        assert beto.publicar(nota)[2] is True

        info = crear_evento(
            beto.claves, "", kind=10019, creado=ahora + 1,
            tags=[["relay", "wss://relay1.example.com"],
                  ["relay", "wss://relay2.example.com"],
                  ["mint", "https://mint1.example.com", "usd", "sat"],
                  ["mint", "https://mint2.example.com", "sat"],
                  ["pubkey", billetera.publica]])
        assert beto.publicar(info)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == info["id"], vivo
        print("  en vivo info 10019: OK")

        nutzap = crear_evento(
            ana.claves, "Thanks for this great idea.", kind=9321,
            creado=ahora + 2,
            tags=[["proof", proof(billetera.publica, amount=2)],
                  ["proof", proof(billetera.publica, nonce="11" * 32,
                                  c="03" + "22" * 32, dleq=True)],
                  ["unit", "sat"],
                  ["u", "https://mint1.example.com"],
                  ["e", nota["id"], "wss://relay1.example.com"],
                  ["k", "1"],
                  ["p", beto.claves.publica]])
        assert ana.publicar(nutzap)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[2]["id"] == nutzap["id"], vivo
        print("  en vivo nutzap 9321 con dos proofs P2PK: OK")

        # Recepción según la spec: #p + #u del mint esperado.
        evs, _ = beto.pedir({"kinds": [9321],
                             "#p": [beto.claves.publica],
                             "#u": ["https://mint1.example.com"]})
        assert [e["id"] for e in evs] == [nutzap["id"]], evs
        evs, _ = beto.pedir({"kinds": [9321],
                             "#p": [beto.claves.publica],
                             "#u": ["https://mint2.example.com"]})
        assert evs == [], evs
        print("  REQ #p + #u (otro mint vacío): OK")

        # Cobro: 7376 cifrado a Beto, e redeemed + p de Ana.
        conv = clave_conversacion(beto.claves.d, beto.claves.publica)
        cobro = crear_evento(
            beto.claves,
            cifrar(conv, json.dumps([["direction", "in"],
                                     ["amount", "3"],
                                     ["unit", "sat"]])),
            kind=7376, creado=ahora + 3,
            tags=[["e", nutzap["id"], "wss://relay1.example.com",
                   "redeemed"],
                  ["p", ana.claves.publica]])
        assert beto.publicar(cobro)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[2]["id"] == cobro["id"], vivo
        evs, _ = ana.pedir({"kinds": [7376],
                            "#p": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [cobro["id"]], evs
        lector.ws.enviar(["CLOSE", "nutzaps"])
        print("  cobro 7376 redeemed + p emisora: OK")

        # Reemplazo de la info; la vieja tardía no pisa.
        info2 = crear_evento(
            beto.claves, "", kind=10019, creado=ahora + 10,
            tags=[["relay", "wss://relay1.example.com"],
                  ["mint", "https://mint3.example.com", "sat"],
                  ["pubkey", "02" + billetera.publica]])
        assert beto.publicar(info2)[2] is True
        vieja = crear_evento(
            beto.claves, "", kind=10019, creado=ahora + 5,
            tags=[["relay", "wss://relay1.example.com"],
                  ["mint", "https://mint1.example.com", "sat"],
                  ["pubkey", billetera.publica]])
        ok = beto.publicar(vieja)
        assert ok[2] is True and "duplicate" in ok[3], ok
        evs, _ = ana.pedir({"kinds": [10019],
                            "authors": [beto.claves.publica]})
        assert [e["id"] for e in evs] == [info2["id"]], evs
        print("  reemplazo 10019 sin que la vieja pise: OK")

        def info_tags(**cambios):
            tags = [["relay", "wss://relay1.example.com"],
                    ["mint", "https://mint1.example.com", "sat"],
                    ["pubkey", billetera.publica]]
            for nombre, valor in cambios.items():
                tags = [t for t in tags if t[0] != nombre]
                if valor is not None:
                    tags.append([nombre, valor])
            return tags

        def nutzap_tags(proofs=None, extra=(), sin=()):
            tags = [["proof", p] for p in
                    ([proof(billetera.publica)] if proofs is None
                     else proofs)]
            tags += [["u", "https://mint1.example.com"],
                     ["p", beto.claves.publica]]
            tags = [t for t in tags if t[0] not in sin]
            return tags + [list(t) for t in extra]

        sin_lock = json.dumps({
            "amount": 1, "C": "02" + "55" * 32,
            "id": "000a93d6f8a1d2c4", "secret": "secreto-plano"})
        rechazos = [
            (beto, 10019, "", info_tags(pubkey=beto.claves.publica),
             "NIP-61"),
            (beto, 10019, "", info_tags(mint=None), "NIP-61"),
            (ana, 9321, "", nutzap_tags(proofs=[]), "NIP-61"),
            (ana, 9321, "", nutzap_tags(proofs=[sin_lock]), "NIP-61"),
            (ana, 9321, "",
             nutzap_tags(proofs=[
                 proof(billetera.publica),
                 proof(billetera.publica, nonce="77" * 32,
                       c="02" + "88" * 32, lock=ana.claves.publica)]),
             "NIP-61"),
            (ana, 9321, "",
             nutzap_tags(proofs=[proof(billetera.publica)] * 2),
             "NIP-61"),
            (ana, 9321, "", nutzap_tags(sin=("u",)), "NIP-61"),
            (ana, 9321, "",
             nutzap_tags(extra=[["p", ana.claves.publica]]), "NIP-61"),
            (ana, 9321, "", nutzap_tags(extra=[["k", "1"]]), "NIP-61"),
            (beto, 7376, cifrar(conv, "x"),
             [["p", ana.claves.publica]], "NIP-60"),
        ]
        for i, (autor, kind, content, tags, nip) in enumerate(rechazos):
            e = crear_evento(autor.claves, content, kind=kind,
                             creado=ahora + 30 + i, tags=tags)
            ok = autor.publicar(e)
            assert ok[2] is False and nip in ok[3], (i, ok)
        evs, _ = ana.pedir({"kinds": [10019, 9321, 7376],
                           "authors": [ana.claves.publica,
                                       beto.claves.publica]})
        assert {e["id"] for e in evs} == {
            info2["id"], nutzap["id"], cobro["id"]}, evs
        print(f"  {len(rechazos)} rechazos sin guardar: OK")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 61 in info["supported_nips"], info
        assert 65 in info["supported_nips"], info
        assert 66 in info["supported_nips"], info
        print("NIP-61 OK")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
