"""Banco Python NIP-86: JSON-RPC HTTP con NIP-98 de admin (RELAY_ADMINS),
401 sin admin, banpubkey/banevent/kinds/nombre/claim/rol/blockip."""
import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

# Contra un relay ya corriendo (auditoría 100 usuarios, DB
# persistente) el harness fija el admin por entorno y arranca
# nostr+c con NOSTRC_ADMINS=<su pública>; sin entorno, admin
# aleatorio y RELAY_ADMINS como siempre.
_priv = os.environ.get("BANCO_NIP86_ADMIN_PRIV")
ADMIN = Claves(int(_priv, 16)) if _priv else Claves()


def rpc(url, metodo, params, quien=None):
    cuerpo = json.dumps({"method": metodo, "params": params}).encode()
    http = "http://" + url.removeprefix("ws://") + "/"
    req = urllib.request.Request(http, data=cuerpo, method="POST")
    req.add_header("Content-Type", "application/nostr+json+rpc")
    if quien is not None:
        auth = crear_evento(quien, "", kind=27235, tags=[
            ["u", url], ["method", "POST"],
            ["payload", hashlib.sha256(cuerpo).hexdigest()]])
        req.add_header("Authorization", "Nostr " + base64.b64encode(
            json.dumps(auth).encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def main():
    proc, url = arrancar_relay({"RELAY_ADMINS": ADMIN.publica})
    try:
        yo = Cliente(url)
        assert rpc(url, "supportedmethods", [])[0] == 401
        assert rpc(url, "supportedmethods", [], yo.claves)[0] == 401
        estado, r = rpc(url, "supportedmethods", [], ADMIN)
        assert estado == 200 and len(r["result"]) == 32, r

        rpc(url, "banpubkey", [yo.claves.publica, "spam"], ADMIN)
        assert yo.publicar(crear_evento(yo.claves, "x"))[2] is False
        rpc(url, "unbanpubkey", [yo.claves.publica], ADMIN)
        nota = crear_evento(yo.claves, "hola")
        assert yo.publicar(nota)[2] is True
        rpc(url, "banevent", [nota["id"], "malo"], ADMIN)
        evs, _ = yo.pedir({"kinds": [1],
                           "authors": [yo.claves.publica]})
        assert evs == [], evs

        rpc(url, "disallowkind", [1], ADMIN)
        assert yo.publicar(crear_evento(yo.claves, "y"))[2] is False
        rpc(url, "allowkind", [1], ADMIN)
        assert yo.publicar(crear_evento(yo.claves, "z"))[2] is True

        rpc(url, "changerelayname", ["mi relay"], ADMIN)
        assert info11(url)["name"] == "mi relay"
        rpc(url, "createclaim", ["codigo-secreto"], ADMIN)
        _, r = rpc(url, "listclaims", [], ADMIN)
        assert "codigo-secreto" in r["result"], r
        yo.desafiar(); yo.autenticar()
        join = crear_evento(yo.claves, "", kind=28934,
                            tags=[["-"], ["claim", "codigo-secreto"]])
        assert yo.publicar(join)[2] is True
        rpc(url, "createrole", ["mod", "Moderador", "cuida", 255, 1], ADMIN)
        rpc(url, "assignrole", [yo.claves.publica, "mod"], ADMIN)
        evs, _ = yo.pedir({"kinds": [13534]})
        assert any(t[0] == "member" and t[1] == yo.claves.publica
                   and len(t) > 2 and t[2] == "mod"
                   for e in evs for t in e["tags"]), evs
        assert 86 in info11(url)["supported_nips"]

        rpc(url, "blockip", ["127.0.0.1", "prueba"], ADMIN)
        try:
            info11(url)
            raise AssertionError("blockip no bloqueó")
        except urllib.error.HTTPError as e:
            assert e.code == 403, e.code
        # Desbloquear para no envenenar una DB persistente: el
        # RPC entra con X-Forwarded-For (peer loopback = proxy
        # local, la IP real es la del header) y unblockip limpia.
        cuerpo = json.dumps({"method": "unblockip",
                             "params": ["127.0.0.1"]}).encode()
        req = urllib.request.Request(
            "http://" + url.removeprefix("ws://") + "/",
            data=cuerpo, method="POST")
        req.add_header("Content-Type", "application/nostr+json+rpc")
        req.add_header("X-Forwarded-For", "192.0.2.1")
        auth = crear_evento(ADMIN, "", kind=27235, tags=[
            ["u", url], ["method", "POST"],
            ["payload", hashlib.sha256(cuerpo).hexdigest()]])
        req.add_header("Authorization", "Nostr " + base64.b64encode(
            json.dumps(auth).encode()).decode())
        with urllib.request.urlopen(req, timeout=10) as r:
            assert r.status == 200, r.status
        assert info11(url)["name"] == "mi relay"
        print("NIP-86 banco Python: OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
