"""NIP-49 (`ncryptsec`) en Python puro (stdlib): scrypt de
hashlib + XChaCha20-Poly1305 propio + bech32 de nip19.py.
Contraseña normalizada NFKC con unicodedata, como pide la
spec. Librería de cliente, no levanta relay (como nip44.py):
el relay nunca ve la clave privada ni la contraseña."""
import hashlib
import secrets
import struct
import unicodedata

from nip19 import codificar, decodificar

# Tope de log_n al descifrar: un ncryptsec ajeno con log_n=22
# pediría 4 GiB de RAM en scrypt; 20 (1 GiB) ya es el máximo
# que la tabla de la spec marca como usable en una compu rápida.
LOG_N_MAX = 20


def _cuarto(s, a, b, c, d):
    def rot(v, n):
        return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF
    s[a] = (s[a] + s[b]) & 0xFFFFFFFF; s[d] = rot(s[d] ^ s[a], 16)
    s[c] = (s[c] + s[d]) & 0xFFFFFFFF; s[b] = rot(s[b] ^ s[c], 12)
    s[a] = (s[a] + s[b]) & 0xFFFFFFFF; s[d] = rot(s[d] ^ s[a], 8)
    s[c] = (s[c] + s[d]) & 0xFFFFFFFF; s[b] = rot(s[b] ^ s[c], 7)


def _rondas(estado):
    s = estado[:]
    for _ in range(10):
        _cuarto(s, 0, 4, 8, 12); _cuarto(s, 1, 5, 9, 13)
        _cuarto(s, 2, 6, 10, 14); _cuarto(s, 3, 7, 11, 15)
        _cuarto(s, 0, 5, 10, 15); _cuarto(s, 1, 6, 11, 12)
        _cuarto(s, 2, 7, 8, 13); _cuarto(s, 3, 4, 9, 14)
    return s


def _hchacha20(clave, nonce16):
    estado = list(struct.unpack("<4I", b"expand 32-byte k")
                  + struct.unpack("<8I", clave)
                  + struct.unpack("<4I", nonce16))
    s = _rondas(estado)
    return struct.pack("<8I", s[0], s[1], s[2], s[3],
                       s[12], s[13], s[14], s[15])


def _chacha20(clave, nonce12, datos, contador):
    estado0 = list(struct.unpack("<4I", b"expand 32-byte k")
                   + struct.unpack("<8I", clave) + (contador,)
                   + struct.unpack("<3I", nonce12))
    salida = bytearray()
    for off in range(0, len(datos), 64):
        estado0[12] = contador
        contador += 1
        s = _rondas(estado0)
        bloque = struct.pack(
            "<16I", *[((s[i] + estado0[i]) & 0xFFFFFFFF)
                      for i in range(16)])
        salida += bytes(x ^ y for x, y in
                        zip(datos[off:off + 64], bloque))
    return bytes(salida)


def _poly1305(clave32, datos):
    r = int.from_bytes(clave32[:16], "little") & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(clave32[16:], "little")
    p = (1 << 130) - 5
    acc = 0
    for off in range(0, len(datos), 16):
        bloque = datos[off:off + 16]
        n = int.from_bytes(bloque, "little") + (1 << (8 * len(bloque)))
        acc = ((acc + n) * r) % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, "little")


def _aead(clave, nonce24, datos, aad, cifrando):
    """XChaCha20-Poly1305: devuelve cifrado+tag al cifrar, o el
    texto plano al descifrar (ValueError si el tag no da)."""
    subclave = _hchacha20(clave, nonce24[:16])
    nonce12 = b"\x00" * 4 + nonce24[16:]
    clave_poly = _chacha20(subclave, nonce12, b"\x00" * 32, 0)
    if cifrando:
        cuerpo = _chacha20(subclave, nonce12, datos, 1)
    else:
        cuerpo, tag = datos[:-16], datos[-16:]
    def pad(x):
        return b"\x00" * ((16 - len(x) % 16) % 16)
    mac_datos = (aad + pad(aad) + cuerpo + pad(cuerpo)
                 + struct.pack("<QQ", len(aad), len(cuerpo)))
    tag_ok = _poly1305(clave_poly, mac_datos)
    if cifrando:
        return cuerpo + tag_ok
    if not secrets.compare_digest(tag, tag_ok):
        raise ValueError("ncryptsec: contraseña incorrecta o datos tocados")
    return _chacha20(subclave, nonce12, cuerpo, 1)


