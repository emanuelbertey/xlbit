"""Banco Python NIP-90 contra el relay Dart.

Data Vending Machines: pedido 5001 (i url/text, output,
param, bid, relays, p proveedor), feedback 7000 processing
y payment-required con amount+bolt11, resultado 6001 =
pedido+1000 con request firmado coherente, pedido
encadenado i job y pedido/resultado cifrados sin i en
claro, en vivo y por REQ #e/#p. Rechazos sin guardar: i sin
tipo o tipo malo, output no MIME, bid decimal, relays no
ws, content sin cifrar, cifrado con i en claro, resultado
sin e, request kind que no es +1000, amount cero, feedback
status desconocido y payment-required sin amount. NIP-11
declara 90 (con 65/66 declarados).

Uso: python3 banco/nip90.py
"""
import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

PAYLOAD = (base64.b64encode(bytes([7]) * 32).decode() + "?iv=" +
           base64.b64encode(bytes([3]) * 16).decode())


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())
        kinds = [5001, 5002, 5003, 6001, 6003, 7000]

        lector.ws.enviar(["REQ", "vivo", {"kinds": kinds}])
        assert lector.ws.recibir()[0] == "EOSE"

        validos = []

        def publica(cliente, ev, nombre):
            ok = cliente.publicar(ev)
            assert ok[2] is True, (nombre, ok)
            m = lector.ws.recibir()
            assert m[2]["id"] == ev["id"], (nombre, m)
            validos.append(ev["id"])
            print(f"  en vivo {nombre}")

        pedido = crear_evento(ana.claves, "", kind=5001, creado=ahora, tags=[
            ["i", "https://example.com/articulo", "url"],
            ["i", "resumilo en una línea", "text", "", "instruccion"],
            ["output", "text/plain"],
            ["param", "lang", "es"],
            ["bid", "21000"],
            ["relays", "wss://relay.example.com", url],
            ["p", beto.claves.publica],
            ["t", "bitcoin"],
        ])
        publica(ana, pedido, "pedido 5001 completo")

        publica(beto, crear_evento(beto.claves, "", kind=7000,
                creado=ahora + 1, tags=[
                    ["status", "processing"],
                    ["e", pedido["id"], url],
                    ["p", ana.claves.publica]]), "feedback processing")
        publica(beto, crear_evento(beto.claves, "", kind=7000,
                creado=ahora + 2, tags=[
                    ["status", "payment-required", "pagá para seguir"],
                    ["amount", "10000", "lnbc100n1p0exampleinvoice"],
                    ["e", pedido["id"]],
                    ["p", ana.claves.publica]]),
                "feedback payment-required")

        resultado = crear_evento(
            beto.claves, "Resumen en una línea.", kind=6001,
            creado=ahora + 3, tags=[
                ["request", json.dumps(pedido)],
                ["e", pedido["id"], url],
                ["i", "https://example.com/articulo", "url"],
                ["p", ana.claves.publica],
                ["amount", "10000"]])
        publica(beto, resultado, "resultado 6001 con request")

        publica(ana, crear_evento(ana.claves, "", kind=5002,
                creado=ahora + 4, tags=[
                    ["i", resultado["id"], "job", url],
                    ["param", "target-lang", "en"]]),
                "pedido 5002 encadenado job")

        cifrado = crear_evento(ana.claves, PAYLOAD, kind=5003,
                               creado=ahora + 5, tags=[
                                   ["p", beto.claves.publica],
                                   ["encrypted"]])
        publica(ana, cifrado, "pedido 5003 cifrado")
        publica(beto, crear_evento(beto.claves, PAYLOAD, kind=6003,
                creado=ahora + 6, tags=[
                    ["e", cifrado["id"]],
                    ["p", ana.claves.publica],
                    ["encrypted"]]), "resultado 6003 cifrado")
        lector.ws.enviar(["CLOSE", "vivo"])

        evs, _ = lector.pedir({"kinds": kinds})
        assert {e["id"] for e in evs} == set(validos), evs
        evs, _ = lector.pedir({"#e": [pedido["id"]]})
        assert len(evs) == 3 and {e["kind"] for e in evs} == {6001, 7000}, evs
        evs, _ = lector.pedir({"#p": [beto.claves.publica]})
        assert {e["kind"] for e in evs} == {5001, 5003}, evs
        print(f"  REQ DVM: {len(validos)}; #e pedido 3; #p proveedor 2")

        e_pedido = ["e", pedido["id"]]
        p_ana = ["p", ana.claves.publica]
        invalidos = [
            ("i sin tipo", 5001, "", [["i", "hola"]]),
            ("i tipo desconocido", 5001, "", [["i", "hola", "archivo"]]),
            ("output no MIME", 5001, "", [["output", "texto"]]),
            ("bid decimal", 5001, "", [["bid", "10.5"]]),
            ("relays no ws", 5001, "",
             [["relays", "https://relay.example.com"]]),
            ("content sin cifrar", 5001, "resumí esto", []),
            ("cifrado con i en claro", 5001, PAYLOAD, [
                ["p", beto.claves.publica], ["encrypted"],
                ["i", "secreto", "text"]]),
            ("resultado sin e", 6001, "ok", [p_ana]),
            ("request kind no es +1000", 6002, "ok", [
                ["request", json.dumps(pedido)], e_pedido, p_ana]),
            ("amount cero", 6001, "ok",
             [e_pedido, p_ana, ["amount", "0"]]),
            ("feedback status desconocido", 7000, "", [
                ["status", "casi"], e_pedido, p_ana]),
            ("payment-required sin amount", 7000, "", [
                ["status", "payment-required"], e_pedido, p_ana]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(beto.claves, content, kind=kind,
                              creado=ahora + 100 + i, tags=tags)
            ok = beto.publicar(ev)
            assert ok[2] is False and "NIP-90" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": kinds + [6002]})
        assert {e["id"] for e in evs} == set(validos), evs
        print(f"  guardados solo los {len(validos)} válidos")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 90 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-90 banco Python (DVM): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
