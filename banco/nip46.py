"""Banco Python NIP-46 contra el relay Dart.

Firma remota kind 24133: el cliente (clave descartable) manda
connect y sign_event cifrados NIP-44 de verdad al firmante, que
descifra, firma la nota pedida y responde cifrado; el cliente
descifra la nota firmada. El relay solo rutea al destinatario
autenticado (NIP-42): un espía autenticado como tercero y un
curioso con suscripción amplia sin autenticar no reciben el
24133 (se prueba con una nota marcador que llega después), y
pedir 24133 sin auth es auth-required. Efímero: REQ posterior
vacío y COUNT 0. Rechazos sin difundir: content en texto plano,
sin p, dos p, p al propio autor y tag e que filtra. NIP-11
declara 46 (con 65/66 declarados).

Uso: python3 banco/nip46.py
"""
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
        cliente, firmante, espia, curioso = (Cliente(url)
                                             for _ in range(4))
        ahora = int(time.time())

        def cifrar_para(de, para, pedido):
            conv = clave_conversacion(de.claves.d, para.claves.publica)
            return cifrar(conv, json.dumps(pedido))

        def descifrar_de(yo, otro, payload):
            conv = clave_conversacion(yo.claves.d, otro.claves.publica)
            return json.loads(descifrar(conv, payload))

        # Pedir 24133 sin autenticar: AUTH + CLOSED auth-required.
        curioso.ws.enviar(["REQ", "sin-auth", {"kinds": [24133]}])
        m = curioso.ws.recibir()
        assert curioso.ws.desafio, "sin desafío AUTH"
        assert m[0] == "CLOSED" and "auth-required" in m[2], m
        print(f"  REQ 24133 sin auth -> {m}")

        # Curioso amplio sin auth y espía autenticado como tercero:
        # ninguno es destinatario, ninguno recibe el 24133.
        curioso.ws.enviar(["REQ", "amplio",
                           {"authors": [cliente.claves.publica,
                                        firmante.claves.publica]}])
        assert curioso.ws.recibir()[0] == "EOSE"
        espia.desafiar()
        espia.autenticar()
        espia.ws.enviar(["REQ", "espia", {"kinds": [24133, 1],
                         "authors": [cliente.claves.publica,
                                     firmante.claves.publica]}])
        assert espia.ws.recibir()[0] == "EOSE"

        for quien, sub in ((firmante, "firmante"),
                           (cliente, "cliente")):
            quien.desafiar()
            quien.autenticar()
            quien.ws.enviar(["REQ", sub, {
                "kinds": [24133], "#p": [quien.claves.publica]}])
            assert quien.ws.recibir()[0] == "EOSE"

        # connect cliente -> firmante.
        connect = crear_evento(
            cliente.claves,
            cifrar_para(cliente, firmante, {
                "id": "req-1", "method": "connect",
                "params": [firmante.claves.publica, "secreto-1",
                           "sign_event:1"]}),
            kind=24133, creado=ahora,
            tags=[["p", firmante.claves.publica]])
        assert cliente.publicar(connect)[2] is True
        m = firmante.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == connect["id"], m
        pedido = descifrar_de(firmante, cliente, m[2]["content"])
        assert pedido["method"] == "connect" and pedido["id"] == "req-1"
        print(f"  connect descifrado por el firmante: {pedido}")

        # Nota marcador: si el 24133 se filtró, llegaría antes.
        marcador = crear_evento(cliente.claves, "marcador", kind=1,
                                creado=ahora + 1)
        assert cliente.publicar(marcador)[2] is True
        assert espia.ws.recibir()[2]["id"] == marcador["id"]
        assert curioso.ws.recibir()[2]["id"] == marcador["id"]
        print("  espía y curioso solo vieron la nota marcador")

        # ack firmante -> cliente.
        ack = crear_evento(
            firmante.claves,
            cifrar_para(firmante, cliente,
                        {"id": "req-1", "result": "ack"}),
            kind=24133, creado=ahora + 2,
            tags=[["p", cliente.claves.publica]])
        assert firmante.publicar(ack)[2] is True
        m = cliente.ws.recibir()
        assert m[2]["id"] == ack["id"], m
        assert descifrar_de(cliente, firmante, m[2]["content"]) == {
            "id": "req-1", "result": "ack"}

        # sign_event: el firmante firma lo pedido y lo devuelve.
        borrador = {"kind": 1, "content": "firmado por el bunker",
                    "tags": [], "created_at": ahora + 3}
        sign_event = crear_evento(
            cliente.claves,
            cifrar_para(cliente, firmante, {
                "id": "req-2", "method": "sign_event",
                "params": [json.dumps(borrador)]}),
            kind=24133, creado=ahora + 3,
            tags=[["p", firmante.claves.publica,
                   "wss://relay.example.com"]])
        assert cliente.publicar(sign_event)[2] is True
        m = firmante.ws.recibir()
        assert m[2]["id"] == sign_event["id"], m
        pedido2 = descifrar_de(firmante, cliente, m[2]["content"])
        a_firmar = json.loads(pedido2["params"][0])
        firmada = crear_evento(firmante.claves, a_firmar["content"],
                               kind=a_firmar["kind"],
                               creado=a_firmar["created_at"],
                               tags=a_firmar["tags"])
        respuesta = crear_evento(
            firmante.claves,
            cifrar_para(firmante, cliente,
                        {"id": "req-2",
                         "result": json.dumps(firmada)}),
            kind=24133, creado=ahora + 4,
            tags=[["p", cliente.claves.publica]])
        assert firmante.publicar(respuesta)[2] is True
        m = cliente.ws.recibir()
        resultado = descifrar_de(cliente, firmante, m[2]["content"])
        recibida = json.loads(resultado["result"])
        assert recibida["id"] == firmada["id"], recibida
        assert recibida["pubkey"] == firmante.claves.publica
        print(f"  sign_event ida y vuelta, nota firmada {firmada['id']}")

        # Efímero: nada guardado.
        evs, _ = firmante.pedir({"kinds": [24133],
                                 "authors": [cliente.claves.publica,
                                             firmante.claves.publica]})
        assert evs == [], evs
        firmante.ws.enviar(["COUNT", "c1", {"kinds": [24133],
                            "authors": [cliente.claves.publica,
                                        firmante.claves.publica]}])
        m = firmante.ws.recibir()
        assert m[0] == "COUNT" and m[2]["count"] == 0, m
        print("  REQ posterior vacío y COUNT 0: efímero no guardado")

        payload = cifrar_para(cliente, firmante,
                              {"id": "x", "method": "ping",
                               "params": []})
        invalidos = [
            ("content en texto plano",
             '{"id":"x","method":"ping","params":[]}',
             [["p", firmante.claves.publica]]),
            ("sin tag p", payload, []),
            ("dos tag p", payload,
             [["p", firmante.claves.publica],
              ["p", espia.claves.publica]]),
            ("p al propio autor", payload,
             [["p", cliente.claves.publica]]),
            ("tag e que filtra", payload,
             [["p", firmante.claves.publica], ["e", marcador["id"]]]),
        ]
        for i, (nombre, content, tags) in enumerate(invalidos):
            ev = crear_evento(cliente.claves, content, kind=24133,
                              creado=ahora + 10 + i, tags=tags)
            ok = cliente.publicar(ev)
            assert ok[2] is False and "NIP-46" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        # El próximo 24133 del firmante es este ping válido.
        ping = crear_evento(cliente.claves, payload, kind=24133,
                            creado=ahora + 30,
                            tags=[["p", firmante.claves.publica]])
        assert cliente.publicar(ping)[2] is True
        assert firmante.ws.recibir()[2]["id"] == ping["id"]

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 46 in nips and 65 in nips and 66 in nips

        for c in (cliente, firmante, espia, curioso):
            c.cerrar()
        print("NIP-46 banco Python (firma remota): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
