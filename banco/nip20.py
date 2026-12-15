"""Banco Python NIP-20 contra el relay Dart.

Resultados de comando (NIP-20, hoy fusionado en NIP-01) con
usuarios simulados por WebSocket: OK true con mensaje vacío,
duplicado true `duplicate:`, firma rota y mal formado con id
false `invalid:`, protegido sin auth `auth-required:` tras el
desafío, borrado republicado false `blocked:` y REQ inválido
CLOSED `unsupported:`/`error:`. NIP-11 declara 20.

Uso: python3 banco/nip20.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

PREFIJO = re.compile(
    r"^(duplicate|pow|blocked|rate-limited|invalid|restricted|"
    r"mute|error|auth-required|unsupported): .+")


def rechazado(ok, id_evento, prefijo):
    assert len(ok) == 4 and ok[0] == "OK", ok
    assert ok[1] == id_evento and ok[2] is False, ok
    assert ok[3].startswith(prefijo + ": "), ok
    assert PREFIJO.match(ok[3]), ok


def main():
    proc, url = arrancar_relay()
    try:
        ana = Cliente(url)

        nota = crear_evento(ana.claves, "hola nip20", kind=1)
        assert ana.publicar(nota) == ["OK", nota["id"], True, ""]
        dup = ana.publicar(nota)
        assert dup[2] is True and dup[3].startswith("duplicate: "), dup
        print("  aceptado OK true '' y duplicado duplicate:")

        rota = crear_evento(ana.claves, "firma rota", kind=1)
        rota["sig"] = ("0" if rota["sig"][0] != "0" else "1") + rota["sig"][1:]
        rechazado(ana.publicar(rota), rota["id"], "invalid")
        ana.ws.enviar(["EVENT", {"id": "a" * 64, "kind": "uno"}])
        rechazado(ana.ws.recibir(), "a" * 64, "invalid")
        print("  firma rota y mal formado con id: invalid:")

        protegido = crear_evento(ana.claves, "protegido", kind=1,
                                 tags=[["-"]])
        rechazado(ana.publicar(protegido), protegido["id"],
                  "auth-required")
        print("  protegido sin auth: auth-required:")

        borrado = crear_evento(ana.claves, "", kind=5,
                               tags=[["e", nota["id"]]])
        assert ana.publicar(borrado)[2] is True
        rechazado(ana.publicar(nota), nota["id"], "blocked")
        print("  borrado republicado: blocked:")

        ana.ws.enviar(["REQ", "malo1", {"#xx": ["a"]}])
        cerrado = ana.ws.recibir()
        assert cerrado[0] == "CLOSED" and cerrado[1] == "malo1", cerrado
        assert cerrado[2].startswith("unsupported: "), cerrado
        ana.ws.enviar(["REQ", "malo2", {"kinds": ["uno"]}])
        cerrado = ana.ws.recibir()
        assert cerrado[0] == "CLOSED", cerrado
        assert cerrado[2].startswith("error: "), cerrado
        print("  REQ inválido: CLOSED unsupported:/error:")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 20 in info["supported_nips"]

        ana.cerrar()
        print("NIP-20 banco Python (resultados de comando): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
