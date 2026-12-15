"""Banco Python NIP-88 encuestas contra el relay Dart.

Ana publica encuesta 1068 singlechoice con relay/endsAt
(llega en vivo), Beto y Caro responden 1018 y se consultan
por #e; encuesta multiplechoice con respuesta de dos
opciones; encuesta sin polltype. Rechazos: una sola opción,
id repetido, polltype roto, endsAt pasado, respuesta sin e,
sin response. NIP-11 declara 88 (con 65/66 declarados).

Uso: python3 banco/nip88.py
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
        ana, beto, caro, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "encuestas", {"kinds": [1068]}])
        assert lector.ws.recibir()[0] == "EOSE"

        encuesta = crear_evento(
            ana.claves, "Pineapple on pizza", kind=1068,
            creado=ahora, tags=[
                ["option", "qj518h583", "Yay"],
                ["option", "gga6cdnqj", "Nay"],
                ["relay", url],
                ["polltype", "singlechoice"],
                ["endsAt", str(ahora + 3600)],
            ])
        assert ana.publicar(encuesta)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == encuesta["id"], vivo
        print(f"  en vivo encuesta: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "encuestas"])

        voto_beto = crear_evento(
            beto.claves, "", kind=1018, creado=ahora + 1, tags=[
                ["e", encuesta["id"], url],
                ["response", "qj518h583"],
            ])
        assert beto.publicar(voto_beto)[2] is True
        voto_caro = crear_evento(
            caro.claves, "", kind=1018, creado=ahora + 2, tags=[
                ["e", encuesta["id"]],
                ["response", "gga6cdnqj"],
            ])
        assert caro.publicar(voto_caro)[2] is True
        evs, _ = lector.pedir({"kinds": [1018], "#e": [encuesta["id"]]})
        assert {e["id"] for e in evs} == {voto_beto["id"], voto_caro["id"]}, evs
        print(f"  respuestas por #e: {len(evs)}")

        multi = crear_evento(
            ana.claves, "¿Qué toppings?", kind=1068,
            creado=ahora + 3, tags=[
                ["option", "a1", "Jamón"],
                ["option", "b2", "Queso"],
                ["option", "c3", "Ananá"],
                ["polltype", "multiplechoice"],
            ])
        assert ana.publicar(multi)[2] is True
        voto_multi = crear_evento(
            beto.claves, "", kind=1018, creado=ahora + 4, tags=[
                ["e", multi["id"]],
                ["response", "a1"],
                ["response", "c3"],
            ])
        assert beto.publicar(voto_multi)[2] is True

        sin_tipo = crear_evento(
            ana.claves, "¿Mate amargo?", kind=1068,
            creado=ahora + 5, tags=[
                ["option", "si", "Sí"],
                ["option", "no", "No"],
            ])
        assert ana.publicar(sin_tipo)[2] is True
        evs, _ = lector.pedir({"kinds": [1068],
                               "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {
            encuesta["id"], multi["id"], sin_tipo["id"]}, evs
        print(f"  encuestas guardadas: {len(evs)}")

        invalidas = [
            ("una sola opción", 1068, "¿?", [["option", "a1", "A"]]),
            ("id repetido", 1068, "¿?", [["option", "a1", "A"],
                                         ["option", "a1", "Otra"]]),
            ("polltype roto", 1068, "¿?", [["option", "a1", "A"],
                                           ["option", "b2", "B"],
                                           ["polltype", "ranked"]]),
            ("endsAt pasado", 1068, "¿?", [["option", "a1", "A"],
                                           ["option", "b2", "B"],
                                           ["endsAt", str(ahora)]]),
            ("respuesta sin e", 1018, "", [["response", "a1"]]),
            ("respuesta sin response", 1018, "", [["e", encuesta["id"]]]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidas):
            ev = crear_evento(ana.claves, content, kind=kind,
                              tags=tags, creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-88" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 88 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, caro, lector):
            c.cerrar()
        print("NIP-88 banco Python (encuestas 1068/1018): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
