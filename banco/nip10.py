"""Banco Python NIP-10 notas e hilos contra el relay Dart.

Ana publica la raíz kind 1; Beto responde directo con un solo
tag e marcado "root" + p de Ana; un lector se suscribe por #e
(historial + viva); Carla responde anidada a Beto con e root +
e reply y p de Ana y Beto, y le llega en vivo al lector; Ana
cita la respuesta de Beto con tag q + p de Beto. REQ ids+#e
trae el hilo completo (raíz + respuesta + anidada), REQ
authors/kinds, #q y #p filtran, tags preservados tal cual y
NIP-11 declara 10.

Uso: python3 banco/nip10.py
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
        ana, beto, carla, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        raiz = crear_evento(ana.claves, "hilo: mate amargo o dulce?",
                            creado=ahora)
        assert ana.publicar(raiz)[2] is True

        # Respuesta directa: un solo e "root" + p de Ana.
        respuesta = crear_evento(
            beto.claves, "amargo, obvio", creado=ahora + 1,
            tags=[["e", raiz["id"], "", "root", ana.claves.publica],
                  ["p", ana.claves.publica]])
        assert beto.publicar(respuesta)[2] is True

        # Lector suscrito al hilo por #e: historial, sub queda viva.
        lector.ws.enviar(["REQ", "hilo",
                          {"kinds": [1], "#e": [raiz["id"]]}])
        historial = []
        while True:
            m = lector.ws.recibir()
            if m[0] == "EOSE":
                break
            assert m[0] == "EVENT" and m[1] == "hilo", m
            historial.append(m[2])
        print(f"  historial #e: {[e['content'] for e in historial]}")
        assert [e["id"] for e in historial] == [respuesta["id"]]

        # Anidada de Carla a Beto: e root + e reply, p de ambos.
        anidada = crear_evento(
            carla.claves, "amargo y con yuyos", creado=ahora + 2,
            tags=[["e", raiz["id"], "", "root", ana.claves.publica],
                  ["e", respuesta["id"], "", "reply",
                   beto.claves.publica],
                  ["p", ana.claves.publica],
                  ["p", beto.claves.publica]])
        assert carla.publicar(anidada)[2] is True
        m = lector.ws.recibir()
        print(f"  en vivo por #e: {m[0]} {m[1]} {m[2]['content']!r}")
        assert m[0] == "EVENT" and m[1] == "hilo", m
        assert m[2]["id"] == anidada["id"], m
        lector.ws.enviar(["CLOSE", "hilo"])

        # Cita q de Ana a la respuesta de Beto, p de Beto.
        cita = crear_evento(
            ana.claves, "esto: nostr:nevent1ejemplo", creado=ahora + 3,
            tags=[["q", respuesta["id"], "", beto.claves.publica],
                  ["p", beto.claves.publica]])
        assert ana.publicar(cita)[2] is True

        # Hilo completo: ids raíz OR #e raíz (la raíz no lleva e).
        lector.ws.enviar(["REQ", "hilo-completo",
                          {"ids": [raiz["id"]]},
                          {"kinds": [1], "#e": [raiz["id"]]}])
        hilo = []
        while True:
            m = lector.ws.recibir()
            if m[0] == "EOSE":
                break
            assert m[0] == "EVENT" and m[1] == "hilo-completo", m
            hilo.append(m[2])
        lector.ws.enviar(["CLOSE", "hilo-completo"])
        print(f"  hilo completo ids+#e: {[e['content'] for e in hilo]}")
        assert {e["id"] for e in hilo} == \
            {raiz["id"], respuesta["id"], anidada["id"]}, hilo
        por_id = {e["id"]: e for e in hilo}
        assert por_id[respuesta["id"]]["tags"] == respuesta["tags"]
        assert por_id[anidada["id"]]["tags"] == anidada["tags"]

        # REQ authors/kinds: solo notas de Beto.
        evs, _ = lector.pedir({"authors": [beto.claves.publica],
                               "kinds": [1]})
        assert [e["id"] for e in evs] == [respuesta["id"]], evs

        # REQ #q: quién citó a Beto; REQ #p: involucran a Beto.
        evs, _ = lector.pedir({"kinds": [1], "#q": [respuesta["id"]]})
        print(f"  cita #q: {[e['content'] for e in evs]}")
        assert [e["id"] for e in evs] == [cita["id"]], evs
        assert evs[0]["tags"] == cita["tags"], evs
        evs, _ = lector.pedir({"kinds": [1],
                               "#p": [beto.claves.publica]})
        assert {e["id"] for e in evs} == {anidada["id"], cita["id"]}, evs

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 10 in info["supported_nips"], info

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-10 banco Python (hilo root/reply, cita q, en vivo): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
