"""Banco Python NIP-98: autorización HTTP kind 27235 contra el RPC
NIP-86. Token válido de admin entra; vencido, otro método/URL/query,
payload ajeno o ausente, content no vacío, tags duplicados y no
admin dan 401. Publicar el 27235 por WebSocket se rechaza."""
import base64
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

# Contra un relay ya corriendo (auditoría 100 usuarios, DB
# persistente) el harness fija el admin por entorno y arranca
# nostr+c con NOSTRC_ADMINS=<su pública>; sin entorno, admin
# aleatorio y RELAY_ADMINS como siempre (igual que NIP-86).
_priv = os.environ.get("BANCO_NIP86_ADMIN_PRIV")
ADMIN = Claves(int(_priv, 16)) if _priv else Claves()
CUERPO = json.dumps({"method": "supportedmethods", "params": []}).encode()


def rpc(url, ruta="/", u=None, metodo="POST", payload=None,
        sin_payload=False, content="", creado=None, quien=None,
        tags_extra=None):
    tags = [["u", u if u is not None else url + ruta],
            ["method", metodo]]
    if not sin_payload:
        tags.append(["payload", payload or hashlib.sha256(CUERPO).hexdigest()])
    tags += tags_extra or []
    auth = crear_evento(quien or ADMIN, content, kind=27235, tags=tags,
                        creado=creado)
    http = "http://" + url.removeprefix("ws://") + ruta
    req = urllib.request.Request(http, data=CUERPO, method="POST")
    req.add_header("Content-Type", "application/nostr+json+rpc")
    req.add_header("Authorization", "Nostr " + base64.b64encode(
        json.dumps(auth).encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def main():
    proc, url = arrancar_relay({"RELAY_ADMINS": ADMIN.publica})
    try:
        # Margen amplio: con +61 fijo, el caso futuro deja de
        # serlo si entre armar el dict y el pedido pasa 1 s.
        ahora = int(time.time())
        # Válidos: u ws del relay, u http exacta, query atada.
        assert rpc(url, u=url) == 200
        assert rpc(url, u="http://" + url.removeprefix("ws://") + "/") == 200
        assert rpc(url, ruta="/?x=1") == 200
        print("  token válido (ws/http/query) -> 200")

        invalidos = {
            "vencido": dict(creado=ahora - 3600),
            "futuro": dict(creado=ahora + 3600),
            "método GET": dict(metodo="GET"),
            "método minúscula": dict(metodo="post"),
            "otra URL": dict(u=url + "/otro"),
            "query distinta": dict(ruta="/?x=1", u=url + "/"),
            "payload ajeno": dict(
                payload=hashlib.sha256(b"otro").hexdigest()),
            "sin payload": dict(sin_payload=True),
            "content no vacío": dict(content="hola"),
            "u duplicado": dict(tags_extra=[["u", url]]),
            "method duplicado": dict(tags_extra=[["method", "POST"]]),
            "no admin": dict(quien=Claves()),
        }
        for nombre, kw in invalidos.items():
            estado = rpc(url, **kw)
            assert estado == 401, (nombre, estado)
            print(f"  {nombre} -> 401")

        # El 27235 no se publica por WS (no regalar el token).
        yo = Cliente(url)
        token = crear_evento(ADMIN, "", kind=27235, tags=[
            ["u", url], ["method", "POST"],
            ["payload", hashlib.sha256(b"x").hexdigest()]])
        ok = yo.publicar(token)
        assert ok[2] is False and "NIP-98" in ok[3], ok

        nips = info11(url)["supported_nips"]
        assert 98 in nips and 65 in nips and 66 in nips, nips
        print("NIP-98 banco Python: OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
