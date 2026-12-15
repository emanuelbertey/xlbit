"""Banco Python NIP-15 contra el relay Dart.

Mercado: puesto 30017 en vivo, producto 30018 (filtro #t),
vidriera 30019, subasta 30020, oferta 1021 de otro usuario
y confirmación 1022; edición del producto reemplaza.
Rechazos sin guardar: d != id, puesto sin zonas, precio
negativo, quantity fraccionaria, merchant no hex64,
subasta sin starting_bid, oferta monto no entero,
confirmación status inventado. NIP-11 declara 15 (con 65/66 declarados).

Uso: python3 banco/nip15.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        comerciante, cliente, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())
        kinds = [30017, 30018, 30019, 30020, 1021, 1022]
        lector.ws.enviar(["REQ", "vivo", {"kinds": kinds}])
        assert lector.ws.recibir()[0] == "EOSE"

        def en_vivo(autor, ev):
            assert autor.publicar(ev)[2] is True, ev
            m = lector.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            return ev

        puesto = en_vivo(comerciante, crear_evento(
            comerciante.claves,
            json.dumps({"id": "puesto-mate", "name": "Mates del sur",
                        "currency": "UYU",
                        "shipping": [{"id": "uy", "cost": 150,
                                      "regions": ["Montevideo"]}]}),
            kind=30017, creado=ahora, tags=[["d", "puesto-mate"]]))
        print("  puesto 30017 en vivo")

        def producto(precio, creado):
            return crear_evento(
                comerciante.claves,
                json.dumps({"id": "mate-1", "stall_id": "puesto-mate",
                            "name": "Mate", "currency": "UYU",
                            "price": precio, "quantity": None}),
                kind=30018, creado=creado,
                tags=[["d", "mate-1"], ["t", "mate"]])

        en_vivo(comerciante, producto(900, ahora + 1))
        vidriera = en_vivo(comerciante, crear_evento(
            comerciante.claves,
            json.dumps({"name": "Mercado",
                        "merchants": [comerciante.claves.publica]}),
            kind=30019, creado=ahora + 2, tags=[["d", "mercado-1"]]))
        subasta = en_vivo(comerciante, crear_evento(
            comerciante.claves,
            json.dumps({"id": "mate-unico", "stall_id": "puesto-mate",
                        "name": "Mate único", "starting_bid": 10000,
                        "duration": 86400}),
            kind=30020, creado=ahora + 3, tags=[["d", "mate-unico"]]))
        oferta = en_vivo(cliente, crear_evento(
            cliente.claves, "12000", kind=1021, creado=ahora + 4,
            tags=[["e", subasta["id"]]]))
        confirmacion = en_vivo(comerciante, crear_evento(
            comerciante.claves, json.dumps({"status": "winner"}),
            kind=1022, creado=ahora + 5,
            tags=[["e", oferta["id"]], ["e", subasta["id"]]]))
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  producto/vidriera/subasta/oferta/confirmación en vivo")

        producto_v2 = producto(950, ahora + 6)
        assert comerciante.publicar(producto_v2)[2] is True
        evs, _ = lector.pedir({"kinds": [30018], "#t": ["mate"]})
        assert [e["id"] for e in evs] == [producto_v2["id"]], evs
        print("  edición reemplaza, filtro #t")

        invalidos = [
            ("d distinto del id", 30017,
             {"id": "otro", "name": "X", "currency": "UYU",
              "shipping": [{"id": "uy", "cost": 1, "regions": ["UY"]}]},
             [["d", "puesto-x"]]),
            ("puesto sin zonas", 30017,
             {"id": "p2", "name": "X", "currency": "UYU", "shipping": []},
             [["d", "p2"]]),
            ("precio negativo", 30018,
             {"id": "x2", "stall_id": "puesto-mate", "name": "X",
              "currency": "UYU", "price": -5},
             [["d", "x2"]]),
            ("quantity fraccionaria", 30018,
             {"id": "x3", "stall_id": "puesto-mate", "name": "X",
              "currency": "UYU", "price": 1, "quantity": 1.5},
             [["d", "x3"]]),
            ("merchant no hex64", 30019,
             {"merchants": ["no-es-pubkey"]}, [["d", "mercado-x"]]),
            ("subasta sin starting_bid", 30020,
             {"id": "s1", "stall_id": "puesto-mate", "name": "X"},
             [["d", "s1"]]),
            ("oferta monto no entero", 1021, "12.5",
             [["e", subasta["id"]]]),
            ("status inventado", 1022, {"status": "masomenos"},
             [["e", oferta["id"]], ["e", subasta["id"]]]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidos):
            if not isinstance(content, str):
                content = json.dumps(content)
            ev = crear_evento(comerciante.claves, content, kind=kind,
                              creado=ahora + 10 + i, tags=tags)
            ok = comerciante.publicar(ev)
            assert ok[2] is False and "NIP-15" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": kinds})
        assert {e["id"] for e in evs} == {
            puesto["id"], producto_v2["id"], vidriera["id"],
            subasta["id"], oferta["id"], confirmacion["id"]}, evs
        print("  guardadas solo las válidas")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 15 in info["supported_nips"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        comerciante.cerrar(); cliente.cerrar(); lector.cerrar()
        print("NIP-15 banco Python (mercado): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
