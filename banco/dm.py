"""DM privado NIP-17 real: rumor kind 14 sin firmar, sello kind 13
firmado por el remitente y gift wrap kind 1059 firmado por clave
efímera, cifrado NIP-44 v2 (nip44.py) en las dos capas (NIP-59)."""
import hashlib
import json
import secrets
import time

from claves import Claves
from evento import crear_evento
from nip44 import cifrar, clave_conversacion, descifrar


def _rumor(claves, pub_dest, texto):
    creado = int(time.time())
    tags = [["p", pub_dest]]
    serial = json.dumps([0, claves.publica, creado, 14, tags, texto],
                        separators=(",", ":"), ensure_ascii=False)
    return {"id": hashlib.sha256(serial.encode()).hexdigest(),
            "pubkey": claves.publica, "created_at": creado, "kind": 14,
            "tags": tags, "content": texto}  # sin sig: rumor NIP-59


def _pasado():
    # NIP-17: aleatorizar created_at hasta 2 días al pasado.
    return int(time.time()) - secrets.randbelow(2 * 24 * 3600)


def crear_dm(claves, pub_dest, texto, kind=1059):
    rumor = _rumor(claves, pub_dest, texto)
    conv = clave_conversacion(claves.d, pub_dest)
    sello = crear_evento(claves, cifrar(conv, json.dumps(rumor)),
                         kind=13, creado=_pasado())
    efimera = Claves()
    conv_wrap = clave_conversacion(efimera.d, pub_dest)
    return crear_evento(efimera, cifrar(conv_wrap, json.dumps(sello)),
                        kind=kind, tags=[["p", pub_dest]],
                        creado=_pasado())


def abrir_dm(claves, wrap):
    """Devuelve (pubkey remitente, texto) verificando las capas."""
    assert wrap["kind"] in (1059, 21059)
    conv_wrap = clave_conversacion(claves.d, wrap["pubkey"])
    sello = json.loads(descifrar(conv_wrap, wrap["content"]))
    assert sello["kind"] == 13
    conv = clave_conversacion(claves.d, sello["pubkey"])
    rumor = json.loads(descifrar(conv, sello["content"]))
    assert rumor["kind"] == 14 and "sig" not in rumor
    assert rumor["pubkey"] == sello["pubkey"], "remitente suplantado"
    return rumor["pubkey"], rumor["content"]
