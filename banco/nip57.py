"""Banco Python NIP-57 zaps contra el relay Dart.

La nota de Beto trae tags zap de splits (Ana peso 2, Carla
peso 1), Ana arma el zap request 9734 (publicarlo en el relay
se rechaza: va al callback LNURL) y el servidor LNURL publica
el receipt 9735 con factura BOLT11 armada acá (bech32, campo
h = SHA-256 del description, p = SHA-256 del preimage, monto
HRP lnbc10n = 1000 millisats = tag amount), que llega en vivo
y se consulta por #p/#e. Rechazos: content no vacío, bolt11
checksum roto, description que no hashea, preimage que no
coincide, amount distinto de la factura, request sin relays,
p del receipt distinto del request y tag zap con peso cero.
NIP-11 declara 57 (con 65/66 declarados).

Uso: python3 banco/nip57.py
"""
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def a5bits(datos):
    acc = bits = 0
    out = []
    for b in datos:
        acc = (acc << 8) | b
        bits += 8
        while bits >= 5:
            bits -= 5
            out.append((acc >> bits) & 31)
    if bits:
        out.append((acc << (5 - bits)) & 31)
    return out


def bech32(hrp, datos5):
    valores = ([ord(c) >> 5 for c in hrp] + [0]
               + [ord(c) & 31 for c in hrp] + datos5 + [0] * 6)
    chk = 1
    for v in valores:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i, gen in enumerate(
                [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD,
                 0x2A1462B3]):
            if (top >> i) & 1:
                chk ^= gen
    checksum = [((chk ^ 1) >> (5 * (5 - i))) & 31 for i in range(6)]
    return hrp + "1" + "".join(CHARSET[v] for v in datos5 + checksum)


def bolt11(hrp, descripcion, preimage):
    def campo(tipo, datos5):
        return [tipo, len(datos5) // 32, len(datos5) % 32] + datos5

    ts = int(time.time())
    datos = ([(ts >> (5 * i)) & 31 for i in range(6, -1, -1)]
             + campo(1, a5bits(hashlib.sha256(preimage).digest()))
             + campo(23, a5bits(
                 hashlib.sha256(descripcion.encode()).digest()))
             + [0] * 104)
    return bech32(hrp, datos)


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, carla, servidor, lector = (Cliente(url)
                                              for _ in range(5))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "zaps", {"kinds": [9735]}])
        assert lector.ws.recibir()[0] == "EOSE"

        nota = crear_evento(
            beto.claves, "relay en Dart, zaps bienvenidos",
            kind=1, creado=ahora,
            tags=[["zap", ana.claves.publica,
                   "wss://relay.example.com", "2"],
                  ["zap", carla.claves.publica,
                   "wss://relay.example.com", "1"]])
        assert beto.publicar(nota)[2] is True

        lnurl = bech32("lnurl", a5bits(
            b"https://lnurl.example.com/callback"))

        def request(tags=None, creado=ahora + 10):
            return crear_evento(
                ana.claves, "buen relay", kind=9734, creado=creado,
                tags=tags or [["relays", "wss://relay.example.com"],
                              ["amount", "1000"],
                              ["lnurl", lnurl],
                              ["p", beto.claves.publica],
                              ["e", nota["id"]]])

        pedido = request()
        descripcion = json.dumps(pedido, separators=(",", ":"),
                                 ensure_ascii=False)

        # El request va al callback LNURL, no al relay.
        ok = ana.publicar(pedido)
        assert ok[2] is False and "NIP-57" in ok[3], ok

        preimage = bytes(range(1, 33))
        factura = bolt11("lnbc10n", descripcion, preimage)
        reloj = [ahora + 20]

        def receipt(tags=None, content=""):
            reloj[0] += 10
            return crear_evento(
                servidor.claves, content, kind=9735,
                creado=reloj[0],
                tags=tags or [["bolt11", factura],
                              ["description", descripcion],
                              ["p", beto.claves.publica],
                              ["P", ana.claves.publica],
                              ["e", nota["id"]],
                              ["preimage", preimage.hex()]])

        recibo = receipt()
        assert servidor.publicar(recibo)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == recibo["id"], vivo
        print(f"  en vivo receipt 9735: {factura}")
        lector.ws.enviar(["CLOSE", "zaps"])

        def pedir(sub, filtro):
            lector.ws.enviar(["REQ", sub, filtro])
            eventos = []
            while True:
                m = lector.ws.recibir()
                if m[0] == "EOSE":
                    lector.ws.enviar(["CLOSE", sub])
                    return eventos
                eventos.append(m[2])

        por_p = pedir("por-p", {"kinds": [9735],
                                "#p": [beto.claves.publica]})
        assert [e["id"] for e in por_p] == [recibo["id"]], por_p
        por_e = pedir("por-e", {"kinds": [9735], "#e": [nota["id"]]})
        assert [e["id"] for e in por_e] == [recibo["id"]], por_e
        assert pedir("requests", {"kinds": [9734]}) == []

        def desc_de(tags, creado):
            return json.dumps(request(tags, creado),
                              separators=(",", ":"),
                              ensure_ascii=False)

        sin_relays = desc_de([["amount", "1000"],
                              ["p", beto.claves.publica],
                              ["e", nota["id"]]], ahora + 100)
        amount_distinto = desc_de(
            [["relays", "wss://relay.example.com"],
             ["amount", "2000"],
             ["p", beto.claves.publica],
             ["e", nota["id"]]], ahora + 101)

        def tags_con(desc, resto=None):
            return [["bolt11", bolt11("lnbc10n", desc, preimage)],
                    ["description", desc],
                    *(resto or [["p", beto.claves.publica],
                                ["e", nota["id"]]])]

        rechazos = [
            ("content no vacío", receipt(content="gracias")),
            ("bolt11 checksum roto", receipt(tags=[
                ["bolt11", factura[:-1] + "q"],
                ["description", descripcion],
                ["p", beto.claves.publica],
                ["e", nota["id"]]])),
            ("description no hashea",
             receipt(tags=[["bolt11", factura],
                           ["description", descripcion + " "],
                           ["p", beto.claves.publica],
                           ["e", nota["id"]]])),
            ("preimage no coincide", receipt(tags=[
                ["bolt11", factura],
                ["description", descripcion],
                ["p", beto.claves.publica],
                ["e", nota["id"]],
                ["preimage", "cd" * 32]])),
            ("amount distinto de la factura",
             receipt(tags=tags_con(amount_distinto))),
            ("request sin relays",
             receipt(tags=tags_con(sin_relays))),
            ("p distinto del request", receipt(tags=[
                ["bolt11", factura],
                ["description", descripcion],
                ["p", carla.claves.publica],
                ["e", nota["id"]]])),
        ]
        for nombre, evento in rechazos:
            ok = servidor.publicar(evento)
            assert ok[2] is False and "NIP-57" in ok[3], (nombre, ok)
        print(f"  {len(rechazos)} receipts rechazados sin guardar")

        split_roto = crear_evento(
            beto.claves, "split roto", kind=1, creado=ahora + 200,
            tags=[["zap", ana.claves.publica,
                   "wss://relay.example.com", "0"]])
        ok = beto.publicar(split_roto)
        assert ok[2] is False and "NIP-57" in ok[3], ok

        guardados = pedir("guardados", {"kinds": [9735]})
        assert [e["id"] for e in guardados] == [recibo["id"]], guardados

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 57 in info["supported_nips"], info
        assert 65 in info["supported_nips"], info
        assert 66 in info["supported_nips"], info
        print("NIP-57 OK")
    finally:
        proc.kill()


if __name__ == "__main__":
    main()
