"""Banco Python NIP-78 contra el relay Dart.

Datos de app 30078 (d = app/contexto, reemplaza) y 78 (varios
por grupo) solo con el dueño autenticado (NIP-42): publicar,
pedir y contar sin auth = auth-required; otro autenticado no
ve ni cuenta lo ajeno (tampoco en vivo); la dueña ve lo suyo
por #d. Rechazo: 30078 sin d. NIP-11 declara 78 (con 65/66 declarados).

Uso: python3 banco/nip78.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def contar(cliente, filtro):
    cliente.ws.enviar(["COUNT", "c1", filtro])
    m = cliente.ws.recibir()
    if m[0] == "AUTH":
        cliente.desafio = m[1]
        m = cliente.ws.recibir()
    print(f"  COUNT {filtro} -> {m}")
    return m


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, anon = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        ajustes = crear_evento(
            ana.claves, json.dumps({"tema": "oscuro"}), kind=30078,
            creado=ahora, tags=[["d", "miapp:ajustes"]])

        # Sin auth: no entra, no se pide, no se cuenta.
        ok = ana.publicar(ajustes)
        assert ok[2] is False and "auth-required" in ok[3], ok
        evs, eose = anon.pedir({"kinds": [30078]})
        assert evs == [] and eose[0] == "CLOSED", (evs, eose)
        assert "auth-required" in eose[2], eose
        cerrado = contar(anon, {"kinds": [78, 30078]})
        assert cerrado[0] == "CLOSED", cerrado
        assert "auth-required" in cerrado[2], cerrado

        # Dueña autenticada (el desafío vino al publicar).
        ana.autenticar()
        assert ana.publicar(ajustes)[2] is True
        ajustes2 = crear_evento(
            ana.claves, json.dumps({"tema": "claro"}), kind=30078,
            creado=ahora + 1, tags=[["d", "miapp:ajustes"]])
        assert ana.publicar(ajustes2)[2] is True
        notas = [crear_evento(ana.claves, f"dato {i}", kind=78,
                              creado=ahora + 2 + i,
                              tags=[["d", "miapp:notas"]])
                 for i in range(2)]
        for n in notas:
            assert ana.publicar(n)[2] is True

        evs, _ = ana.pedir({"kinds": [78, 30078],
                            "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {
            ajustes2["id"], notas[0]["id"], notas[1]["id"]}, evs
        evs, _ = ana.pedir({"kinds": [30078], "#d": ["miapp:ajustes"]})
        assert [e["id"] for e in evs] == [ajustes2["id"]], evs
        print("  dueña ve: 30078 vigente + 2x78, por #d 1")

        # Otro autenticado: ni servido ni contado lo ajeno.
        beto.desafiar()
        beto.autenticar()
        evs, eose = beto.pedir({"kinds": [78, 30078],
                                "authors": [ana.claves.publica]})
        assert evs == [] and eose[0] == "EOSE", (evs, eose)
        evs, _ = beto.pedir({"authors": [ana.claves.publica]})
        assert evs == [], evs
        assert contar(beto, {"kinds": [78, 30078]})[2]["count"] == 0
        assert contar(ana, {"kinds": [78, 30078]})[2]["count"] == 3

        # En vivo tampoco: Beto suscripto a 78/1 solo recibe la
        # nota pública posterior, no el 78 nuevo de Ana.
        beto.ws.enviar(["REQ", "vivo",
                        {"kinds": [78, 1],
                         "authors": [ana.claves.publica]}])
        assert beto.ws.recibir()[0] == "EOSE"
        vivo78 = crear_evento(ana.claves, "dato vivo", kind=78,
                              creado=ahora + 10,
                              tags=[["d", "miapp:notas"]])
        assert ana.publicar(vivo78)[2] is True
        publica = crear_evento(ana.claves, "hola a todos", kind=1,
                              creado=ahora + 11)
        assert ana.publicar(publica)[2] is True
        m = beto.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == publica["id"], m
        print("  en vivo beto solo recibió la nota pública")
        beto.ws.enviar(["CLOSE", "vivo"])

        # 30078 sin d: rechazo NIP-78 aun autenticada.
        sin_d = crear_evento(ana.claves, "{}", kind=30078,
                             creado=ahora + 20)
        ok = ana.publicar(sin_d)
        assert ok[2] is False and "NIP-78" in ok[3], ok
        print(f"  rechazo sin d: {ok[3]}")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 78 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, anon):
            c.cerrar()
        print("NIP-78 banco Python (datos de app solo dueño): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
