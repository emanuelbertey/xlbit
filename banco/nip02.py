"""Banco Python NIP-02 seguir / dejar de seguir contra el relay Dart.

A publica perfil kind 0 y notas kind 1. B se suscribe a A
(REQ authors) y recibe historial + en vivo; B publica su lista de
seguidos kind 3 incluyendo a A. Después B deja de seguir: kind 3
nuevo sin A (reemplazable, queda solo el último) y CLOSE de la
suscripción; A publica otra nota y B ya no la recibe en vivo,
aunque sí queda en el historial. REQ por kind 3 de B devuelve
solo la lista sin A.

Uso: python3 banco/nip02.py
"""
import json
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto = Cliente(url), Cliente(url)
        ahora = int(time.time())

        perfil = crear_evento(
            ana.claves,
            json.dumps({"name": "ana", "about": "primera usuaria"}),
            kind=0, creado=ahora)
        assert ana.publicar(perfil)[2] is True
        nota1 = crear_evento(ana.claves, "hola, soy ana", creado=ahora + 1)
        nota2 = crear_evento(ana.claves, "segunda nota de ana",
                             creado=ahora + 2)
        assert ana.publicar(nota1)[2] is True
        assert ana.publicar(nota2)[2] is True

        # B se suscribe a A: historial kind 0 + kind 1 hasta EOSE.
        beto.ws.enviar(["REQ", "sigue-a",
                        {"authors": [ana.claves.publica], "kinds": [0, 1]}])
        historial = []
        while True:
            m = beto.ws.recibir()
            if m[0] == "EOSE":
                break
            assert m[0] == "EVENT" and m[1] == "sigue-a", m
            historial.append(m[2])
        contenidos = [e["content"] for e in historial]
        print(f"  historial de A para B: {contenidos}")
        assert [e["id"] for e in historial] == \
            [nota2["id"], nota1["id"], perfil["id"]], historial

        # B sigue a A: lista kind 3 (NIP-02) con tag p de A.
        sigue = crear_evento(
            beto.claves, "", kind=3, creado=ahora + 3,
            tags=[["p", ana.claves.publica, "", "ana"]])
        assert beto.publicar(sigue)[2] is True
        evs, _ = beto.pedir({"authors": [beto.claves.publica], "kinds": [3]})
        assert [e["id"] for e in evs] == [sigue["id"]], evs
        assert evs[0]["tags"][0][1] == ana.claves.publica, evs
        print("  kind 3 de B incluye a A")

        # En vivo: A publica y B lo recibe por la suscripción abierta.
        nota3 = crear_evento(ana.claves, "nota en vivo", creado=ahora + 4)
        assert ana.publicar(nota3)[2] is True
        m = beto.ws.recibir()
        print(f"  en vivo para B: {m[0]} {m[1]} {m[2]['content']!r}")
        assert m[0] == "EVENT" and m[1] == "sigue-a", m
        assert m[2]["id"] == nota3["id"], m

        # B deja de seguir: kind 3 nuevo sin A y CLOSE de la sub.
        deja = crear_evento(beto.claves, "", kind=3, creado=ahora + 5,
                            tags=[])
        assert beto.publicar(deja)[2] is True
        beto.ws.enviar(["CLOSE", "sigue-a"])
        print("  B publicó kind 3 sin A y cerró la suscripción")

        # A publica otra nota: B ya no la recibe en vivo.
        nota4 = crear_evento(ana.claves, "ya no me seguís", creado=ahora + 6)
        assert ana.publicar(nota4)[2] is True
        beto.ws.sock.settimeout(1.5)
        try:
            m = beto.ws.recibir()
            raise AssertionError(f"B recibió tras dejar de seguir: {m}")
        except (socket.timeout, TimeoutError):
            print("  B no recibió nada en vivo tras el CLOSE (1.5 s)")
        finally:
            beto.ws.sock.settimeout(None)

        # La nota sí quedó guardada: historial nuevo la trae.
        evs, _ = beto.pedir({"authors": [ana.claves.publica], "kinds": [1]})
        assert nota4["id"] in [e["id"] for e in evs], evs
        print(f"  historial kind 1 de A: {[e['content'] for e in evs]}")

        # Reemplazable: REQ kind 3 de B devuelve solo la lista sin A.
        evs, _ = beto.pedir({"authors": [beto.claves.publica], "kinds": [3]})
        assert len(evs) == 1 and evs[0]["id"] == deja["id"], evs
        assert all(t[1] != ana.claves.publica
                   for t in evs[0]["tags"] if t and t[0] == "p"), evs
        print(f"  kind 3 final de B: tags={evs[0]['tags']} (sin A)")

        # Forma inválida (NIP-02): se rechaza y no pisa la válida.
        invalidas = [
            crear_evento(beto.claves, "", kind=3, creado=ahora + 7,
                         tags=[["p", "ana"]]),
            crear_evento(beto.claves, "", kind=3, creado=ahora + 8,
                         tags=[["p", ana.claves.publica],
                               ["p", ana.claves.publica]]),
            crear_evento(beto.claves, "", kind=3, creado=ahora + 9,
                         tags=[["p", ana.claves.publica,
                                "https://relay.example.com"]]),
            crear_evento(beto.claves, "sigo a ana", kind=3,
                         creado=ahora + 10),
        ]
        for e in invalidas:
            ok = beto.publicar(e)
            assert ok[2] is False and "NIP-02" in ok[3], ok
        evs, _ = beto.pedir({"authors": [beto.claves.publica],
                             "kinds": [3]})
        assert [e["id"] for e in evs] == [deja["id"]], evs
        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 2 in info["supported_nips"], info
        assert 65 not in info["supported_nips"], info
        assert 66 not in info["supported_nips"], info

        ana.cerrar(); beto.cerrar()
        print("NIP-02 banco Python (publicar/suscribirse/dejar de seguir): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
