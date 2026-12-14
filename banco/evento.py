"""Evento Nostr NIP-01 firmado."""
import hashlib
import json
import time


def crear_evento(claves, contenido, kind=1, tags=None, creado=None):
    creado = int(time.time()) if creado is None else creado
    tags = tags or []
    serial = json.dumps([0, claves.publica, creado, kind, tags, contenido],
                        separators=(",", ":"), ensure_ascii=False)
    id_bytes = hashlib.sha256(serial.encode()).digest()
    return {
        "id": id_bytes.hex(),
        "pubkey": claves.publica,
        "created_at": creado,
        "kind": kind,
        "tags": tags,
        "content": contenido,
        "sig": claves.firmar(id_bytes),
    }
