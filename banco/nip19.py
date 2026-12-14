"""NIP-19 en Python puro (stdlib): bech32 + TLV, vectores
oficiales de referencia/nips/19.md. Librería de cliente, no
levanta relay (como nip44.py)."""
CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _polymod(valores):
    gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    chk = 1
    for v in valores:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            if (top >> i) & 1:
                chk ^= gen[i]
    return chk


def _expandir(hrp):
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def _convertir(datos, de, a):
    acc = bits = 0
    out = []
    for valor in datos:
        acc = (acc << de) | valor
        bits += de
        while bits >= a:
            bits -= a
            out.append((acc >> bits) & ((1 << a) - 1))
    if bits:
        out.append((acc << (a - bits)) & ((1 << a) - 1))
    return out


def codificar(hrp, datos):
    conv = _convertir(datos, 8, 5)
    pm = _polymod(_expandir(hrp) + conv + [0] * 6) ^ 1
    chk = [(pm >> (5 * (5 - i))) & 31 for i in range(6)]
    return hrp + "1" + "".join(CHARSET[v] for v in conv + chk)


def decodificar(texto):
    assert len(texto) <= 5000
    assert texto == texto.lower() or texto == texto.upper()
    texto = texto.lower()
    sep = texto.rfind("1")
    hrp, resto = texto[:sep], texto[sep + 1:]
    datos = [CHARSET.index(c) for c in resto]
    assert _polymod(_expandir(hrp) + datos) == 1, "checksum"
    # 5 -> 8 estricto: sobran <5 bits y en cero.
    acc = bits = 0
    out = bytearray()
    for valor in datos[:-6]:
        acc = (acc << 5) | valor
        bits += 5
        while bits >= 8:
            bits -= 8
            out.append((acc >> bits) & 0xFF)
    assert bits < 5 and ((acc << (8 - bits)) & 0xFF) == 0, "relleno"
    return hrp, bytes(out)


def tlv(tipo, valor):
    assert len(valor) <= 255
    return bytes([tipo, len(valor)]) + valor


def main():
    pub = bytes.fromhex(
        "3bf0c63fcb93463407af97a5e5ee64fa883d107ef9e558472c4eb9aaaefa459d")
    npub = codificar("npub", pub)
    assert npub == ("npub180cvv07tjdrrgpa0j7j7tmnyl2yr6yr7l8j4s3evf6u64th6"
                    "gkwsyjh6w6"), npub
    hrp, datos = decodificar(
        "npub10elfcs4fr0l0r8af98jlmgdh9c8tcxjvz9qkw038js35mp4dma8qzvjptg")
    assert hrp == "npub" and datos.hex() == (
        "7e7e9c42a91bfef19fa929e5fda1b72e0ebc1a4c1141673e2794234d86addf4e")
    hrp, datos = decodificar(
        "nsec1vl029mgpspedva04g90vltkh6fvh240zqtv9k0t9af8935ke9laqsnlfe5")
    assert hrp == "nsec" and datos.hex() == (
        "67dea2ed018072d675f5415ecfaed7d2597555e202d85b3d65ea4e58d2d92ffa")
    perfil = codificar("nprofile", tlv(0, pub)
                       + tlv(1, b"wss://r.x.com")
                       + tlv(1, b"wss://djbas.sadkb.com"))
    assert perfil == (
        "nprofile1qqsrhuxx8l9ex335q7he0f09aej04zpazpl0ne2cgukyawd24mayt8g"
        "pp4mhxue69uhhytnc9e3k7mgpz4mhxue69uhkg6nzv9ejuumpv34kytnrdaksjlyr9p"
    ), perfil
    # Ida y vuelta nevent/naddr/note/nrelay.
    for hrp2, carga in [
        ("note", pub),
        ("nevent", tlv(0, pub) + tlv(2, pub) + tlv(3, (1).to_bytes(4, "big"))),
        ("naddr", tlv(0, b"mi-articulo") + tlv(2, pub)
         + tlv(3, (30023).to_bytes(4, "big"))),
        ("nrelay", tlv(0, b"wss://r.x.com")),
    ]:
        h, d = decodificar(codificar(hrp2, carga))
        assert h == hrp2 and d == carga, hrp2
    print("NIP-19 banco Python (vectores oficiales + TLV): OK")


if __name__ == "__main__":
    main()
