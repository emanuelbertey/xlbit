"""Banco Python NIP-65 contra el relay Dart.

Lista de relays 10002 de la spec en vivo (r sin marcador,
write y read), edición que reemplaza, otro autor convive,
se sirve por autor y #r. Rechazos sin guardar: sin r, r no
ws(s), marcador desconocido, relay repetido con barra
final, content no vacío. NIP-11 declara 65 y 66; la
publicación propia del relay sigue apagada por defecto
(auto_push=false, probado en test/publicacion_relay_test).

Uso: python3 banco/nip65.py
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
        alice, otro, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())
        lector.ws.enviar(["REQ", "vivo", {"kinds": [10002]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def lista(cliente, tags, ts=0, content=""):
            return crear_evento(cliente.claves, content, kind=10002,
                                creado=ahora + ts, tags=tags)

        valida = lista(alice, [
            ["r", "wss://alicerelay.ejemplo.com"],
            ["r", "wss://expensive.ejemplo.com", "write"],
            ["r", "wss://nostr.ejemplo.com", "read"],
        ])
        assert alice.publicar(valida)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == valida["id"], m
        print("  lista 10002 en vivo")

        v2 = lista(alice, [["r", "wss://nuevo.ejemplo.com"]], ts=10)
        assert alice.publicar(v2)[2] is True
        assert lector.ws.recibir()[2]["id"] == v2["id"]
        de_otro = lista(otro, [["r", "wss://nuevo.ejemplo.com", "read"]],
                        ts=11)
        assert otro.publicar(de_otro)[2] is True
        assert lector.ws.recibir()[2]["id"] == de_otro["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  edición reemplaza, otro autor convive")

        evs, _ = lector.pedir({"kinds": [10002],
                               "authors": [alice.claves.publica]})
        assert [e["id"] for e in evs] == [v2["id"]], evs
        evs, _ = lector.pedir({"#r": ["wss://nuevo.ejemplo.com"]})
        assert {e["id"] for e in evs} == {v2["id"], de_otro["id"]}, evs

        invalidos = [
            ("sin r", [], ""),
            ("r no ws", [["r", "https://ejemplo.com"]], ""),
            ("marcador", [["r", "wss://ejemplo.com", "ambos"]], ""),
            ("repetido", [["r", "wss://ejemplo.com"],
                          ["r", "wss://ejemplo.com/", "read"]], ""),
            ("content", [["r", "wss://ejemplo.com"]], "hola"),
        ]
        for i, (nombre, tags, content) in enumerate(invalidos):
            ok = alice.publicar(lista(alice, tags, ts=20 + i,
                                      content=content))
            assert ok[2] is False and "NIP-65" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [10002],
                               "authors": [alice.claves.publica]})
        assert [e["id"] for e in evs] == [v2["id"]], evs
        info = info11(url)
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]
        print("  NIP-11 declara 65 y 66")
        for c in (alice, otro, lector):
            c.cerrar()
        print("NIP-65 banco Python (lista de relays): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
