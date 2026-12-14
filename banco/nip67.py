"""Banco Python NIP-67: EOSE finish/more/auth, AUTH antes del EOSE."""
import base64
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        yo = Cliente(url)
        for i in range(3):
            assert yo.publicar(crear_evento(yo.claves, f"n{i}"))[2] is True
        evs, eose = yo.pedir({"kinds": [1]})
        assert len(evs) == 3 and eose[2] == ["finish"], eose
        evs, eose = yo.pedir({"kinds": [1], "limit": 2})
        assert len(evs) == 2 and "more" in eose[2], eose

        ana, envoltorio = Cliente(url), Cliente(url)
        wrap = crear_evento(envoltorio.claves, base64.b64encode(bytes([2]) + bytes(98)).decode(), kind=1059,
                            tags=[["p", ana.claves.publica]])
        assert envoltorio.publicar(wrap)[2] is True
        anon = Cliente(url)
        anon.ws.enviar(["REQ", "s", {}])
        m1 = anon.ws.recibir()
        # Pueden venir EVENT kind 1 antes; AUTH debe ir antes del EOSE.
        while m1[0] == "EVENT":
            m1 = anon.ws.recibir()
        assert m1[0] == "AUTH", m1
        m2 = anon.ws.recibir()
        assert m2[0] == "EOSE" and "auth" in m2[2], m2
        assert 67 in info11(url)["supported_nips"]
        print("NIP-67 banco Python: OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
