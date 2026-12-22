"""Banco Python NIP-47 contra el relay Dart.

Wallet Connect: info 13194 público reemplazable del servicio
(capacidades + encryption + extensions, la edición pisa a la
anterior), pedido 23194 pay_invoice cifrado NIP-44 de verdad
que el servicio descifra y responde 23195 con tag e al pedido,
pedido legacy sin tag encryption con forma NIP-04 y
notificación 23197. El relay solo rutea lo privado a su
destinatario autenticado (NIP-42): espía autenticado como
tercero y curioso amplio sin autenticar no lo reciben (nota
marcador), pedir 23194 sin auth es auth-required y los
efímeros no se guardan (REQ vacío, COUNT 0). Rechazos sin
difundir: info con esquema desconocido, pedido texto plano,
esquema que no coincide con el payload, sin p, respuesta
sin e. NIP-11 declara 47 (con 65/66 declarados).

Uso: python3 banco/nip47.py
"""
import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from nip44 import cifrar, clave_conversacion, descifrar  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        cliente, servicio, espia, curioso = (Cliente(url)
                                             for _ in range(4))
        ahora = int(time.time())

        def cifrar_para(de, para, pedido):
            conv = clave_conversacion(de.claves.d, para.claves.publica)
            return cifrar(conv, json.dumps(pedido))

        def descifrar_de(yo, otro, payload):
            conv = clave_conversacion(yo.claves.d, otro.claves.publica)
            return json.loads(descifrar(conv, payload))

        payload_nip04 = (base64.b64encode(bytes([7]) * 32).decode()
                         + "?iv="
                         + base64.b64encode(bytes([3]) * 16).decode())

        # Pedir 23194 sin autenticar: AUTH + CLOSED auth-required.
        curioso.ws.enviar(["REQ", "sin-auth", {"kinds": [23194]}])
        m = curioso.ws.recibir()
        assert curioso.ws.desafio, "sin desafío AUTH"
        assert m[0] == "CLOSED" and "auth-required" in m[2], m
        print(f"  REQ 23194 sin auth -> {m}")

        curioso.ws.enviar(["REQ", "amplio",
                           {"authors": [cliente.claves.publica,
                                        servicio.claves.publica]}])
        assert curioso.ws.recibir()[0] == "EOSE"
        espia.desafiar()
        espia.autenticar()
        espia.ws.enviar(["REQ", "espia",
                         {"kinds": [23194, 23195, 23197, 1],
                          "authors": [cliente.claves.publica,
                                      servicio.claves.publica]}])
        assert espia.ws.recibir()[0] == "EOSE"
        for quien, sub, kinds in (
                (servicio, "servicio", [23194]),
                (cliente, "cliente", [23195, 23197])):
            quien.desafiar()
            quien.autenticar()
            quien.ws.enviar(["REQ", sub, {
                "kinds": kinds, "#p": [quien.claves.publica]}])
            assert quien.ws.recibir()[0] == "EOSE"

        # Info 13194 público y reemplazable.
        info = crear_evento(
            servicio.claves,
            "pay_invoice get_balance get_info make_invoice lookup_invoice",
            kind=13194, creado=ahora,
            tags=[["encryption", "nip44_v2 nip04"],
                  ["extensions", "02 03 04 06 07 08"]])
        assert servicio.publicar(info)[2] is True
        assert curioso.ws.recibir()[2]["id"] == info["id"]
        info2 = crear_evento(
            servicio.claves, "pay_invoice get_balance notifications",
            kind=13194, creado=ahora + 1,
            tags=[["encryption", "nip44_v2"],
                  ["notifications", "payment_received payment_sent"]])
        assert servicio.publicar(info2)[2] is True
        assert curioso.ws.recibir()[2]["id"] == info2["id"]
        evs, _ = curioso.pedir({"kinds": [13194],
                                "authors": [servicio.claves.publica]})
        assert [e["id"] for e in evs] == [info2["id"]], evs
        print("  info 13194 público y reemplazado por la edición")

        # Pedido pay_invoice cifrado NIP-44 de verdad.
        pedido_ev = crear_evento(
            cliente.claves,
            cifrar_para(cliente, servicio, {
                "method": "pay_invoice",
                "params": {"invoice": "lnbc50n1...", "amount": 5000}}),
            kind=23194, creado=ahora + 2,
            tags=[["encryption", "nip44_v2"],
                  ["p", servicio.claves.publica],
                  ["expiration", str(ahora + 600)]])
        assert cliente.publicar(pedido_ev)[2] is True
        m = servicio.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == pedido_ev["id"], m
        pedido = descifrar_de(servicio, cliente, m[2]["content"])
        assert pedido["method"] == "pay_invoice"
        assert pedido["params"]["amount"] == 5000
        print(f"  pay_invoice descifrado por el servicio: {pedido}")

        marcador = crear_evento(cliente.claves, "marcador", kind=1,
                                creado=ahora + 3)
        assert cliente.publicar(marcador)[2] is True
        assert espia.ws.recibir()[2]["id"] == marcador["id"]
        assert curioso.ws.recibir()[2]["id"] == marcador["id"]
        print("  espía y curioso solo vieron la nota marcador")

        # Respuesta 23195 con e al pedido.
        respuesta_ev = crear_evento(
            servicio.claves,
            cifrar_para(servicio, cliente, {
                "result_type": "pay_invoice", "error": None,
                "result": {"preimage": "0123456789abcdef",
                           "fees_paid": 12}}),
            kind=23195, creado=ahora + 4,
            tags=[["p", cliente.claves.publica],
                  ["e", pedido_ev["id"]]])
        assert servicio.publicar(respuesta_ev)[2] is True
        m = cliente.ws.recibir()
        assert m[2]["id"] == respuesta_ev["id"], m
        respuesta = descifrar_de(cliente, servicio, m[2]["content"])
        assert respuesta["result"]["fees_paid"] == 12
        print(f"  respuesta descifrada por el cliente: {respuesta}")

        # Legacy sin tag encryption = forma NIP-04.
        legacy = crear_evento(
            cliente.claves, payload_nip04, kind=23194,
            creado=ahora + 5, tags=[["p", servicio.claves.publica]])
        assert cliente.publicar(legacy)[2] is True
        assert servicio.ws.recibir()[2]["id"] == legacy["id"]

        # Notificación 23197 NIP-44.
        notif = crear_evento(
            servicio.claves,
            cifrar_para(servicio, cliente, {
                "notification_type": "payment_received",
                "notification": {"amount": 5000}}),
            kind=23197, creado=ahora + 6,
            tags=[["p", cliente.claves.publica]])
        assert servicio.publicar(notif)[2] is True
        m = cliente.ws.recibir()
        assert m[2]["id"] == notif["id"], m
        assert descifrar_de(cliente, servicio,
                            m[2]["content"])["notification_type"] \
            == "payment_received"

        # Efímeros: nada privado guardado.
        evs, _ = servicio.pedir({"kinds": [23194, 23195, 23197],
                                 "authors": [cliente.claves.publica,
                                             servicio.claves.publica]})
        assert evs == [], evs
        servicio.ws.enviar(["COUNT", "c1", {"kinds": [23194],
                            "authors": [cliente.claves.publica,
                                        servicio.claves.publica]}])
        m = servicio.ws.recibir()
        assert m[0] == "COUNT" and m[2]["count"] == 0, m
        print("  REQ posterior vacío y COUNT 0: efímeros no guardados")

        payload44 = cifrar_para(cliente, servicio,
                                {"method": "get_balance", "params": {}})
        invalidos = [
            ("info esquema desconocido", servicio, 13194,
             "pay_invoice", [["encryption", "nip44"]]),
            ("pedido texto plano", cliente, 23194,
             '{"method":"pay_invoice","params":{}}',
             [["encryption", "nip44_v2"],
              ["p", servicio.claves.publica]]),
            ("pedido nip44 con payload nip04", cliente, 23194,
             payload_nip04,
             [["encryption", "nip44_v2"],
              ["p", servicio.claves.publica]]),
            ("pedido sin p", cliente, 23194, payload44,
             [["encryption", "nip44_v2"]]),
            ("respuesta sin e", servicio, 23195, payload44,
             [["encryption", "nip44_v2"],
              ["p", cliente.claves.publica]]),
        ]
        for i, (nombre, autor, kind, content, tags) in \
                enumerate(invalidos):
            ev = crear_evento(autor.claves, content, kind=kind,
                              creado=ahora + 10 + i, tags=tags)
            ok = autor.publicar(ev)
            assert ok[2] is False and "NIP-47" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        # El próximo pedido del servicio es este válido.
        valido = crear_evento(
            cliente.claves, payload44, kind=23194, creado=ahora + 40,
            tags=[["encryption", "nip44_v2"],
                  ["p", servicio.claves.publica]])
        assert cliente.publicar(valido)[2] is True
        assert servicio.ws.recibir()[2]["id"] == valido["id"]

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 47 in nips and 65 in nips and 66 in nips

        for c in (cliente, servicio, espia, curioso):
            c.cerrar()
        print("NIP-47 banco Python (Wallet Connect): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
