"""Banco Python NIP-26 contra el relay Dart.

Nota kind 1 firmada por el delegado con tag delegation
válido (token del delegante sobre sha256 de
"nostr:delegation:<delegado>:<condiciones>", condiciones
kind + ventana created_at) en vivo y por REQ; varios kind=
aceptan cualquiera; sin tag entra como siempre. Rechazos
sin guardar: token de otro delegado, condiciones cambiadas
tras firmar, kind fuera, created_at en la cota/vencido,
condición no soportada, sin condiciones, tag duplicado /
corto / pubkey o token no hex. NIP-11 declara 26 (con 65/66 declarados).

Uso: python3 banco/nip26.py
"""
import hashlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def tag_delegacion(delegante, pubkey_delegado, condiciones):
    resumen = hashlib.sha256(
        f"nostr:delegation:{pubkey_delegado}:{condiciones}"
        .encode()).digest()
    return ["delegation", delegante.publica, condiciones,
            delegante.firmar(resumen)]


def main():
    proc, url = arrancar_relay()
    try:
        delegado_c, lector = Cliente(url), Cliente(url)
        delegante, otro = Claves(), Claves()
        delegado = delegado_c.claves
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {"kinds": [1], "authors": [delegado.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"

        condiciones = (f"kind=1&created_at>{ahora - 60}"
                       f"&created_at<{ahora + 2592000}")
        tag = tag_delegacion(delegante, delegado.publica, condiciones)
        delegada = crear_evento(
            delegado, "hola de parte del delegante", kind=1,
            tags=[tag], creado=ahora)
        assert delegado_c.publicar(delegada)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == delegada["id"], m
        assert m[2]["pubkey"] == delegado.publica, m
        assert tag in m[2]["tags"], m
        print("  delegada válida en vivo")

        multi = crear_evento(
            delegado, "kind entre varios", kind=1,
            tags=[tag_delegacion(
                delegante, delegado.publica,
                f"kind=0&kind=1&created_at>{ahora - 60}")],
            creado=ahora + 1)
        assert delegado_c.publicar(multi)[2] is True
        assert lector.ws.recibir()[2]["id"] == multi["id"]

        propia = crear_evento(
            delegado, "nota propia", kind=1, creado=ahora + 2)
        assert delegado_c.publicar(propia)[2] is True
        assert lector.ws.recibir()[2]["id"] == propia["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  multi-kind y sin tag entran igual")

        evs, _ = lector.pedir({"kinds": [1], "authors": [delegado.publica]})
        assert {e["id"] for e in evs} == {
            delegada["id"], multi["id"], propia["id"]}, evs
        servida = next(e for e in evs if e["id"] == delegada["id"])
        assert tag in servida["tags"], servida

        invalidos = [
            ("token de otro delegado",
             [tag_delegacion(delegante, otro.publica, condiciones)],
             ahora + 10),
            ("condiciones cambiadas",
             [["delegation", delegante.publica,
               f"kind=1&created_at>{ahora - 60}"
               f"&created_at<{ahora + 9999999}", tag[3]]],
             ahora + 11),
            ("kind fuera de condiciones",
             [tag_delegacion(delegante, delegado.publica,
                             f"kind=0&created_at>{ahora - 60}")],
             ahora + 12),
            ("created_at en la cota",
             [tag_delegacion(delegante, delegado.publica,
                             f"kind=1&created_at>{ahora}")],
             ahora),
            ("created_at vencido",
             [tag_delegacion(delegante, delegado.publica,
                             f"kind=1&created_at<{ahora}")],
             ahora + 13),
            ("condición no soportada",
             [tag_delegacion(delegante, delegado.publica,
                             "kind=1&content=hola")],
             ahora + 14),
            ("sin condiciones",
             [tag_delegacion(delegante, delegado.publica, "")],
             ahora + 15),
            ("tag duplicado", [tag, tag], ahora + 16),
            ("tag corto",
             [["delegation", delegante.publica, condiciones]],
             ahora + 17),
            ("pubkey delegante no hex",
             [["delegation", "zz", condiciones, tag[3]]],
             ahora + 18),
            ("token no hex",
             [["delegation", delegante.publica, condiciones, "zz"]],
             ahora + 19),
        ]
        for nombre, tags, creado in invalidos:
            ev = crear_evento(
                delegado, "no debería entrar", kind=1,
                tags=tags, creado=creado)
            ok = delegado_c.publicar(ev)
            assert ok[2] is False and "NIP-26" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1], "authors": [delegado.publica]})
        assert {e["id"] for e in evs} == {
            delegada["id"], multi["id"], propia["id"]}, evs
        print("  los inválidos no se guardaron")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 26 in info["supported_nips"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (delegado_c, lector):
            c.cerrar()
        print("NIP-26 banco Python (firma delegada): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
