"""Banco Python NIP-55 contra el relay Dart.

Firmante Android de cliente en Python puro: get_public_key con
permissions, sign_event (result=firma + event firmado), nip44
ida y vuelta entre firmantes, nip04 y zap con anon sin fingir,
rechazo del usuario distinto de fallo del firmante, Content
Resolver solo con permiso recordado (None = caer al Intent,
columna rejected = no caer), URL web con callbackUrl y gzip
Signer1. Por WebSocket: la nota firmada por el firmante entra,
se difunde y se baja por REQ. NIP-11 declara 55.

Uso: python3 banco/nip55.py
"""
import base64
import gzip
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from nip44 import cifrar, clave_conversacion, descifrar  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_PACKAGE = re.compile(r"^[a-zA-Z][\w]*(\.[a-zA-Z][\w]*)+$")
RESULT_OK = -1
METODOS = {"get_public_key", "sign_event", "nip04_encrypt",
           "nip44_encrypt", "nip04_decrypt", "nip44_decrypt",
           "decrypt_zap_event"}
CIFRADO = {"nip04_encrypt", "nip44_encrypt",
           "nip04_decrypt", "nip44_decrypt"}


def validar_solicitud(metodo, payload="", pubkey=None,
                      current_user=None, permissions=()):
    if metodo not in METODOS:
        raise ValueError(f"método desconocido: {metodo}")
    if metodo == "get_public_key" and payload:
        raise ValueError("get_public_key lleva payload vacío")
    if permissions and metodo != "get_public_key":
        raise ValueError("solo get_public_key lleva permissions")
    for p in permissions:
        if p.get("kind") is not None and p.get("type") != "sign_event":
            raise ValueError("solo sign_event lleva kind en el permiso")
    if metodo in CIFRADO and not (pubkey and _HEX64.match(pubkey)):
        raise ValueError("cifrar/descifrar exige pubkey hex64")
    if metodo not in CIFRADO and pubkey is not None:
        raise ValueError("este método no lleva pubkey")
    if current_user is not None and not _HEX64.match(current_user):
        raise ValueError("current_user pubkey hex64")
    if metodo in ("sign_event", "decrypt_zap_event"):
        evento = json.loads(payload)
        if not isinstance(evento, dict):
            raise ValueError("payload no es un objeto")
        if metodo == "sign_event":
            kind = evento.get("kind")
            if not isinstance(kind, int) or not 0 <= kind <= 65535:
                raise ValueError("kind fuera de 0..65535")


class FirmanteAndroid:
    """El firmante: la privada no sale de acá."""

    def __init__(self, claves=None, package="com.example.signer"):
        if not _PACKAGE.match(package):
            raise ValueError("package Android")
        self._claves = claves or Claves()
        self.package = package
        self.permisos_recordados = set()   # (type, kind|None)
        self.rechazos_recordados = set()

    @property
    def user_pubkey(self):
        return self._claves.publica

    def atender(self, metodo, payload="", pubkey=None,
                current_user=None, id=None, permissions=(),
                aprobado=True):
        validar_solicitud(metodo, payload, pubkey, current_user,
                          permissions)
        if not aprobado:
            return {"id": id, "rejected": True}
        if current_user is not None and current_user != self.user_pubkey:
            return {"id": id, "rejected": True}
        if metodo == "get_public_key":
            return {"result": self.user_pubkey, "id": id,
                    "package": self.package}
        if metodo == "sign_event":
            sin = json.loads(payload)
            firmado = crear_evento(self._claves, sin["content"],
                                   kind=sin["kind"], tags=sin["tags"],
                                   creado=sin["created_at"])
            return {"result": firmado["sig"], "id": id,
                    "event": json.dumps(firmado)}
        if metodo == "nip44_encrypt":
            return {"result": cifrar(
                clave_conversacion(self._claves.d, pubkey), payload),
                "id": id}
        if metodo == "nip44_decrypt":
            return {"result": descifrar(
                clave_conversacion(self._claves.d, pubkey), payload),
                "id": id}
        if metodo in ("nip04_encrypt", "nip04_decrypt"):
            raise NotImplementedError(
                "nip04 opcional y deprecado, sin AES: no se finge")
        # decrypt_zap_event
        zap = json.loads(payload)
        if any(t and t[0] == "anon" for t in zap.get("tags", [])):
            raise NotImplementedError(
                "el tag anon va cifrado NIP-04: no se finge")
        return {"result": payload, "id": id}

    def _cubre(self, permisos, metodo, payload):
        kind = (json.loads(payload).get("kind")
                if metodo == "sign_event" else None)
        return any(t == metodo and (k is None or k == kind)
                   for t, k in permisos)

    def atender_content_resolver(self, metodo, payload="",
                                 pubkey=None, current_user=None):
        validar_solicitud(metodo, payload, pubkey, current_user)
        if current_user is not None and current_user != self.user_pubkey:
            return None
        if self._cubre(self.rechazos_recordados, metodo, payload):
            return {"rejected": "true"}
        if not self._cubre(self.permisos_recordados, metodo, payload):
            return None
        r = self.atender(metodo, payload, pubkey, current_user)
        columnas = {"result": r["result"]}
        if "event" in r:
            columnas["event"] = r["event"]
        return columnas


def leer_intent(result_code, extras):
    """resultCode != RESULT_OK es fallo, no rechazo."""
    if result_code != RESULT_OK:
        raise RuntimeError(f"el firmante falló ({result_code})")
    return extras


