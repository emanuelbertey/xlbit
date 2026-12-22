"""Banco Python NIP-04 contra el relay Dart.

DM legacy kind 4 cifrado de verdad: ECDH secp256k1 (x compartida
sin hashear, como manda la spec) + AES-256-CBC con padding PKCS7,
AES en Python puro validado contra el vector FIPS-197 de abajo.
Ana cifra, Beto descifra lo recibido por WS y responde con tag
`e` al anterior. El relay no descifra y, como pide el aviso de
seguridad de la spec, solo sirve el kind 4 a autor/destinatario
autenticados (NIP-42): espía autenticado como tercero y curioso
amplio sin auth no lo reciben en vivo (nota marcador después) ni
lo bajan guardado (REQ amplio anónimo servido en silencio, sin
AUTH ni pista auth, tras ndart c8f3c63), y pedir/contar/
reconciliar kind 4 sin auth es auth-required. Rechazos sin
guardar: content en claro, sin p, dos p, hint http y tag t que
filtra. NIP-11 declara 4 (con 65/66 declarados).

Uso: python3 banco/nip04.py
"""
import base64
import os
import secrets
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import _mult  # noqa: E402
from evento import crear_evento  # noqa: E402
from nip44 import _lift_x  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

# --- AES-256 puro (stdlib no trae AES) ---------------------------

def _gf_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = ((a << 1) ^ 0x11B) & 0xFF if a & 0x80 else a << 1
        b >>= 1
    return r


def _gf_pow(a, e):
    r = 1
    while e:
        if e & 1:
            r = _gf_mul(r, a)
        a = _gf_mul(a, a)
        e >>= 1
    return r


def _rotl8(v, n):
    return ((v << n) | (v >> (8 - n))) & 0xFF


_SBOX = []
for _i in range(256):
    _inv = 0 if _i == 0 else _gf_pow(_i, 254)
    _SBOX.append(_inv ^ _rotl8(_inv, 1) ^ _rotl8(_inv, 2)
                 ^ _rotl8(_inv, 3) ^ _rotl8(_inv, 4) ^ 0x63)
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_RCON = [1, 2, 4, 8, 16, 32, 64]


