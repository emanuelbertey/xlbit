"""Banco Python NIP-62 vanish contra el relay Dart: ALL_RELAYS borra
autor + 1059 dirigido, anti-rebroadcast, vanish ajeno no aplica,
sin tag relay inválido. NIP-11 declara 62."""
import base64
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay({"RELAY_URL": "ws://127.0.0.1:{puerto}"})
    try:
        yo, otro = Cliente(url), Cliente(url)
        ahora = int(time.time())
        nota = crear_evento(yo.claves, "borrame")
        assert yo.publicar(nota)[2] is True
        nota_otro = crear_evento(otro.claves, "quedate")
        assert otro.publicar(nota_otro)[2] is True
        wrap = crear_evento(otro.claves, base64.b64encode(bytes([2]) + bytes(98)).decode(), kind=1059,
                            tags=[["p", yo.claves.publica]])
        assert otro.publicar(wrap)[2] is True

        ajeno = crear_evento(yo.claves, "", kind=62, creado=ahora,
                             tags=[["relay", "wss://otro.example"]])
        assert yo.publicar(ajeno)[2] is True
        evs, _ = yo.pedir({"authors": [yo.claves.publica], "kinds": [1]})
        assert len(evs) == 1, evs

        vanish = crear_evento(yo.claves, "", kind=62, creado=ahora + 10,
                              tags=[["relay", "ALL_RELAYS"]])
        assert yo.publicar(vanish)[2] is True
        evs, _ = yo.pedir({"kinds": [1],
                           "authors": [yo.claves.publica,
                                       otro.claves.publica]})
        assert [e["id"] for e in evs] == [nota_otro["id"]], evs
        evs, _ = yo.pedir({"kinds": [1059],
                           "authors": [otro.claves.publica]})
        assert evs == [], evs

        re = yo.publicar(nota)
        assert re[2] is False and re[3].startswith("blocked:"), re
        nuevo = crear_evento(yo.claves, "volví", creado=ahora + 100)
        assert yo.publicar(nuevo)[2] is True
        sin_tag = crear_evento(otro.claves, "", kind=62)
        assert otro.publicar(sin_tag)[2] is False
        assert 62 in info11(url)["supported_nips"]
        print("NIP-62 banco Python: OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