def url_web(metodo, payload, pubkey=None, callback_url=None,
            return_type=None, compression_type="none"):
    if return_type not in (None, "signature", "event"):
        raise ValueError("returnType signature o event")
    if compression_type not in ("none", "gzip"):
        raise ValueError("compressionType none o gzip")
    query = {"type": metodo}
    if pubkey:
        query["pubkey"] = pubkey
    if callback_url:
        query["callbackUrl"] = callback_url
    if return_type:
        query["returnType"] = return_type
    if compression_type != "none":
        query["compressionType"] = compression_type
    return ("nostrsigner:" + urllib.parse.quote(payload, safe="")
            + "?" + urllib.parse.urlencode(query))


def main():
    ana, beto = FirmanteAndroid(), FirmanteAndroid()
    permisos = [{"type": "sign_event", "kind": 22242},
                {"type": "nip44_decrypt"}]
    conexion = ana.atender("get_public_key", permissions=permisos)
    assert _HEX64.match(conexion["result"])
    assert conexion["result"] == ana.user_pubkey
    assert conexion["package"] == "com.example.signer"

    payload = json.dumps({"created_at": 1700000000, "kind": 1,
                          "tags": [["t", "nip55"]],
                          "content": "firmado por el firmante"})
    firma = ana.atender("sign_event", payload,
                        current_user=ana.user_pubkey, id="pedido-1")
    assert firma["id"] == "pedido-1"
    assert re.match(r"^[0-9a-f]{128}$", firma["result"])
    firmado = json.loads(firma["event"])
    assert firmado["pubkey"] == ana.user_pubkey
    assert firmado["sig"] == firma["result"]

    cifrado = ana.atender("nip44_encrypt", "secreto del firmante",
                          pubkey=beto.user_pubkey,
                          current_user=ana.user_pubkey)["result"]
    assert "secreto" not in cifrado
    claro = beto.atender("nip44_decrypt", cifrado,
                         pubkey=ana.user_pubkey,
                         current_user=beto.user_pubkey)["result"]
    assert claro == "secreto del firmante"

    for metodo, carga, kw in [
            ("nip04_encrypt", "x", {"pubkey": beto.user_pubkey}),
            ("decrypt_zap_event",
             json.dumps({"kind": 9735, "tags": [["anon", "c"]]}), {})]:
        try:
            ana.atender(metodo, carga, **kw)
            raise AssertionError(f"{metodo} se fingió")
        except NotImplementedError:
            pass
    zap = json.dumps({"kind": 9735, "tags": [["p", ana.user_pubkey]]})
    assert ana.atender("decrypt_zap_event", zap)["result"] == zap

    rechazado = ana.atender("sign_event", payload, id="pedido-2",
                            aprobado=False)
    assert rechazado == {"id": "pedido-2", "rejected": True}
    assert leer_intent(RESULT_OK, rechazado)["rejected"] is True
    try:
        leer_intent(0, {})
        raise AssertionError("fallo leído como rechazo")
    except RuntimeError:
        pass
    assert ana.atender("sign_event", payload,
                       current_user=beto.user_pubkey)["rejected"]

    # Content Resolver: permiso por kind, rechazo recordado.
    auth = json.dumps({"created_at": 1700000000, "kind": 22242,
                       "tags": [], "content": ""})
    assert ana.atender_content_resolver(
        "sign_event", auth, current_user=ana.user_pubkey) is None
    ana.permisos_recordados.add(("sign_event", 22242))
    columnas = ana.atender_content_resolver(
        "sign_event", auth, current_user=ana.user_pubkey)
    assert re.match(r"^[0-9a-f]{128}$", columnas["result"])
    assert ana.atender_content_resolver(
        "sign_event", payload, current_user=ana.user_pubkey) is None
    ana.rechazos_recordados.add(("sign_event", None))
    assert ana.atender_content_resolver(
        "sign_event", payload,
        current_user=ana.user_pubkey) == {"rejected": "true"}

    # Web + gzip Signer1.
    url = url_web("sign_event", payload,
                  callback_url="https://example.com/?event=",
                  return_type="signature")
    assert url.startswith("nostrsigner:%7B") and "type=sign_event" in url
    comprimido = "Signer1" + base64.b64encode(
        gzip.compress(payload.encode())).decode()
    assert gzip.decompress(base64.b64decode(
        comprimido[len("Signer1"):])).decode() == payload
    print("  firmante Python: conexión, firma, nip44, rechazo, "
          "content resolver, web/gzip")

    proc, url_relay = arrancar_relay()
    try:
        autor, lector = Cliente(url_relay), Cliente(url_relay)
        lector.ws.enviar(["REQ", "vivo", {"kinds": [1],
                          "authors": [ana.user_pubkey]}])
        assert lector.ws.recibir()[0] == "EOSE"
        nota = json.loads(ana.atender("sign_event", json.dumps({
            "created_at": int(time.time()), "kind": 1,
            "tags": [["t", "nip55"]],
            "content": "firmado sin mostrar la privada"}),
            current_user=ana.user_pubkey)["event"])
        assert autor.publicar(nota)[2] is True
        en_vivo = lector.ws.recibir()
        assert en_vivo[2]["id"] == nota["id"]
        assert en_vivo[2]["pubkey"] == ana.user_pubkey
        lector.ws.enviar(["CLOSE", "vivo"])
        bajadas, _eose = lector.pedir({"authors": [ana.user_pubkey],
                                       "#t": ["nip55"]})
        assert [e["id"] for e in bajadas] == [nota["id"]]
        info = info11(url_relay)
        print(f"  NIP-11 supported_nips: {info['supported_nips']}")
        assert 55 in info["supported_nips"]
        print("NIP-55 OK: firmante firma/cifra, relay sirve por WS")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
