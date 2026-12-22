"""Banco Python NIP-77: NEG-OPEN/NEG-MSG contra el relay Dart con
el espejo negentropy_proto; have/need exactos, NEG-ERR, NEG-CLOSE."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from negentropy_proto import Negentropy  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        yo = Cliente(url)
        ahora = int(time.time())
        en_relay = []
        for i in range(30):
            e = crear_evento(yo.claves, f"relay {i}",
                             creado=ahora - 1000 + i * 10)
            en_relay.append(e)
            assert yo.publicar(e)[2] is True
        solo_cliente = [crear_evento(yo.claves, f"cliente {i}",
                                     creado=ahora - 500 + i * 10)
                        for i in range(5)]
        mios = en_relay[:20] + solo_cliente
        neg = Negentropy([(e["created_at"], bytes.fromhex(e["id"]))
                          for e in mios])
        yo.ws.enviar(["NEG-OPEN", "sync1",
                      {"kinds": [1], "authors": [yo.claves.publica]},
                      neg.initiate().hex()])
        have, need = set(), set()
        for _ in range(20):
            m = yo.ws.recibir()
            assert m[0] == "NEG-MSG", m
            respuesta, h, n = neg.reconcile(bytes.fromhex(m[2]))
            have.update(x.hex() for x in h)
            need.update(x.hex() for x in n)
            if respuesta is None:
                break
            yo.ws.enviar(["NEG-MSG", "sync1", respuesta.hex()])
            if Negentropy([]).reconcile(respuesta)[0] is None:
                break  # todo Skip: el relay no contesta más
        assert have == {e["id"] for e in solo_cliente}, have
        assert need == {e["id"] for e in en_relay[20:]}, need
        print(f"  have={len(have)} need={len(need)} exactos")

        yo.ws.enviar(["NEG-CLOSE", "sync1"])
        yo.ws.enviar(["NEG-MSG", "sync1", "61"])
        m = yo.ws.recibir()
        assert m[0] == "NEG-ERR" and m[2].startswith("closed:"), m
        yo.ws.enviar(["NEG-OPEN", "dm", {"kinds": [1059]}, "61"])
        m = yo.ws.recibir()
        assert yo.ws.desafio, "sin desafío AUTH"
        assert m[0] == "NEG-ERR" and m[2].startswith("auth-required:"), m
        assert 77 in info11(url)["supported_nips"]
        print("NIP-77 banco Python: OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
