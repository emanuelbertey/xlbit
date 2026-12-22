"""Banco Python NIP-29 grupos contra el relay Dart.

Ana crea grupo privado/restringido/cerrado (9007), el relay firma
metadata 39000-39003, Beto no-miembro no escribe ni entra sin
código, invitación 9009 de un solo uso (el código no se sirve por
REQ), chat kind 9 en vivo solo a la admin autenticada, anónimo no
ve el historial privado, moderator borra (9005) pero no edita,
leave 9022 y delete-group 9008 que purga. NIP-11 declara 29.

Uso: python3 banco/nip29.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

GRUPO = "mate-club"


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, carla = (Cliente(url) for _ in range(3))
        ahora = int(time.time())
        dt = [0]

        def ev(cliente, kind, contenido, extra=()):
            dt[0] += 1
            return crear_evento(cliente.claves, contenido, kind=kind,
                                creado=ahora + dt[0],
                                tags=[["h", GRUPO], *extra])

        ana.desafiar(); ana.autenticar()
        beto.desafiar(); beto.autenticar()

        ok = ana.publicar(ev(ana, 9007, "", [
            ["name", "Mate Club"], ["about", "grupo de prueba"],
            ["private"], ["restricted"], ["closed"],
            ["supported_kinds", "9", "1"]]))
        print(f"  create-group -> {ok[3]}")
        assert ok[2] is True, ok

        evs, _ = ana.pedir({"kinds": [39000, 39001, 39002, 39003],
                            "#d": [GRUPO]})
        por_kind = {e["kind"]: e for e in evs}
        print(f"  metadata kinds: {sorted(por_kind)} "
              f"firmada por {evs[0]['pubkey'][:12]}…")
        assert set(por_kind) == {39000, 39001, 39002, 39003}, evs
        assert ["name", "Mate Club"] in por_kind[39000]["tags"]
        assert ["p", ana.claves.publica, "admin"] in \
            por_kind[39001]["tags"]
        self_pub = info11(url)["self"]
        assert all(e["pubkey"] == self_pub for e in evs), evs

        ok = beto.publicar(ev(beto, 9, "hola sin ser miembro"))
        assert ok[2] is False and "restricted:" in ok[3], ok
        ok = beto.publicar(ev(beto, 9021, "quiero entrar"))
        assert ok[2] is False and ("cerrado" in ok[3] or "closed" in ok[3]), ok

        ok = ana.publicar(ev(ana, 9009, "", [["code", "secreto-123"]]))
        assert ok[2] is True, ok
        evs, _ = ana.pedir({"kinds": [9009], "#h": [GRUPO]})
        assert evs == [], "el código de invitación no se sirve"

        ok = beto.publicar(ev(beto, 9021, "", [["code", "secreto-123"]]))
        print(f"  join con invitación -> {ok[3]}")
        assert ok[2] is True, ok
        ok = carla.publicar(ev(carla, 9021, "", [["code", "secreto-123"]]))
        assert ok[2] is False, "invitación ya usada"

        # Ana escucha en vivo; anónimo no ve historial privado.
        ana.ws.enviar(["REQ", "grupo-vivo",
                       {"kinds": [9], "#h": [GRUPO]}])
        assert ana.ws.recibir()[0] == "EOSE"
        anon = Cliente(url)
        evs, eose = anon.pedir({"kinds": [9, 9000], "#h": [GRUPO]})
        assert evs == [], evs
        print(f"  anónimo historial privado: 0 eventos, EOSE {eose[2]}")

        chat = ev(beto, 9, "hola grupo, soy beto")
        assert beto.publicar(chat)[2] is True
        m = ana.ws.recibir()
        print(f"  en vivo grupo: {m[2]['content']!r}")
        assert m[0] == "EVENT" and m[2]["id"] == chat["id"], m
        ana.ws.enviar(["CLOSE", "grupo-vivo"])

        ok = ana.publicar(ev(ana, 9000, "",
                             [["p", carla.claves.publica, "moderator"]]))
        assert ok[2] is True, ok
        ok = carla.publicar(ev(carla, 9002, "", [["name", "Hackeado"]]))
        assert ok[2] is False, ok
        ok = carla.publicar(ev(carla, 9005, "spam", [["e", chat["id"]]]))
        print(f"  delete-event moderator -> {ok[3]}")
        assert ok[2] is True, ok
        evs, _ = beto.pedir({"kinds": [9], "#h": [GRUPO]})
        assert evs == [], evs

        ok = beto.publicar(ev(beto, 9022, "me voy"))
        assert ok[2] is True, ok
        ok = beto.publicar(ev(beto, 9, "sigo acá?"))
        assert ok[2] is False, ok

        ok = ana.publicar(ev(ana, 9008, ""))
        print(f"  delete-group -> {ok[3]}")
        assert ok[2] is True, ok
        evs, _ = ana.pedir({"#h": [GRUPO]})
        assert evs == [], evs
        evs, _ = ana.pedir({"kinds": [39000, 39001, 39002, 39003],
                            "#d": [GRUPO]})
        assert evs == [], evs

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 29 in info["supported_nips"], info

        for c in (ana, beto, carla, anon):
            c.cerrar()
        print("NIP-29 banco Python (grupo privado, invitación, "
              "moderator, leave, delete): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
