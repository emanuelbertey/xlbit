"""Banco Python NIP-A4 contra el relay Dart.

Mensajes públicos kind 24: a un destinatario con relay
hint y a varios con expiración NIP-40, en vivo, REQ #p
por destinatario, cita q a una nota y reacción kind 7
con k=24. Rechazos sin guardar: content vacío, sin p,
p repetido, hint https, tag e (sin hilos). NIP-11
declara A4 en extensiones (con 65/66 declarados).

Uso: python3 banco/nipa4.py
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
        # Filtros acotados a los autores del test: la DB de la
        # auditoría 100 usuarios no está vacía.
        autores = [ana.claves.publica, beto.claves.publica]
        lector.ws.enviar(["REQ", "vivo", {"kinds": [24, 7, 1],
                                          "authors": autores}])
        assert lector.ws.recibir()[0] == "EOSE"

        def en_vivo(autor, ev):
            assert autor.publicar(ev)[2] is True, ev
            m = lector.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            return ev

        aviso = en_vivo(ana, crear_evento(
            ana.claves, "Beto, te dejé el libro en la puerta.",
            kind=24, creado=ahora,
            tags=[["p", beto.claves.publica,
                   "wss://relay.example"]]))
        grupal = en_vivo(ana, crear_evento(
            ana.claves, "Mañana a las 10 en la plaza.",
            kind=24, creado=ahora + 1,
            tags=[["p", beto.claves.publica],
                  ["p", carla.claves.publica],
                  ["expiration", str(ahora + 86400)]]))
        nota = en_vivo(beto, crear_evento(
            beto.claves, "Publiqué el horario nuevo.",
            kind=1, creado=ahora + 2, tags=[]))
        cita = en_vivo(ana, crear_evento(
            ana.claves, "Carla, mirá esto.",
            kind=24, creado=ahora + 3,
            tags=[["p", carla.claves.publica],
                  ["q", nota["id"], "wss://relay.example",
                   beto.claves.publica]]))
        en_vivo(beto, crear_evento(
            beto.claves, "+", kind=7, creado=ahora + 4,
            tags=[["e", aviso["id"]],
                  ["p", ana.claves.publica], ["k", "24"]]))
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  aviso/grupal/cita/reacción en vivo")

        evs, _ = lector.pedir({"kinds": [24],
                               "#p": [beto.claves.publica]})
        assert {e["id"] for e in evs} == {aviso["id"],
                                          grupal["id"]}, evs
        evs, _ = lector.pedir({"kinds": [24],
                               "#p": [carla.claves.publica]})
        assert {e["id"] for e in evs} == {grupal["id"],
                                          cita["id"]}, evs
        print("  notificaciones por #p")

        invalidos = [
            ("content vacío", "", [["p", beto.claves.publica]]),
            ("sin p", "hola", [["t", "aviso"]]),
            ("p repetido", "hola",
             [["p", beto.claves.publica],
              ["p", beto.claves.publica]]),
            ("hint https", "hola",
             [["p", beto.claves.publica,
               "https://relay.example"]]),
            ("tag e (hilo)", "hola",
             [["p", beto.claves.publica], ["e", nota["id"]]]),
        ]
        for i, (nombre, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=24,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-A4" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [24], "authors": autores})
        assert {e["id"] for e in evs} == {
            aviso["id"], grupal["id"], cita["id"]}, evs
        print("  guardados solo los válidos")

        info = info11(url)
        print(f"  extensiones: {info['supported_nip_extensions']}")
        assert "A4" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-A4 banco Python (mensajes públicos): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
