"""NIP-44 v2 en Python puro (stdlib): ECDH secp256k1 + HKDF +
ChaCha20 + HMAC-SHA256. Verificado contra los vectores oficiales
que trae rust-nostr en referencia/ (ver selftest abajo)."""
import base64
import hashlib
import hmac as hmac_mod
import secrets
import struct

from claves import P, _mult


def _lift_x(x):
    """Punto con esa x y y par (x-only BIP-340)."""
    y2 = (pow(x, 3, P) + 7) % P
    y = pow(y2, (P + 1) // 4, P)
    if y * y % P != y2:
        raise ValueError("pubkey x-only inválida")
    return x, y if y % 2 == 0 else P - y


def clave_conversacion(privada_int, publica_hex):
    compartido = _mult(privada_int, _lift_x(int(publica_hex, 16)))
    if compartido is None:
        raise ValueError("ECDH en infinito")
    # HKDF-extract(salt="nip44-v2", IKM=x compartida)
    return hmac_mod.new(b"nip44-v2", compartido[0].to_bytes(32, "big"),
                        hashlib.sha256).digest()


def _claves_mensaje(conv, nonce):
    # HKDF-expand(conv, info=nonce, 76 bytes)
    salida, bloque, i = b"", b"", 1
    while len(salida) < 76:
        bloque = hmac_mod.new(conv, bloque + nonce + bytes([i]),
                              hashlib.sha256).digest()
        salida += bloque
        i += 1
    return salida[:32], salida[32:44], salida[44:76]


def _chacha20(clave, nonce12, datos):
    def rot(v, c):
        return ((v << c) | (v >> (32 - c))) & 0xFFFFFFFF

    def qr(s, a, b, c, d):
        s[a] = (s[a] + s[b]) & 0xFFFFFFFF; s[d] = rot(s[d] ^ s[a], 16)
        s[c] = (s[c] + s[d]) & 0xFFFFFFFF; s[b] = rot(s[b] ^ s[c], 12)
        s[a] = (s[a] + s[b]) & 0xFFFFFFFF; s[d] = rot(s[d] ^ s[a], 8)
        s[c] = (s[c] + s[d]) & 0xFFFFFFFF; s[b] = rot(s[b] ^ s[c], 7)

    const = b"expand 32-byte k"
    estado0 = list(struct.unpack("<4I", const) + struct.unpack("<8I", clave)
                   + (0,) + struct.unpack("<3I", nonce12))
    salida = bytearray()
    contador = 0
    for off in range(0, len(datos), 64):
        s = estado0[:]
        s[12] = contador
        contador += 1
        for _ in range(10):
            qr(s, 0, 4, 8, 12); qr(s, 1, 5, 9, 13)
            qr(s, 2, 6, 10, 14); qr(s, 3, 7, 11, 15)
            qr(s, 0, 5, 10, 15); qr(s, 1, 6, 11, 12)
            qr(s, 2, 7, 8, 13); qr(s, 3, 4, 9, 14)
        flujo = struct.pack("<16I", *[((a + b) & 0xFFFFFFFF)
                                      for a, b in zip(s, estado0)])
        # el contador va en la palabra 12 del estado inicial sumado
        bloque = datos[off:off + 64]
        salida += bytes(x ^ y for x, y in zip(bloque, flujo))
        estado0[12] = contador
    return bytes(salida)


def _padding(n):
    if n <= 32:
        return 32
    potencia = 1 << ((n - 1).bit_length())
    chunk = 32 if potencia <= 256 else potencia // 8
    return chunk * (((n - 1) // chunk) + 1)


def cifrar(conv, texto, nonce=None):
    plano = texto.encode()
    if not plano or len(plano) > 4294967295:
        raise ValueError("largo fuera de rango NIP-44 v2")
    nonce = nonce or secrets.token_bytes(32)
    clave, nonce12, clave_mac = _claves_mensaje(conv, nonce)
    if len(plano) < 65536:
        prefijo = len(plano).to_bytes(2, "big")
    else:  # prefijo extendido: 2 ceros + u32
        prefijo = b"\x00\x00" + len(plano).to_bytes(4, "big")
    relleno = prefijo + plano
    relleno += b"\x00" * (_padding(len(plano)) - len(plano))
    cifrado = _chacha20(clave, nonce12, relleno)
    mac = hmac_mod.new(clave_mac, nonce + cifrado, hashlib.sha256).digest()
    return base64.b64encode(b"\x02" + nonce + cifrado + mac).decode()


def descifrar(conv, payload_b64):
    crudo = base64.b64decode(payload_b64)
    if len(crudo) < 99 or crudo[0] != 2:
        raise ValueError("payload NIP-44 inválido")
    nonce, cifrado, mac = crudo[1:33], crudo[33:-32], crudo[-32:]
    clave, nonce12, clave_mac = _claves_mensaje(conv, nonce)
    esperado = hmac_mod.new(clave_mac, nonce + cifrado,
                            hashlib.sha256).digest()
    if not hmac_mod.compare_digest(mac, esperado):
        raise ValueError("HMAC NIP-44 inválido")
    relleno = _chacha20(clave, nonce12, cifrado)
    primero = int.from_bytes(relleno[:2], "big")
    if primero == 0:  # prefijo extendido de 6 bytes
        n = int.from_bytes(relleno[2:6], "big")
        prefijo = 6
        if n < 65536:
            raise ValueError("padding NIP-44 inválido")
    else:
        n, prefijo = primero, 2
    if n == 0 or prefijo + _padding(n) != len(relleno):
        raise ValueError("padding NIP-44 inválido")
    return relleno[prefijo:prefijo + n].decode()


if __name__ == "__main__":
    # Vectores oficiales NIP-44 v2 (rust-nostr referencia/).
    conv = clave_conversacion(1, "c6047f9441ed7d6d3045406e95c07cd85c778e4b8"
                              "cef3ca7abac09b95c709ee5")  # pub de sec=2
    assert conv.hex() == ("c41c775356fd92eadc63ff5a0dc1da211b268cbea223167"
                          "67095b2871ea1412d"), conv.hex()
    payload = cifrar(conv, "a", nonce=(1).to_bytes(32, "big"))
    assert payload == ("AgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABee0G5VSK0"
                       "/9YypIObAtDKfYEAjD35uVkHyB0F4DwrcNaCXlCWZKaArsGrY6M9w"
                       "nuTMxWfp1RTN9Xga8no+kF5Vsb"), payload
    assert descifrar(conv, payload) == "a"
    # Prefijo extendido (tabla de la spec): sha256 del payload.
    for largo, esperado in (
            (65535, "6d8c2810d1e870fbaa1f0a0937126cca837a15f9260e27060c"
                    "331d70a3c0bc84"),
            (65536, "b7b4edb36ba92e267d322d56d9aebc22e7fa96ff52e3c12adc"
                    "07f07a43cbc616"),
            (65537, "eeb7c7c5373894ea2c1547cfd3ccb15d5a0b2d619da852e5c79"
                    "df792dcc9e435")):
        texto = "a" * largo
        payload = cifrar(conv, texto, nonce=(1).to_bytes(32, "big"))
        assert hashlib.sha256(payload.encode()).hexdigest() == esperado
        assert descifrar(conv, payload) == texto
    print("NIP-44 v2 banco Python: vectores oficiales OK")
