"""NIP-06 en Python puro (stdlib): BIP39 (checksum + PBKDF2) +
BIP32 ruta m/44'/1237'/cuenta'/0/0. Implementación independiente
de lib/nip06.dart para cruzarla: mismos vectores oficiales de
referencia/nips/06.md. La lista de palabras se lee de
palabras_bip39.dart del paquete ndart (el motor).
"""
import hashlib
import hmac as hmac_mod
import re
from pathlib import Path

from claves import G, N, _mult

def _ruta_ndart():
    """Ubica el paquete ndart vía package_config (git o path)."""
    import json
    raiz = Path(__file__).parent.parent
    cfg = json.loads((raiz / ".dart_tool" / "package_config.json")
                     .read_text())
    for pkg in cfg["packages"]:
        if pkg["name"] == "ndart":
            uri = pkg["rootUri"]
            if uri.startswith("file://"):
                return Path(uri[7:])
            return (raiz / ".dart_tool" / uri).resolve()
    raise RuntimeError("ndart no está en package_config; dart pub get")


_TEXTO = (_ruta_ndart() / "lib" / "palabras_bip39.dart").read_text()
PALABRAS = " ".join(re.findall(r"'([a-z ]+)'", _TEXTO)).split()
assert len(PALABRAS) == 2048
_INDICE = {p: i for i, p in enumerate(PALABRAS)}


def frase_a_entropia(frase):
    palabras = frase.split(" ")
    if len(palabras) not in (12, 15, 18, 21, 24):
        raise ValueError(f"cantidad de palabras: {len(palabras)}")
    bits = 0
    for palabra in palabras:
        if palabra not in _INDICE:
            raise ValueError(f"fuera de lista: {palabra}")
        bits = (bits << 11) | _INDICE[palabra]
    bits_checksum = len(palabras) * 11 // 33
    entropia = (bits >> bits_checksum).to_bytes(
        (len(palabras) * 11 - bits_checksum) // 8, "big")
    esperado = hashlib.sha256(entropia).digest()[0] >> (8 - bits_checksum)
    if bits & ((1 << bits_checksum) - 1) != esperado:
        raise ValueError("checksum BIP39 no coincide")
    return entropia


def semilla(frase, passphrase=""):
    return hashlib.pbkdf2_hmac(
        "sha512", frase.encode(), ("mnemonic" + passphrase).encode(),
        2048, 64)


def _hijo(privada, cadena, indice):
    if indice >= 0x80000000:
        datos = b"\x00" + privada + indice.to_bytes(4, "big")
    else:
        x, y = _mult(int.from_bytes(privada, "big"), G)
        datos = (b"\x03" if y % 2 else b"\x02") + x.to_bytes(32, "big") \
            + indice.to_bytes(4, "big")
    i = hmac_mod.new(cadena, datos, hashlib.sha512).digest()
    hija = (int.from_bytes(i[:32], "big")
            + int.from_bytes(privada, "big")) % N
    if hija == 0 or int.from_bytes(i[:32], "big") >= N:
        raise ValueError("derivación BIP32 inválida")
    return hija.to_bytes(32, "big"), i[32:]


def derivar(frase, cuenta=0, passphrase=""):
    """(privada_hex, publica_hex) por la ruta NIP-06."""
    frase_a_entropia(frase)
    maestra = hmac_mod.new(b"Bitcoin seed", semilla(frase, passphrase),
                           hashlib.sha512).digest()
    privada, cadena = maestra[:32], maestra[32:]
    for indice in (44, 1237, cuenta):
        privada, cadena = _hijo(privada, cadena, indice + 0x80000000)
    privada, cadena = _hijo(privada, cadena, 0)
    privada, cadena = _hijo(privada, cadena, 0)
    x, _y = _mult(int.from_bytes(privada, "big"), G)
    return privada.hex(), x.to_bytes(32, "big").hex()


if __name__ == "__main__":
    vectores = [
        ("leader monkey parrot ring guide accident before fence "
         "cannon height naive bean",
         "7f7ff03d123792d6ac594bfa67bf6d0c0ab55b6b1fdb6249303fe861f1ccba9a",
         "17162c921dc4d2518f9a101db33695df1afb56ab82f5ff3e5da6eec3ca5cd917"),
        ("what bleak badge arrange retreat wolf trade produce cricket "
         "blur garlic valid proud rude strong choose busy staff weather "
         "area salt hollow arm fade",
         "c15d739894c81a2fcfd3a2df85a0d2c0dbc47a280d092799f144d73d7ae78add",
         "d41b22899549e1f3d335a31002cfd382174006e166d3e658e3a5eecdb6463573"),
    ]
    for frase, privada, publica in vectores:
        assert derivar(frase) == (privada, publica), frase
    for mala in ("leader monkey parrot ring guide accident before "
                 "fence cannon height naive zoo",
                 "abandon ability able"):
        try:
            derivar(mala)
        except ValueError:
            pass
        else:
            raise AssertionError(f"debió rechazar: {mala}")
    print("nip06.py: vectores oficiales OK")
