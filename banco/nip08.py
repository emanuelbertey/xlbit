"""Banco Python NIP-08 contra el relay Dart.

Menciones legadas `#[index]` (deprecado en favor de NIP-27):
extracción/reemplazo en Python puro —válido solo si el index
apunta a un tag `e`/`p` hex64; fuera de rango, otro tag, ceros
a la izquierda o index enorme quedan texto normal— y por
WebSocket con usuarios simulados: nota con `#[0]`/`#[1]` en
vivo y por `#p`/`#e`, menciones inválidas como texto libre que
el relay guarda tal cual. NIP-11 declara 8.

Uso: python3 banco/nip08.py
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

_RE = re.compile(r"#\[([0-9]+)\]")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def extraer(texto, tags):
    """[(indice, tipo, valor)] de menciones válidas."""
    menciones = []
    for m in _RE.finditer(texto):
        digitos = m.group(1)
        if len(digitos) > 9 or (len(digitos) > 1 and digitos[0] == "0"):
            continue
        indice = int(digitos)
        if indice >= len(tags):
            continue
        tag = tags[indice]
        if len(tag) < 2 or tag[0] not in ("e", "p"):
            continue
        if not _HEX64.match(tag[1]):
            continue
        menciones.append((indice, tag[0], tag[1]))
    return menciones


def reemplazar(texto, tags, reemplazo):
    validas = {(m.start(), m.end()): v for m, v in
               zip(_RE.finditer(texto), _con_posiciones(texto, tags))}
    return _RE.sub(
        lambda m: reemplazo(validas[(m.start(), m.end())])
        if validas[(m.start(), m.end())] else m.group(0), texto)


def _con_posiciones(texto, tags):
    """Mención válida o None por cada match, en orden."""
    salida = []
    for m in _RE.finditer(texto):
        halladas = extraer(m.group(0), tags)
        salida.append(halladas[0] if halladas else None)
    return salida


def mencionar(tags, tipo, valor):
    """(texto #[index], tags) reusando tag igual sin duplicar."""
    assert tipo in ("e", "p") and _HEX64.match(valor), (tipo, valor)
    for i, tag in enumerate(tags):
        if len(tag) >= 2 and tag[0] == tipo and tag[1] == valor:
            return f"#[{i}]", tags
    return f"#[{len(tags)}]", tags + [[tipo, valor]]


def main():
    pub = ("27866e9d854c78ae625b867eefdfa9580434bc3e675be08d2"
           "acb526610d96fbe")
    otra = ("79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d"
            "959f2815b16f81798")
    tags = [["p", pub], ["t", "tema"], ["e", otra]]
    texto = "hola #[0], mirá #[2] y otra vez #[0]"
    assert extraer(texto, tags) == [(0, "p", pub), (2, "e", otra),
                                     (0, "p", pub)]
    assert reemplazar(texto, tags, lambda m: "@" + m[2][:4]) == \
        "hola @2786, mirá @79be y otra vez @2786"
    tags_mal = [["p", "no-es-hex"], ["t", "tema"]]
    for libre in ["fuera #[9]", "tag t #[1]", "valor malo #[0]",
                  "cero #[01]", "enorme #[999999999999]",
                  "negativo #[-1]", "vacío #[]", "espacio #[ 0]"]:
        assert extraer(libre, tags_mal) == [], libre
        assert reemplazar(libre, tags_mal, lambda m: "@x") == libre, libre
    assert mencionar(tags, "p", otra) == ("#[3]", tags + [["p", otra]])
    assert mencionar(tags, "p", pub) == ("#[0]", tags)
    print("  extracción Python: válida, inválida texto, creador")

    proc, url = arrancar_relay()
    try:
        autor, mencionado, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())
        lector.ws.enviar(["REQ", "vivo", {"kinds": [1],
                          "authors": [autor.claves.publica,
                                      mencionado.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        citada = crear_evento(mencionado.claves, "nota citada",
                              kind=1, creado=ahora)
        assert mencionado.publicar(citada)[2] is True
        assert lector.ws.recibir()[2]["id"] == citada["id"]

        texto_pub, tags = mencionar([], "p", mencionado.claves.publica)
        texto_ev, tags = mencionar(tags, "e", citada["id"])
        nota = crear_evento(autor.claves,
                            f"hola {texto_pub}, mirá {texto_ev}",
                            kind=1, creado=ahora + 1, tags=tags)
        assert nota["content"] == "hola #[0], mirá #[1]"
        assert autor.publicar(nota)[2] is True
        m = lector.ws.recibir()
        assert m[2]["id"] == nota["id"] and m[2]["content"] == nota["content"]
        evs, _ = lector.pedir({"#p": [mencionado.claves.publica]})
        assert [e["id"] for e in evs] == [nota["id"]], evs
        evs, _ = lector.pedir({"#e": [citada["id"]]})
        assert [e["id"] for e in evs] == [nota["id"]], evs
        print("  mención #[0] p y #[1] e en vivo y por #p/#e")

        libre = crear_evento(autor.claves,
                             "esto #[9] y #[0] no mencionan a nadie",
                             kind=1, creado=ahora + 2, tags=[["t", "tema"]])
        assert autor.publicar(libre)[2] is True
        assert lector.ws.recibir()[2]["content"] == libre["content"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  inválidas entran como texto libre")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 8 in info["supported_nips"]

        autor.cerrar(); mencionado.cerrar(); lector.cerrar()
        print("NIP-08 banco Python (menciones legadas): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
