"""Banco Python NIP-60 billetera Cashu contra el relay Dart.

Ana cifra a su propia clave (NIP-44 real) la billetera 17375
(privkey + mints adentro), un token 7375 con proofs, historial
7376 con e redeemed público y un quote 7374 con
mint+expiration; llega en vivo a un lector, se pide por
authors+kinds como manda la spec y lo servido descifra a lo
cifrado. La billetera se reemplaza y gastar borra el token
con kind 5 + k 7375 sin que resucite. Rechazos: texto plano
en los cuatro kinds, privkey/mint público en 17375, e created
público en 7376, quote sin mint/sin expiration. NIP-11
declara 60 (con 65/66 declarados).

Uso: python3 banco/nip60.py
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
        ana, lector = Cliente(url), Cliente(url)
        ahora = int(time.time())
        conv = clave_conversacion(ana.claves.d, ana.claves.publica)

        lector.ws.enviar(["REQ", "cashu",
                          {"kinds": [17375, 7375, 7376, 7374]}])
        assert lector.ws.recibir()[0] == "EOSE"

        billetera_json = json.dumps([
            ["privkey", "ab" * 32],
            ["mint", "https://mint1.example.com"],
            ["mint", "https://mint2.example.com"],
        ])
        billetera = crear_evento(ana.claves, cifrar(conv, billetera_json),
                                 kind=17375, creado=ahora)
        assert ana.publicar(billetera)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == billetera["id"], vivo
        assert "ab" * 32 not in vivo[2]["content"], vivo
        print("  en vivo billetera 17375 cifrada: OK")

        token_json = json.dumps({
            "mint": "https://stablenut.example.com",
            "unit": "sat",
            "proofs": [{
                "id": "005c2502034d4f12",
                "amount": 1,
                "secret": "z+zyxAVLRqN9lEjxuNPSyRJzEstbl69Jc1vtimvtkPg=",
                "C": "0241d98a8197ef238a192d47edf191a9de78b657308937b4f7"
                     "dd0aa53beae72c46",
            }],
            "del": ["cd" * 32],
        })
        token = crear_evento(ana.claves, cifrar(conv, token_json),
                             kind=7375, creado=ahora + 1)
        assert ana.publicar(token)[2] is True
        assert lector.ws.recibir()[2]["id"] == token["id"]

        nutzap_id = "ef" * 32
        historial = crear_evento(
            ana.claves,
            cifrar(conv, json.dumps([
                ["direction", "in"], ["amount", "1"], ["unit", "sat"],
                ["e", token["id"], "", "created"],
            ])),
            kind=7376, creado=ahora + 2,
            tags=[["e", nutzap_id, "wss://relay.example.com", "redeemed"]])
        assert ana.publicar(historial)[2] is True
        assert lector.ws.recibir()[2]["id"] == historial["id"]

        quote = crear_evento(
            ana.claves, cifrar(conv, "quote-id-de-ejemplo"),
            kind=7374, creado=ahora + 3,
            tags=[["expiration", str(ahora + 14 * 24 * 3600)],
                  ["mint", "https://mint1.example.com"]])
        assert ana.publicar(quote)[2] is True
        assert lector.ws.recibir()[2]["id"] == quote["id"]
        lector.ws.enviar(["CLOSE", "cashu"])
        print("  en vivo token/historial/quote: OK")

        # Flujo de la spec: authors + kinds, sin AUTH; descifra.
        evs, _ = ana.pedir({"kinds": [17375, 7375],
                            "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {billetera["id"], token["id"]}, evs
        servida = next(e for e in evs if e["id"] == billetera["id"])
        assert descifrar(conv, servida["content"]) == billetera_json
        evs, _ = ana.pedir({"kinds": [7376], "#e": [nutzap_id]})
        assert [e["id"] for e in evs] == [historial["id"]], evs
        print("  REQ authors+kinds, descifra y #e redeemed: OK")

        # Reemplazo de billetera y gasto del token (kind 5 + k).
        billetera2 = crear_evento(
            ana.claves,
            cifrar(conv, json.dumps([
                ["privkey", "ab" * 32],
                ["mint", "https://mint3.example.com"]])),
            kind=17375, creado=ahora + 10)
        assert ana.publicar(billetera2)[2] is True
        evs, _ = ana.pedir({"kinds": [17375],
                            "authors": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [billetera2["id"]], evs

        borrado = crear_evento(
            ana.claves, "", kind=5, creado=ahora + 20,
            tags=[["e", token["id"]], ["k", "7375"]])
        assert ana.publicar(borrado)[2] is True
        evs, _ = ana.pedir({"kinds": [7375],
                            "authors": [ana.claves.publica]})
        assert evs == [], evs
        ok = ana.publicar(token)
        assert ok[2] is False and "NIP-09" in ok[3], ok
        print("  reemplazo 17375 y gasto con kind 5 sin resucitar: OK")

        cifrado = cifrar(conv, "lo que sea")
        rechazos = [
            (17375, billetera_json, []),
            (7375, token_json, []),
            (7376, '[["direction","out"],["amount","4"]]', []),
            (7374, "quote-id-en-claro",
             [["expiration", str(ahora + 3600)],
              ["mint", "https://mint1.example.com"]]),
            (17375, cifrado, [["privkey", "ab" * 32]]),
            (17375, cifrado, [["mint", "https://mint1.example.com"]]),
            (7376, cifrado, [["e", token["id"], "", "created"]]),
            (7374, cifrado, [["expiration", str(ahora + 3600)]]),
            (7374, cifrado, [["mint", "https://mint1.example.com"]]),
        ]
        for i, (kind, content, tags) in enumerate(rechazos):
            e = crear_evento(ana.claves, content, kind=kind,
                             creado=ahora + 30 + i, tags=tags)
            ok = ana.publicar(e)
            assert ok[2] is False and "NIP-60" in ok[3], (i, ok)
        evs, _ = ana.pedir({"kinds": [17375, 7375, 7376, 7374],
                            "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {
            billetera2["id"], historial["id"], quote["id"]}, evs
        print(f"  {len(rechazos)} rechazos sin guardar: OK")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 60 in info["supported_nips"], info
        assert 65 in info["supported_nips"], info
        assert 66 in info["supported_nips"], info
        print("NIP-60 OK")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
