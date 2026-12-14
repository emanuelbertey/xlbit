"""NIP-21 en Python puro (stdlib): URI `nostr:` sobre entidades
NIP-19 (banco/nip19.py), ejemplos de referencia/nips/21.md.
Librería de cliente, no levanta relay (como nip19.py): el relay
no exige la URI en el content, tratar menciones es del cliente
lector (NIP-27). `nsec` nunca va en una URI compartible.
"""
from nip19 import codificar, decodificar, tlv

PERMITIDAS = {"npub", "note", "nprofile", "nevent", "naddr", "nrelay"}


def _validar(entidad):
    hrp, datos = decodificar(entidad)
    assert hrp in PERMITIDAS, f"{hrp} no va en una URI nostr:"
    if hrp in ("npub", "note"):
        assert len(datos) == 32, hrp
    return hrp, datos


def uri_nostr(entidad):
    entidad = entidad.strip()
    _validar(entidad)
    return "nostr:" + entidad.lower()


def decodificar_uri(uri):
    assert uri[:6].lower() == "nostr:" and len(uri) > 6, uri
    entidad = uri[6:]
    assert entidad.strip() == entidad, "blancos alrededor"
    assert not any(c in entidad for c in "/?#"), "ruta/query/fragmento"
    return _validar(entidad)


def main():
    pub = bytes.fromhex(
        "3bf0c63fcb93463407af97a5e5ee64fa883d107ef9e558472c4eb9aaaefa459d")
    # Ejemplos de la spec.
    hrp, datos = decodificar_uri(
        "nostr:npub1sn0wdenkukak0d9dfczzeacvhkrgz92ak56egt7vdgzn8pv2wfqqhrjdv9")
    assert hrp == "npub" and len(datos) == 32
    hrp, datos = decodificar_uri(
        "nostr:nprofile1qqsrhuxx8l9ex335q7he0f09aej04zpazpl0ne2cgukyawd24"
        "mayt8gpp4mhxue69uhhytnc9e3k7mgpz4mhxue69uhkg6nzv9ejuumpv34kytnrd"
        "aksjlyr9p")
    assert hrp == "nprofile" and datos[:2] == bytes([0, 32])
    assert datos[2:34] == pub
    hrp, _ = decodificar_uri(
        "nostr:nevent1qqstna2yrezu5wghjvswqqculvvwxsrcvu7uc0f78gan4xqhvz"
        "49d9spr3mhxue69uhkummnw3ez6un9d3shjtn4de6x2argwghx6egpr4mhxue69u"
        "hkummnw3ez6ur4vgh8wetvd3hhyer9wghxuet5nxnepm")
    assert hrp == "nevent"
    hrp, _ = decodificar_uri(
        "nostr:naddr1qqyrzwrxvc6ngvfkqyghwumn8ghj7enfv96x5ctx9e3k7mgzyq"
        "alp33lewf5vdq847t6te0wvnags0gs0mu72kz8938tn24wlfze6qcyqqq823c"
        "ph95ag")
    assert hrp == "naddr"
    # Ida y vuelta de cada entidad permitida.
    assert uri_nostr(codificar("npub", pub)) == (
        "nostr:npub180cvv07tjdrrgpa0j7j7tmnyl2yr6yr7l8j4s3evf6u64th6"
        "gkwsyjh6w6")
    for hrp2, carga in [
        ("note", pub),
        ("nprofile", tlv(0, pub) + tlv(1, b"wss://r.x.com")),
        ("nevent", tlv(0, pub) + tlv(2, pub)
         + tlv(3, (1).to_bytes(4, "big"))),
        ("naddr", tlv(0, b"mi-articulo") + tlv(2, pub)
         + tlv(3, (30023).to_bytes(4, "big"))),
        ("nrelay", tlv(0, b"wss://r.x.com")),
    ]:
        h, d = decodificar_uri(uri_nostr(codificar(hrp2, carga)))
        assert h == hrp2 and d == carga, hrp2
    # Rechazos: nsec nunca, nostr://, ruta/query/fragmento,
    # checksum tocado, sin esquema, hex pelado.
    nsec = "nsec1vl029mgpspedva04g90vltkh6fvh240zqtv9k0t9af8935ke9laqsnlfe5"
    buena = uri_nostr(codificar("npub", pub))
    for mala in ["", "nostr:", "nostr:" + nsec, "nostr://" + buena[6:],
                 buena + "/extra", buena + "?x=1", buena + "#frag",
                 " " + buena, buena + " ", buena + "q",
                 codificar("npub", pub), "nostr:" + pub.hex()]:
        try:
            decodificar_uri(mala)
        except (AssertionError, ValueError, IndexError):
            continue
        raise AssertionError(f"debió rechazar: {mala!r}")
    try:
        uri_nostr(nsec)
        raise AssertionError("debió rechazar armar URI con nsec")
    except AssertionError as e:
        assert "nsec" in str(e) or "no va" in str(e), e
    print("NIP-21 banco Python (ejemplos spec + rechazos, sin nsec): OK")


if __name__ == "__main__":
    main()
