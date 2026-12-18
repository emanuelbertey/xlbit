"""Banco Python NIP-0A experimental (PAKRR, borrador PR #2582).

No entra en correr_todos.py: es experimental y apagado por
defecto, no uno de los 98 declarados. Se corre a mano:

    python3 banco/nip0a.py

Sin el flag: NIP-11 no declara 0A y el kind 20007 se rechaza.
Con experimental = ["nip-0a"] en relay.toml: declara 0A,
acepta el sobre 20007 con registros _write TXT y el gateway
local sirve GET /<npub> con el paquete guardado.
"""
import base64
import os
import struct
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from nip19 import codificar  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def paquete_dns(relays, ttl=3600):
    out = struct.pack(">HHHHHH", 0, 0x8400, 0, len(relays), 0, 0)
    for relay in relays:
        valor = relay.encode()
        out += b"\x06_write\x00" + struct.pack(">HHI", 16, 1, ttl)
        out += struct.pack(">H", len(valor) + 1) + bytes([len(valor)]) + valor
    return out


def sobre(cli, relays):
    return crear_evento(
        cli.claves, base64.b64encode(paquete_dns(relays)).decode(), kind=20007)


def main():
    # Sin flag: no declara ni acepta.
    proc, url = arrancar_relay()
    try:
        info = info11(url)
        assert "0A" not in info["supported_nip_extensions"], info
        assert "experimental_nips" not in info, info
        cli = Cliente(url)
        ok = cli.publicar(sobre(cli, ["wss://relay.example.com/"]))
        assert ok[2] is False and "experimental" in ok[3], ok
        cli.cerrar()
    finally:
        proc.terminate(); proc.wait(timeout=10)

    # Con flag en relay.toml: declara, acepta y sirve gateway.
    with tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False) as f:
        f.write('[server]\nexperimental = ["nip-0a", "nip-falso"]\n')
        toml = f.name
    proc, url = arrancar_relay({"RELAY_CONFIG": toml})
    try:
        info = info11(url)
        assert "0A" in info["supported_nip_extensions"], info
        assert info["experimental_nips"] == ["nip-0a"], info
        cli = Cliente(url)
        ok = cli.publicar(sobre(cli, ["wss://relay.example.com/"]))
        assert ok[2] is True, ok
        npub = codificar("npub", bytes.fromhex(cli.claves.publica))
        http = "http://" + url.removeprefix("ws://") + "/" + npub
        with urllib.request.urlopen(http, timeout=10) as r:
            assert r.status == 200
            cuerpo = r.read()
        assert b"wss://relay.example.com/" in cuerpo, cuerpo
        cli.cerrar()
        print("NIP-0A experimental banco Python: OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)
        os.unlink(toml)


if __name__ == "__main__":
    main()