def _clave_simetrica(password, sal, log_n):
    normalizada = unicodedata.normalize("NFKC", password)
    return hashlib.scrypt(normalizada.encode("utf-8"), salt=sal,
                          n=1 << log_n, r=8, p=1, dklen=32,
                          maxmem=2048 * (1 << log_n) + 1024 * 1024)


def cifrar(privada, password, log_n=16, seguridad=2, sal=None,
           nonce=None):
    """privada: 32 bytes crudos. seguridad: 0 insegura conocida,
    1 no, 2 no se sabe. Devuelve el ncryptsec bech32."""
    assert len(privada) == 32
    assert 1 <= log_n <= LOG_N_MAX
    assert seguridad in (0, 1, 2)
    sal = sal if sal is not None else secrets.token_bytes(16)
    nonce = nonce if nonce is not None else secrets.token_bytes(24)
    assert len(sal) == 16 and len(nonce) == 24
    clave = _clave_simetrica(password, sal, log_n)
    cifrado = _aead(clave, nonce, privada, bytes([seguridad]), True)
    carga = bytes([2, log_n]) + sal + nonce + bytes([seguridad]) + cifrado
    assert len(carga) == 91
    return codificar("ncryptsec", carga)


def descifrar(ncryptsec, password):
    """Devuelve (privada 32 bytes, seguridad, log_n)."""
    hrp, carga = decodificar(ncryptsec)
    if hrp != "ncryptsec" or len(carga) != 91:
        raise ValueError("ncryptsec: prefijo o largo inválido")
    if carga[0] != 2:
        raise ValueError("ncryptsec: versión no soportada")
    log_n, sal, nonce = carga[1], carga[2:18], carga[18:42]
    seguridad, cifrado = carga[42], carga[43:]
    if not 1 <= log_n <= LOG_N_MAX:
        raise ValueError("ncryptsec: log_n fuera de rango")
    if seguridad not in (0, 1, 2):
        raise ValueError("ncryptsec: byte de seguridad inválido")
    clave = _clave_simetrica(password, sal, log_n)
    privada = _aead(clave, nonce, cifrado, bytes([seguridad]), False)
    return privada, seguridad, log_n


def main():
    # Vector oficial de referencia/nips/49.md.
    vector = ("ncryptsec1qgg9947rlpvqu76pj5ecreduf9jxhselq2nae2kghhvd5"
              "g7dgjtcxfqtd67p9m0w57lspw8gsq6yphnm8623nsl8xn9j4jdzz84z"
              "m3frztj3z7s35vpzmqf6ksu8r89qk5z2zxfmu5gv8th8wclt0h4p")
    privada, seguridad, log_n = descifrar(vector, "nostr")
    assert privada.hex() == (
        "3501454135014541350145413501453fefb02227e449e57cf4d3a3ce05378683")
    assert log_n == 16 and seguridad in (0, 1, 2), (log_n, seguridad)
    # Normalización NFKC de la spec: la forma sin normalizar y la
    # normalizada son la misma contraseña.
    cruda = "ÅΩẛ̣"
    normalizada = unicodedata.normalize("NFKC", cruda)
    assert [hex(ord(c)) for c in normalizada] == ["0xc5", "0x3a9", "0x1e69"]
    # Ida y vuelta con log_n bajo (rápido) y contraseña unicode:
    # cifrar con la cruda, descifrar con la normalizada.
    sec = bytes(range(1, 33))
    nc = cifrar(sec, cruda, log_n=10, seguridad=1)
    assert nc.startswith("ncryptsec1") and len(nc) == 162, nc
    assert descifrar(nc, normalizada) == (sec, 1, 10)
    # Contraseña incorrecta y byte de seguridad tocado: rechazo.
    for malo in ("otra",):
        try:
            descifrar(nc, malo)
            raise AssertionError("aceptó contraseña incorrecta")
        except ValueError:
            pass
    hrp, carga = decodificar(nc)
    tocada = bytearray(carga)
    tocada[42] = 0  # el AAD ya no coincide con el tag
    try:
        descifrar(codificar(hrp, bytes(tocada)), cruda)
        raise AssertionError("aceptó AAD tocado")
    except ValueError:
        pass
    print("NIP-49 banco Python (vector oficial + NFKC + rechazos): OK")


if __name__ == "__main__":
    main()
