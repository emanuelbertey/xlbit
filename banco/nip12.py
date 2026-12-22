"""Banco Python NIP-12 consultas por tag genérico contra el relay Dart.

Ana y Beto publican notas con tags de una letra cualquiera
(x/g/Z/t, más un tag de varias letras y uno sin valor); un
lector consulta por #x/#g/#Z/#t con OR entre valores y AND
entre letras, valor exacto sensible a mayúsculas, lista vacía
sin resultados y COUNT con la misma semántica. Un filtro
#tema/#1 se rechaza con CLOSED unsupported. En vivo solo llega
lo que cumple todas las letras. NIP-11 declara 12 (con 65/66 declarados).

Uso: python3 banco/nip12.py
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

        de_ana = crear_evento(
            ana.claves, "nota con tags genéricos", kind=1,
            creado=ahora,
            tags=[["x", "abc123", "extra"], ["g", "u4pruy"],
                  ["Z", "Mayuscula"], ["t", "nostr"],
                  ["tema", "nostr"], ["y"]])
        assert ana.publicar(de_ana)[2] is True
        de_beto = crear_evento(
            beto.claves, "otra nota", kind=1, creado=ahora + 10,
            tags=[["x", "abc123"], ["g", "ezjmg"], ["t", "mate"]])
        assert beto.publicar(de_beto)[2] is True

        # Filtros acotados a los autores del test: la DB puede traer
        # mugre de otras corridas (reloj 100 usuarios, dataset 100k).
        autores = [ana.claves.publica, beto.claves.publica]
        casos = [
            ({"#x": ["abc123"]}, {de_ana["id"], de_beto["id"]}),
            ({"#g": ["u4pruy"]}, {de_ana["id"]}),
            ({"#Z": ["Mayuscula"]}, {de_ana["id"]}),
            ({"#Z": ["mayuscula"]}, set()),
            ({"#z": ["Mayuscula"]}, set()),
            ({"#t": ["nostr", "mate"]},
             {de_ana["id"], de_beto["id"]}),
            ({"#x": ["abc123"], "#g": ["ezjmg"]}, {de_beto["id"]}),
            ({"#x": ["abc123"], "#g": ["no-esta"]}, set()),
            ({"#x": ["abc"]}, set()),
            ({"#x": []}, set()),
            ({"#y": ["nostr"]}, set()),
        ]
        for filtro, esperado in casos:
            evs, eose = lector.pedir({**filtro, "authors": autores})
            assert eose[0] == "EOSE", (filtro, eose)
            assert {e["id"] for e in evs} == esperado, (filtro, evs)
        print("  filtros #x/#g/#Z/#t OR+AND exactos: OK")

        lector.ws.enviar(
            ["COUNT", "conteo",
             {"#x": ["abc123"], "#t": ["nostr", "mate"],
              "authors": autores}])
        conteo = lector.ws.recibir()
        assert conteo[0] == "COUNT" and conteo[2]["count"] == 2, conteo
        print("  COUNT #x+#t = 2: OK")

        for clave in ("#tema", "#1", "#"):
            evs, cierre = lector.pedir({clave: ["nostr"]})
            assert cierre[0] == "CLOSED", (clave, cierre)
            assert "unsupported" in cierre[2], (clave, cierre)
            assert evs == [], (clave, evs)
        print("  rechazo #tema/#1/# con CLOSED unsupported: OK")

        lector.ws.enviar(
            ["REQ", "vivo", {"#x": ["abc123"], "#g": ["u4pruy"],
                             "authors": autores}])
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == de_ana["id"], vivo
        assert lector.ws.recibir()[0] == "EOSE"

        no_cumple = crear_evento(
            beto.claves, "x sí, g no", kind=1, creado=ahora + 20,
            tags=[["x", "abc123"], ["g", "ezjmg"]])
        assert beto.publicar(no_cumple)[2] is True
        cumple = crear_evento(
            ana.claves, "x y g sí", kind=1, creado=ahora + 30,
            tags=[["x", "abc123"], ["g", "u4pruy"]])
        assert ana.publicar(cumple)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == cumple["id"], vivo
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  difusión en vivo #x+#g: OK")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 12 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-12 banco Python (tag genérico): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
