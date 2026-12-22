"""Banco Python NIP-27 contra el relay Dart.

Referencias `nostr:` en el texto: extracción en Python puro
(ejemplo de la spec, puntuación pegada, código pelado/checksum
tocado/`nsec` no son referencia) y tags `p`/`q` sugeridos, y
por WebSocket con usuarios simulados: mención con tags en vivo
y por `#p`, cita `nevent` por `#q`, mención sin tags (vale, no
notifica) y mención inválida como texto libre. NIP-11 declara
27 (con 65/66 declarados).

Uso: python3 banco/nip27.py
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from nip19 import codificar, tlv  # noqa: E402
from nip21 import decodificar_uri, uri_nostr  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

_RE = re.compile(r"(?<![A-Za-z0-9])nostr:[A-Za-z0-9]+", re.IGNORECASE)


def _tlvs(datos):
    especial, autor, kind, relays = None, None, None, []
    i = 0
    while i < len(datos):
        tipo, largo = datos[i], datos[i + 1]
        valor = datos[i + 2:i + 2 + largo]
        assert len(valor) == largo, "TLV truncado"
        if tipo == 0:
            especial = valor
        elif tipo == 1:
            relays.append(valor.decode())
        elif tipo == 2:
            autor = valor.hex()
        elif tipo == 3:
            kind = int.from_bytes(valor, "big")
        i += 2 + largo
    return especial, autor, kind, relays


def extraer(texto):
    """[(uri, tipo, especial, autor, kind, relays)] válidas."""
    refs = []
    for m in _RE.finditer(texto):
        try:
            tipo, datos = decodificar_uri(m.group(0))
        except (AssertionError, ValueError, IndexError):
            continue  # texto libre, no referencia
        if tipo in ("npub", "note"):
            assert len(datos) == 32
            refs.append((m.group(0), tipo, datos.hex(), None, None, []))
        else:
            especial, autor, kind, relays = _tlvs(datos)
            if tipo == "naddr":
                especial = especial.decode()
            else:
                especial = especial.hex()
            refs.append((m.group(0), tipo, especial, autor, kind, relays))
    return refs


def tags_para(texto):
    tags, vistos = [], set()
    for _uri, tipo, especial, autor, kind, relays in extraer(texto):
        if tipo in ("npub", "nprofile"):
            tag = ["p", especial]
        elif tipo == "note":
            tag = ["q", especial]
        elif tipo == "nevent":
            tag = ["q", especial]
            if relays or autor:
                tag.append(relays[0] if relays else "")
            if autor:
                tag.append(autor)
        elif tipo == "naddr":
            tag = ["q", f"{kind}:{autor}:{especial}"]
            if relays:
                tag.append(relays[0])
        else:  # nrelay no menciona ni cita: sin tag
            continue
        if tuple(tag) not in vistos:
            vistos.add(tuple(tag))
            tags.append(tag)
    return tags


def main():
    # Ejemplo de la spec + lo que no es referencia.
    texto = ("hello nostr:nprofile1qqszclxx9f5haga8sfjjrulaxncvkfekj097t"
             "6f3pu65f86rvg49ehqj6f9dh")
    refs = extraer(texto)
    assert len(refs) == 1 and refs[0][1] == "nprofile", refs
    assert refs[0][2] == ("2c7cc62a697ea3a7826521f3fd34f0cb273693cbe5e9310"
                          "f35449f43622a5cdc"), refs
    assert tags_para(texto) == [["p", refs[0][2]]]
    pub = bytes.fromhex(
        "3bf0c63fcb93463407af97a5e5ee64fa883d107ef9e558472c4eb9aaaefa459d")
    npub = uri_nostr(codificar("npub", pub))
    assert len(extraer(f"hola ({npub}), otra vez {npub}.")) == 2
    assert tags_para(f"hola ({npub}), otra vez {npub}.") == [["p", pub.hex()]]
    nsec = "nsec1vl029mgpspedva04g90vltkh6fvh240zqtv9k0t9af8935ke9laqsnlfe5"
    for libre in ["sin menciones", f"pelado {codificar('npub', pub)}",
                  f"tocado {npub}q", f"privada nostr:{nsec}",
                  f"pegado x{npub}", "nostr:npub1ejemplo"]:
        assert extraer(libre) == [], libre
    print("  extracción Python: ejemplo spec, puntuación, texto libre")

    proc, url = arrancar_relay()
    try:
        autor, mencionado, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())
        lector.ws.enviar(["REQ", "vivo", {"kinds": [1], "authors": [autor.claves.publica, mencionado.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        perfil = uri_nostr(codificar(
            "nprofile", tlv(0, bytes.fromhex(mencionado.claves.publica))))
        texto_mencion = f"hola {perfil} !"
        mencion = crear_evento(autor.claves, texto_mencion, kind=1,
                               creado=ahora, tags=tags_para(texto_mencion))
        assert autor.publicar(mencion)[2] is True
        m = lector.ws.recibir()
        assert m[2]["id"] == mencion["id"], m
        assert m[2]["tags"] == [["p", mencionado.claves.publica]], m
        evs, _ = lector.pedir({"#p": [mencionado.claves.publica]})
        assert [e["id"] for e in evs] == [mencion["id"]], evs
        print("  mención con tag p en vivo y por #p")

        nevent = uri_nostr(codificar(
            "nevent", tlv(0, bytes.fromhex(mencion["id"]))
            + tlv(2, bytes.fromhex(autor.claves.publica))
            + tlv(3, (1).to_bytes(4, "big"))))
        texto_cita = f"esto {nevent}"
        cita = crear_evento(mencionado.claves, texto_cita, kind=1,
                            creado=ahora + 1, tags=tags_para(texto_cita))
        assert mencionado.publicar(cita)[2] is True
        assert lector.ws.recibir()[2]["id"] == cita["id"]
        evs, _ = lector.pedir({"#q": [mencion["id"]]})
        assert [e["id"] for e in evs] == [cita["id"]], evs
        print("  cita nevent con tag q por #q")

        # Sin tags vale pero no notifica; inválida es texto libre.
        sin_tags = crear_evento(
            autor.claves,
            f"sin avisar {uri_nostr(codificar('npub', bytes.fromhex(mencionado.claves.publica)))}",
            kind=1, creado=ahora + 2)
        assert autor.publicar(sin_tags)[2] is True
        assert lector.ws.recibir()[2]["id"] == sin_tags["id"]
        evs, _ = lector.pedir({"#p": [mencionado.claves.publica]})
        assert [e["id"] for e in evs] == [mencion["id"]], evs
        invalida = crear_evento(autor.claves,
                                "esto nostr:npub1ejemplo no es mención",
                                kind=1, creado=ahora + 3)
        assert autor.publicar(invalida)[2] is True
        assert lector.ws.recibir()[2]["content"] == invalida["content"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  sin tags no notifica; inválida entra como texto")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 27 in info["supported_nips"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        autor.cerrar(); mencionado.cerrar(); lector.cerrar()
        print("NIP-27 banco Python (referencias en texto): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
