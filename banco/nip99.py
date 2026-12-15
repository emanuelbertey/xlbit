"""Banco Python NIP-99 clasificados contra el relay Dart.

Ana publica un kind 30402 completo del ejemplo de la spec
(d, title, summary, published_at, t, image con dimensión,
location, price USD, status active, g, referencias e/a;
llega en vivo), lo edita a sold con el mismo d y reemplaza;
Beto publica uno mínimo con price recurrente en btc y un
borrador 30403 incompleto; se consulta por #d/#t/#g.
Rechazos: sin descripción/title/d, published_at futuro,
price monto/moneda/frecuencia rotos, status roto, image
rota, g roto, a roto. NIP-11 declara 99 (con 65/66 declarados).

Uso: python3 banco/nip99.py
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
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "avisos", {"kinds": [30402]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def tags_ana(status):
            return [
                ["d", "bici-rodado-29"],
                ["title", "Bicicleta rodado 29"],
                ["summary", "Poco uso, service al día"],
                ["published_at", str(ahora - 3600)],
                ["t", "bicicletas"],
                ["image", "https://example.com/bici.jpg", "256x256"],
                ["location", "Montevideo"],
                ["price", "100", "USD"],
                ["status", status],
                ["g", "6gydj"],
                ["e", "b" * 64, "wss://relay.example.com"],
                ["a", f"30023:{beto.claves.publica}:guia-bicis",
                 "wss://relay.example.com"],
            ]

        completo = crear_evento(
            ana.claves, "Vendo **bicicleta** rodado 29, poco uso.",
            kind=30402, tags=tags_ana("active"), creado=ahora)
        assert ana.publicar(completo)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == completo["id"], vivo
        print(f"  en vivo clasificado 30402: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "avisos"])

        vendido = crear_evento(
            ana.claves, "Vendo **bicicleta** rodado 29. VENDIDA.",
            kind=30402, tags=tags_ana("sold"), creado=ahora + 10)
        assert ana.publicar(vendido)[2] is True

        alquiler = crear_evento(
            beto.claves, "Alquilo cuarto cerca de la rambla.",
            kind=30402, creado=ahora + 20,
            tags=[["d", "cuarto-rambla"],
                  ["title", "Cuarto en alquiler"],
                  ["price", "0.005", "btc", "month"],
                  ["t", "alquileres"]])
        assert beto.publicar(alquiler)[2] is True
        borrador = crear_evento(
            beto.claves, "", kind=30403, creado=ahora + 21,
            tags=[["d", "aviso-en-preparacion"]])
        assert beto.publicar(borrador)[2] is True

        for filtro, esperado in (
                ({"kinds": [30402], "#d": ["bici-rodado-29"]},
                 {vendido["id"]}),
                ({"kinds": [30402], "#t": ["bicicletas"]},
                 {vendido["id"]}),
                ({"kinds": [30402], "#g": ["6gydj"]},
                 {vendido["id"]}),
                ({"kinds": [30403]}, {borrador["id"]})):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  filtros #d/#t/#g y borrador 30403: OK")

        base = [["d", "aviso-roto"], ["title", "Aviso"],
                ["price", "50", "USD"]]
        invalidos = [
            ("sin descripción", "", base),
            ("sin title", "texto", [base[0], base[2]]),
            ("sin d", "texto", base[1:]),
            ("published_at futuro", "texto",
             base + [["published_at", str(ahora + 99999)]]),
            ("price monto no numérico", "texto",
             base[:2] + [["price", "cincuenta", "USD"]]),
            ("price moneda rota", "texto",
             base[:2] + [["price", "50", "US"]]),
            ("price frecuencia con espacios", "texto",
             base[:2] + [["price", "50", "USD", "por mes"]]),
            ("status roto", "texto", base + [["status", "pending"]]),
            ("image rota", "texto",
             base + [["image", "ftp://example.com/x.jpg"]]),
            ("g roto", "texto", base + [["g", "6GYDJ!"]]),
            ("a roto", "texto", base + [["a", "sin-coordenada"]]),
        ]
        for i, (nombre, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=30402,
                              tags=tags, creado=ahora + 100 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-99" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [30402]})
        assert {e["id"] for e in evs} == {
            vendido["id"], alquiler["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 99 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-99 banco Python (clasificados): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
