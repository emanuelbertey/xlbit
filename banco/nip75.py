"""Banco Python NIP-75 objetivos de zap contra el relay Dart.

Ana publica un kind 9041 completo del ejemplo de la spec
(relays, amount, closed_at, image, summary, r, a a un
artículo, beneficiarios en tags zap NIP-57; llega en vivo),
Beto uno mínimo y un artículo 30023 que lo enlaza con tag
goal; se consulta por kind/autor. Rechazos: sin descripción,
amount cero/decimal, sin relays, relays http/repetido,
closed_at roto, image rota, r roto, a no direccionable y
goal roto en artículo. NIP-11 declara 75 (con 65/66 declarados).

Uso: python3 banco/nip75.py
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

        autores = [ana.claves.publica, beto.claves.publica]
        lector.ws.enviar(["REQ", "objetivos",
                          {"kinds": [9041], "authors": autores}])
        assert lector.ws.recibir()[0] == "EOSE"

        completo = crear_evento(
            ana.claves, "Gastos de viaje a Nostrasia", kind=9041,
            creado=ahora,
            tags=[["relays", "wss://alicerelay.example.com",
                   "wss://bobrelay.example.com"],
                  ["amount", "210000"],
                  ["closed_at", str(ahora + 86400)],
                  ["image", "https://example.com/viaje.jpg"],
                  ["summary", "Pasaje y estadía"],
                  ["r", "https://example.com/campana"],
                  ["a", f"30023:{ana.claves.publica}:viaje",
                   "wss://relay.example.com"],
                  ["zap", ana.claves.publica,
                   "wss://alicerelay.example.com", "2"],
                  ["zap", beto.claves.publica,
                   "wss://bobrelay.example.com", "1"]])
        assert ana.publicar(completo)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == completo["id"], vivo
        print(f"  en vivo objetivo 9041: {vivo[2]['content']}")
        lector.ws.enviar(["CLOSE", "objetivos"])

        minimo = crear_evento(
            beto.claves, "Meta mínima", kind=9041, creado=ahora + 10,
            tags=[["relays", "wss://relay.example.com"],
                  ["amount", "1000"]])
        assert beto.publicar(minimo)[2] is True

        articulo = crear_evento(
            ana.claves, "# Viaje\n\nAyudanos a llegar.", kind=30023,
            creado=ahora + 20,
            tags=[["d", "viaje"], ["title", "Viaje"],
                  ["goal", completo["id"],
                   "wss://alicerelay.example.com"]])
        assert ana.publicar(articulo)[2] is True

        for filtro, esperado in (
                ({"kinds": [9041], "authors": autores},
                 {completo["id"], minimo["id"]}),
                ({"kinds": [9041], "authors": [ana.claves.publica]},
                 {completo["id"]}),
                ({"kinds": [30023], "authors": autores},
                 {articulo["id"]})):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  filtros kind/autor y artículo con goal: OK")

        base = [["relays", "wss://relay.example.com"],
                ["amount", "210000"]]
        invalidos = [
            ("sin descripción", "", 9041, base),
            ("amount cero", "meta", 9041,
             [base[0], ["amount", "0"]]),
            ("amount decimal", "meta", 9041,
             [base[0], ["amount", "2.5"]]),
            ("sin relays", "meta", 9041, [base[1]]),
            ("relays http", "meta", 9041,
             [["relays", "https://relay.example.com"], base[1]]),
            ("relays repetido", "meta", 9041,
             [["relays", "wss://relay.example.com",
               "wss://relay.example.com"], base[1]]),
            ("closed_at roto", "meta", 9041,
             base + [["closed_at", "mañana"]]),
            ("image rota", "meta", 9041,
             base + [["image", "ftp://example.com/x.jpg"]]),
            ("r roto", "meta", 9041, base + [["r", "no-es-url"]]),
            ("a no direccionable", "meta", 9041,
             base + [["a", f"1:{ana.claves.publica}:x"]]),
            ("goal roto en artículo", "texto", 30023,
             [["d", "roto"], ["title", "Roto"], ["goal", "xyz"]]),
        ]
        for i, (nombre, content, kind, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=kind,
                              tags=tags, creado=ahora + 100 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-75" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [9041], "authors": autores})
        assert {e["id"] for e in evs} == {
            completo["id"], minimo["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 75 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-75 banco Python (objetivos de zap): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
