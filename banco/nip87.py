"""Banco Python NIP-87 descubrimiento de mints ecash contra el
relay Dart.

Un mint Cashu publica su anuncio 38172 (d = pubkey del mint,
u https, nuts, n mainnet, metadata JSON) y una federación su
38173 (dos invitaciones fed11, modules, n signet); Ana
recomienda el Cashu y Beto el Fedimint con 38000 (k + d + u/a
con marca). Llega en vivo y se consulta por #k, #d y #u.
Anuncio y recomendación se reemplazan por autor+kind+d.
Rechazos: anuncio sin d/sin u, u de la otra forma, marca
cruzada, u repetido, nuts con espacios/repetido, modules en
Cashu, red desconocida, content no JSON, recomendación sin
k, a de otro d/hint http. NIP-11 declara 87 (con 65/66 declarados).

Uso: python3 banco/nip87.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

D_CASHU = "02" + "ab" * 32
D_FED = "cd" * 32
URL_CASHU = "https://cashu.example.com"


def main():
    proc, url = arrancar_relay()
    try:
        mint, fed, ana, beto, lector = (Cliente(url) for _ in range(5))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "mints",
                          {"kinds": [38000, 38172, 38173]}])
        assert lector.ws.recibir()[0] == "EOSE"

        anuncio = crear_evento(
            mint.claves, json.dumps({"name": "Mint de ejemplo"}),
            kind=38172, creado=ahora,
            tags=[["d", D_CASHU], ["u", URL_CASHU],
                  ["nuts", "1,2,3,4,5,6,7"], ["n", "mainnet"]])
        assert mint.publicar(anuncio)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == anuncio["id"], vivo
        print("  en vivo anuncio Cashu 38172: OK")
        lector.ws.enviar(["CLOSE", "mints"])

        anuncio_fed = crear_evento(
            fed.claves, "", kind=38173, creado=ahora + 10,
            tags=[["d", D_FED], ["u", "fed11abc123"],
                  ["u", "fed11xyz789"],
                  ["modules", "lightning,wallet,mint"],
                  ["n", "signet"], ["alt", "Federación de ejemplo"]])
        assert fed.publicar(anuncio_fed)[2] is True

        rec_ana = crear_evento(
            ana.claves, "Confío en este mint", kind=38000,
            creado=ahora + 20,
            tags=[["k", "38172"], ["d", D_CASHU],
                  ["u", URL_CASHU, "cashu"],
                  ["a", f"38172:{mint.claves.publica}:{D_CASHU}",
                   "wss://relay.example.com", "cashu"]])
        assert ana.publicar(rec_ana)[2] is True
        rec_beto = crear_evento(
            beto.claves, "", kind=38000, creado=ahora + 30,
            tags=[["k", "38173"], ["d", D_FED],
                  ["u", "fed11abc123", "fedimint"],
                  ["a", f"38173:{fed.claves.publica}:{D_FED}"]])
        assert beto.publicar(rec_beto)[2] is True

        for filtro, esperado in (
                ({"kinds": [38000], "#k": ["38173"]}, {rec_beto["id"]}),
                ({"#d": [D_CASHU]}, {anuncio["id"], rec_ana["id"]}),
                ({"#u": [URL_CASHU]}, {anuncio["id"], rec_ana["id"]})):
            evs, _ = lector.pedir(filtro)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  filtros #k, #d y #u: OK")

        anuncio2 = crear_evento(
            mint.claves, "", kind=38172, creado=ahora + 40,
            tags=[["d", D_CASHU], ["u", URL_CASHU],
                  ["nuts", "1,2,3,4,5,6,7,8,9,10,11,12"],
                  ["n", "mainnet"]])
        assert mint.publicar(anuncio2)[2] is True
        rec_ana2 = crear_evento(
            ana.claves, "Sigue andando bien", kind=38000,
            creado=ahora + 50,
            tags=[["k", "38172"], ["d", D_CASHU],
                  ["a", f"38172:{mint.claves.publica}:{D_CASHU}"]])
        assert ana.publicar(rec_ana2)[2] is True
        evs, _ = lector.pedir({"#d": [D_CASHU]})
        assert {e["id"] for e in evs} == {anuncio2["id"], rec_ana2["id"]}, evs
        print("  reemplazo por autor+kind+d: OK")

        invalidos = [
            ("anuncio sin d", mint, 38172, "", [["u", URL_CASHU]]),
            ("anuncio sin u", mint, 38172, "",
             [["d", D_CASHU], ["nuts", "1,2"]]),
            ("u Cashu es fed11", mint, 38172, "",
             [["d", D_CASHU], ["u", "fed11abc123"]]),
            ("u Fedimint es https", fed, 38173, "",
             [["d", D_FED], ["u", "https://fed.example.com"]]),
            ("marca cruzada", mint, 38172, "",
             [["d", D_CASHU], ["u", URL_CASHU, "fedimint"]]),
            ("u repetido", fed, 38173, "",
             [["d", D_FED], ["u", "fed11abc123"], ["u", "fed11abc123"]]),
            ("nuts con espacios", mint, 38172, "",
             [["d", D_CASHU], ["u", URL_CASHU], ["nuts", "1, 2, 3"]]),
            ("nuts repetido", mint, 38172, "",
             [["d", D_CASHU], ["u", URL_CASHU], ["nuts", "1,2,2"]]),
            ("modules en Cashu", mint, 38172, "",
             [["d", D_CASHU], ["u", URL_CASHU], ["modules", "mint"]]),
            ("red desconocida", mint, 38172, "",
             [["d", D_CASHU], ["u", URL_CASHU], ["n", "bitcoin"]]),
            ("content no JSON", mint, 38172, "Mint de ejemplo",
             [["d", D_CASHU], ["u", URL_CASHU]]),
            ("recomendación sin k", ana, 38000, "",
             [["d", D_CASHU], ["u", URL_CASHU]]),
            ("a de otro d", ana, 38000, "",
             [["k", "38172"], ["d", D_CASHU],
              ["a", f"38172:{mint.claves.publica}:otro-mint"]]),
            ("a hint http", ana, 38000, "",
             [["k", "38172"], ["d", D_CASHU],
              ["a", f"38172:{mint.claves.publica}:{D_CASHU}",
               "https://relay.example.com"]]),
        ]
        for i, (nombre, cliente, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(cliente.claves, content, kind=kind,
                              tags=tags, creado=ahora + 100 + i)
            ok = cliente.publicar(ev)
            assert ok[2] is False and "NIP-87" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [38000, 38172, 38173]})
        assert {e["id"] for e in evs} == {
            anuncio2["id"], anuncio_fed["id"],
            rec_ana2["id"], rec_beto["id"]}, evs
        print("  los inválidos no se guardaron ni pisaron lo válido: OK")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 87 in nips and 65 in nips and 66 in nips

        for c in (mint, fed, ana, beto, lector):
            c.cerrar()
        print("NIP-87 banco Python (mints ecash): OK")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
