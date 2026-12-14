"""Claves Nostr y firma Schnorr BIP-340, Python puro (stdlib)."""
import hashlib
import secrets

P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _sumar(a, b):
    if a is None:
        return b
    if b is None:
        return a
    x1, y1 = a
    x2, y2 = b
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    if a == b:
        m = 3 * x1 * x1 * pow(2 * y1, P - 2, P) % P
    else:
        m = (y2 - y1) * pow(x2 - x1, P - 2, P) % P
    x3 = (m * m - x1 - x2) % P
    return x3, (m * (x1 - x3) - y1) % P


def _mult(k, punto=G):
    r = None
    while k:
        if k & 1:
            r = _sumar(r, punto)
        punto = _sumar(punto, punto)
        k >>= 1
    return r


def _hash(tag, datos):
    t = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(t + t + datos).digest()


class Claves:
    """Par de claves: privada ajustada a y par (x-only), pública hex."""

    def __init__(self, privada=None):
        d = privada or secrets.randbelow(N - 1) + 1
        x, y = _mult(d)
        self.d = d if y % 2 == 0 else N - d
        self.publica = x.to_bytes(32, "big").hex()

    def firmar(self, mensaje32: bytes) -> str:
        pub = bytes.fromhex(self.publica)
        aux = secrets.token_bytes(32)
        t = (self.d ^ int.from_bytes(_hash("BIP0340/aux", aux), "big"))
        k0 = int.from_bytes(
            _hash("BIP0340/nonce",
                  t.to_bytes(32, "big") + pub + mensaje32), "big") % N
        if k0 == 0:
            raise ValueError("nonce cero, reintentar")
        rx, ry = _mult(k0)
        k = k0 if ry % 2 == 0 else N - k0
        e = int.from_bytes(
            _hash("BIP0340/challenge",
                  rx.to_bytes(32, "big") + pub + mensaje32), "big") % N
        return (rx.to_bytes(32, "big")
                + ((k + e * self.d) % N).to_bytes(32, "big")).hex()
