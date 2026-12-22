"""Banco Python NIP-07 contra el relay Dart.

Ventana `window.nostr` de cliente en Python puro: obligatorios
get_public_key (hex) y sign_event (recibe {created_at, kind,
tags, content}, agrega id/pubkey/sig sin mutar la entrada);
opcional nip44 encrypt/decrypt de ida y vuelta entre ventanas;
nip04 ausente (None: opcional y deprecado). Entrada inválida
no se firma. Por WebSocket: la nota firmada por la ventana
entra, se difunde y se baja por REQ. NIP-11 declara 7.

Uso: python3 banco/nip07.py
"""
import copy
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from nip44 import cifrar, clave_conversacion, descifrar  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class _Nip44Ventana:
    def __init__(self, claves):
        self._claves = claves

    def encrypt(self, pubkey, plaintext):
        return cifrar(clave_conversacion(self._claves.d, pubkey), plaintext)

    def decrypt(self, pubkey, ciphertext):
        return descifrar(clave_conversacion(self._claves.d, pubkey),
                         ciphertext)


class VentanaNostr:
    """El objeto window.nostr: la privada no sale de acá."""

    def __init__(self, claves=None):
        self._claves = claves or Claves()
        self.nip44 = _Nip44Ventana(self._claves)
        self.nip04 = None  # opcional y deprecado: no se ofrece

    def get_public_key(self):
        return self._claves.publica

    def sign_event(self, evento):
        if not isinstance(evento, dict):
            raise ValueError("sign_event: se espera un objeto")
        creado, kind = evento.get("created_at"), evento.get("kind")
        tags, content = evento.get("tags"), evento.get("content")
        if (not isinstance(creado, int) or isinstance(creado, bool)
                or creado < 0 or not isinstance(kind, int)
                or isinstance(kind, bool) or not 0 <= kind <= 65535
                or not isinstance(content, str)
                or not isinstance(tags, list)
                or any(not isinstance(t, list) or not t
                       or any(not isinstance(v, str) for v in t)
                       for t in tags)):
            raise ValueError("sign_event: campos fuera de la spec")
        # Copia profunda: mutar la entrada no cambia lo firmado,
        # y id/pubkey/sig que trajera se ignoran (los pone acá).
        return crear_evento(self._claves, content, kind=kind,
                            tags=copy.deepcopy(tags), creado=creado)


def main():
    ana, beto = VentanaNostr(), VentanaNostr()
    pub_ana, pub_beto = ana.get_public_key(), beto.get_public_key()
    assert _HEX64.match(pub_ana)

    entrada = {"created_at": 1700000000, "kind": 1,
               "tags": [["t", "nip07"]], "content": "hola ventana",
               "id": "00" * 32, "pubkey": pub_beto, "sig": "00" * 64}
    firmado = ana.sign_event(entrada)
    entrada["tags"][0][1] = "tocado"
    assert firmado["pubkey"] == pub_ana and firmado["id"] != "00" * 32
    assert firmado["tags"] == [["t", "nip07"]]
    assert _HEX64.match(firmado["id"])
    assert re.match(r"^[0-9a-f]{128}$", firmado["sig"])

    cifrado = ana.nip44.encrypt(pub_beto, "secreto de ventana")
    assert "secreto" not in cifrado
    assert beto.nip44.decrypt(pub_ana, cifrado) == "secreto de ventana"
    try:
        VentanaNostr().nip44.decrypt(pub_ana, cifrado)
        raise AssertionError("un tercero descifró")
    except Exception:
        pass
    assert ana.nip04 is None

    for malo in ["no-objeto",
                 {"created_at": "ayer", "kind": 1, "tags": [],
                  "content": "x"},
                 {"created_at": 1, "kind": 65536, "tags": [],
                  "content": "x"},
                 {"created_at": -1, "kind": 1, "tags": [], "content": "x"},
                 {"created_at": 1, "kind": 1, "tags": [[]],
                  "content": "x"},
                 {"created_at": 1, "kind": 1, "tags": [["t", 7]],
                  "content": "x"},
                 {"created_at": 1, "kind": 1, "tags": []}]:
        try:
            ana.sign_event(malo)
            raise AssertionError(f"firmó entrada inválida: {malo}")
        except ValueError:
            pass
    print("  ventana Python: pubkey, firma, nip44 ida/vuelta, inválidos")

    proc, url = arrancar_relay()
    try:
        autor, lector = Cliente(url), Cliente(url)
        ventana = VentanaNostr()
        lector.ws.enviar(["REQ", "vivo", {"kinds": [1],
                          "authors": [ventana.get_public_key()]}])
        assert lector.ws.recibir()[0] == "EOSE"
        nota = ventana.sign_event({
            "created_at": int(time.time()), "kind": 1,
            "tags": [["t", "nip07"]],
            "content": "firmado sin mostrar la privada"})
        assert autor.publicar(nota)[2] is True
        en_vivo = lector.ws.recibir()
        assert en_vivo[2]["id"] == nota["id"]
        assert en_vivo[2]["pubkey"] == ventana.get_public_key()
        lector.ws.enviar(["CLOSE", "vivo"])
        bajadas, _eose = lector.pedir({"authors": [nota["pubkey"]],
                                       "#t": ["nip07"]})
        assert [e["id"] for e in bajadas] == [nota["id"]]
        info = info11(url)
        print(f"  NIP-11 supported_nips: {info['supported_nips']}")
        assert 7 in info["supported_nips"]
        print("NIP-07 OK: ventana firma/cifra, relay sirve por WS")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