def _expandir(clave):
    """60 palabras de 4 bytes para AES-256 (Nk=8, Nr=14)."""
    w = [list(clave[i:i + 4]) for i in range(0, 32, 4)]
    for i in range(8, 60):
        t = list(w[i - 1])
        if i % 8 == 0:
            t = [_SBOX[t[1]] ^ _RCON[i // 8 - 1], _SBOX[t[2]],
                 _SBOX[t[3]], _SBOX[t[0]]]
        elif i % 8 == 4:
            t = [_SBOX[b] for b in t]
        w.append([a ^ b for a, b in zip(w[i - 8], t)])
    return w


def _sumar_ronda(s, w, ronda):
    for c in range(4):
        for r in range(4):
            s[r + 4 * c] ^= w[4 * ronda + c][r]


def _cifrar_bloque(clave, bloque):
    w = _expandir(clave)
    s = list(bloque)
    _sumar_ronda(s, w, 0)
    for ronda in range(1, 15):
        s = [_SBOX[b] for b in s]
        s = [s[r + 4 * ((c + r) % 4)] for c in range(4) for r in range(4)]
        # reordenar a índice r+4c
        s = [s[c * 4 + r] for c in range(4) for r in range(4)]
        if ronda < 14:
            for c in range(4):
                a = s[4 * c:4 * c + 4]
                s[4 * c:4 * c + 4] = [
                    _gf_mul(a[0], 2) ^ _gf_mul(a[1], 3) ^ a[2] ^ a[3],
                    a[0] ^ _gf_mul(a[1], 2) ^ _gf_mul(a[2], 3) ^ a[3],
                    a[0] ^ a[1] ^ _gf_mul(a[2], 2) ^ _gf_mul(a[3], 3),
                    _gf_mul(a[0], 3) ^ a[1] ^ a[2] ^ _gf_mul(a[3], 2)]
        _sumar_ronda(s, w, ronda)
    return bytes(s)


def _descifrar_bloque(clave, bloque):
    w = _expandir(clave)
    s = list(bloque)
    _sumar_ronda(s, w, 14)
    for ronda in range(13, -1, -1):
        s = [s[r + 4 * ((c - r) % 4)] for c in range(4) for r in range(4)]
        s = [s[c * 4 + r] for c in range(4) for r in range(4)]
        s = [_INV_SBOX[b] for b in s]
        _sumar_ronda(s, w, ronda)
        if ronda > 0:
            for c in range(4):
                a = s[4 * c:4 * c + 4]
                s[4 * c:4 * c + 4] = [
                    _gf_mul(a[0], 14) ^ _gf_mul(a[1], 11)
                    ^ _gf_mul(a[2], 13) ^ _gf_mul(a[3], 9),
                    _gf_mul(a[0], 9) ^ _gf_mul(a[1], 14)
                    ^ _gf_mul(a[2], 11) ^ _gf_mul(a[3], 13),
                    _gf_mul(a[0], 13) ^ _gf_mul(a[1], 9)
                    ^ _gf_mul(a[2], 14) ^ _gf_mul(a[3], 11),
                    _gf_mul(a[0], 11) ^ _gf_mul(a[1], 13)
                    ^ _gf_mul(a[2], 9) ^ _gf_mul(a[3], 14)]
    return bytes(s)


# Vector FIPS-197 (AES-256): si esto no da, el AES está mal.
assert _cifrar_bloque(bytes(range(32)),
                      bytes.fromhex("00112233445566778899aabbccddeeff")
                      ).hex() == "8ea2b7ca516745bfeafc49904b496089"
assert _descifrar_bloque(
    bytes(range(32)),
    bytes.fromhex("8ea2b7ca516745bfeafc49904b496089")
).hex() == "00112233445566778899aabbccddeeff"


def _secreto(de, para_publica):
    """x compartida ECDH sin hashear: la clave AES de NIP-04."""
    punto = _mult(de.claves.d, _lift_x(int(para_publica, 16)))
    return punto[0].to_bytes(32, "big")


def cifrar_dm(de, para, texto):
    clave = _secreto(de, para.claves.publica)
    iv = secrets.token_bytes(16)
    datos = texto.encode()
    relleno = 16 - len(datos) % 16
    datos += bytes([relleno]) * relleno
    salida, previo = b"", iv
    for i in range(0, len(datos), 16):
        bloque = bytes(a ^ b for a, b in zip(datos[i:i + 16], previo))
        previo = _cifrar_bloque(clave, bloque)
        salida += previo
    return (base64.b64encode(salida).decode()
            + "?iv=" + base64.b64encode(iv).decode())


def descifrar_dm(yo, otro, payload):
    cifrado_b64, iv_b64 = payload.split("?iv=")
    cifrado = base64.b64decode(cifrado_b64)
    previo = base64.b64decode(iv_b64)
    clave = _secreto(yo, otro.claves.publica)
    salida = b""
    for i in range(0, len(cifrado), 16):
        bloque = cifrado[i:i + 16]
        salida += bytes(a ^ b for a, b in
                        zip(_descifrar_bloque(clave, bloque), previo))
        previo = bloque
    return salida[:-salida[-1]].decode()


# --- Banco --------------------------------------------------------

def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, espia, curioso = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        # Pedir/contar/reconciliar kind 4 sin auth: auth-required.
        curioso.ws.enviar(["REQ", "sin-auth", {"kinds": [4]}])
        m = curioso.ws.recibir()
        assert curioso.ws.desafio, "sin desafío AUTH"
        assert m[0] == "CLOSED" and "auth-required" in m[2], m
        curioso.ws.enviar(["COUNT", "c1", {"kinds": [4]}])
        m = curioso.ws.recibir()
        assert curioso.ws.desafio, "sin desafío AUTH"
        assert m[0] == "CLOSED" and "auth-required" in m[2], m
        curioso.ws.enviar(["NEG-OPEN", "n1", {"kinds": [4]}, "61"])
        m = curioso.ws.recibir()
        assert curioso.ws.desafio, "sin desafío AUTH"
        assert m[0] == "NEG-ERR" and "auth-required" in m[2], m
        print("  REQ/COUNT/NEG kind 4 sin auth -> auth-required")

        # Curioso amplio y espía auth tercero escuchan 4+1.
        curioso.ws.enviar(["REQ", "amplio",
                          {"authors": [ana.claves.publica,
                                       beto.claves.publica]}])
        assert curioso.ws.recibir()[0] == "EOSE"
        espia.desafiar()
        espia.autenticar()
        espia.ws.enviar(["REQ", "espia", {"kinds": [4, 1],
                          "authors": [ana.claves.publica,
                                      beto.claves.publica]}])
        assert espia.ws.recibir()[0] == "EOSE"

        for quien, filtro in (
                (ana, {"kinds": [4], "authors": [ana.claves.publica,
                                        beto.claves.publica]}),
                (beto, {"kinds": [4], "authors": [ana.claves.publica,
                                         beto.claves.publica]})):
            quien.desafiar()
            quien.autenticar()
            quien.ws.enviar(["REQ", "vivo", filtro])
            assert quien.ws.recibir()[0] == "EOSE"

        # DM ana -> beto cifrado de verdad; beto lo descifra.
        dm1 = crear_evento(
            ana.claves, cifrar_dm(ana, beto, "hola beto, esto es NIP-04"),
            kind=4, creado=ahora, tags=[["p", beto.claves.publica]])
        assert ana.publicar(dm1)[2] is True
        m = beto.ws.recibir()
        assert m[2]["id"] == dm1["id"], m
        texto = descifrar_dm(beto, ana, m[2]["content"])
        assert texto == "hola beto, esto es NIP-04", texto
        assert ana.ws.recibir()[2]["id"] == dm1["id"]
        print(f"  beto descifró el DM: {texto!r}")

        # Respuesta beto -> ana con e al anterior.
        dm2 = crear_evento(
            beto.claves, cifrar_dm(beto, ana, "recibido, ana"),
            kind=4, creado=ahora + 1,
            tags=[["p", ana.claves.publica], ["e", dm1["id"]]])
        assert beto.publicar(dm2)[2] is True
        m = ana.ws.recibir()
        assert descifrar_dm(ana, beto, m[2]["content"]) == "recibido, ana"
        assert beto.ws.recibir()[2]["id"] == dm2["id"]
        print("  ana descifró la respuesta con e anterior")

        # Marcador: espía/curioso no vieron ningún kind 4.
        marcador = crear_evento(ana.claves, "marcador", kind=1,
                                creado=ahora + 2)
        assert ana.publicar(marcador)[2] is True
        assert espia.ws.recibir()[2]["id"] == marcador["id"]
        assert curioso.ws.recibir()[2]["id"] == marcador["id"]
        print("  espía y curioso solo vieron la nota marcador")

        # Guardado: cada uno baja los suyos; tercero, ninguno;
        # curioso amplio solo la nota, sin pista auth (REQ amplio
        # anónimo en silencio tras ndart c8f3c63).
        evs, _ = beto.pedir({"kinds": [4], "#p": [beto.claves.publica]})
        assert [e["id"] for e in evs] == [dm1["id"]], evs
        evs, _ = espia.pedir({"kinds": [4], "authors": [ana.claves.publica,
                                                 beto.claves.publica]})
        assert evs == [], evs
        evs, eose = curioso.pedir({"authors": [ana.claves.publica,
                                        beto.claves.publica]})
        assert [e["id"] for e in evs] == [marcador["id"]], evs
        assert len(eose) < 3 or "auth" not in eose[2], eose
        beto.ws.enviar(["COUNT", "cb", {"kinds": [4],
                        "authors": [ana.claves.publica,
                                    beto.claves.publica]}])
        m = beto.ws.recibir()
        assert m[0] == "COUNT" and m[2]["count"] == 2, m
        espia.ws.enviar(["COUNT", "ce", {"kinds": [4],
                         "authors": [ana.claves.publica,
                                     beto.claves.publica]}])
        m = espia.ws.recibir()
        assert m[0] == "COUNT" and m[2]["count"] == 0, m
        print("  guardado tras el portón: beto 2, espía 0, EOSE sin auth")

        payload = cifrar_dm(ana, beto, "no debería entrar")
        invalidos = [
            ("content en claro", "hola beto", [["p", beto.claves.publica]]),
            ("sin p", payload, []),
            ("dos p", payload,
             [["p", beto.claves.publica], ["p", espia.claves.publica]]),
            ("hint http", payload,
             [["p", beto.claves.publica, "https://relay.example.com"]]),
            ("tag t que filtra", payload,
             [["p", beto.claves.publica], ["t", "secreto"]]),
        ]
        for i, (nombre, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=4,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-04" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 4 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, espia, curioso):
            c.cerrar()
        print("NIP-04 banco Python (DM legacy tras AUTH): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
