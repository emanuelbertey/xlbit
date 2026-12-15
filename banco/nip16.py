"""Banco Python NIP-16 contra el relay Dart.

Tratamiento por rango de kind (NIP-16, hoy fusionado en
NIP-01) con usuarios simulados por WebSocket: regular 9999
se guarda todo, reemplazable 10000 queda solo el más nuevo
por autor (el viejo tardío no pisa, otro autor convive) y
efímero 20000 llega en vivo pero no se guarda. NIP-11
declara 16.

Uso: python3 banco/nip16.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())

        def ids(filtro):
            evs, eose = lector.pedir(filtro)
            assert eose[0] == "EOSE", eose
            return {e["id"] for e in evs}

        reg1 = crear_evento(ana.claves, "regular uno", kind=9999,
                            creado=ahora)
        reg2 = crear_evento(ana.claves, "regular dos", kind=9999,
                            creado=ahora + 1)
        assert ana.publicar(reg1)[2] is True
        assert ana.publicar(reg2)[2] is True
        assert ids({"kinds": [9999]}) == {reg1["id"], reg2["id"]}
        print("  regular 9999: se guardan los dos")

        v1 = crear_evento(ana.claves, "v1", kind=10000, creado=ahora)
        v2 = crear_evento(ana.claves, "v2", kind=10000,
                          creado=ahora + 10)
        v0 = crear_evento(ana.claves, "v0 viejo", kind=10000,
                          creado=ahora - 10)
        de_beto = crear_evento(beto.claves, "de beto", kind=10000,
                               creado=ahora)
        for ev in (v1, v2, v0):
            assert ana.publicar(ev)[2] is True, ev
        assert beto.publicar(de_beto)[2] is True
        assert ids({"kinds": [10000]}) == {v2["id"], de_beto["id"]}
        print("  reemplazable 10000: queda el más nuevo por autor")

        lector.ws.enviar(["REQ", "vivo16", {"kinds": [20000]}])
        assert lector.ws.recibir()[0] == "EOSE"
        efimero = crear_evento(ana.claves, "efímero", kind=20000,
                               creado=ahora)
        assert ana.publicar(efimero)[2] is True
        en_vivo = lector.ws.recibir()
        assert en_vivo[0] == "EVENT" and en_vivo[2]["id"] == efimero["id"]
        lector.ws.enviar(["CLOSE", "vivo16"])
        assert ids({"ids": [efimero["id"]]}) == set()
        print("  efímero 20000: en vivo sí, guardado no")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 16 in info["supported_nips"]

        ana.cerrar(); beto.cerrar(); lector.cerrar()
        print("NIP-16 banco Python (tratamiento por rango): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
