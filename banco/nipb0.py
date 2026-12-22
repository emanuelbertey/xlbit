"""Banco Python NIP-B0 contra el relay Dart.

Marcadores web 39701: ejemplo de la spec en vivo (d sin
https, title/published_at/t), http con esquema completo,
mismo d de otro autor, comentario 1111 raíz A/K=39701,
edición reemplaza, filtros #d/#t. Rechazos sin guardar:
d con https://, host en mayúscula, credenciales en el d,
sin d, title repetido, published_at futuro, t repetido.
NIP-11 declara B0 en extensiones (con 65/66 declarados).

Uso: python3 banco/nipb0.py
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
        ana, beto, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())
        # Filtros acotados a los autores del test: la DB de la
        # auditoría 100 usuarios no está vacía.
        autores = [ana.claves.publica, beto.claves.publica]
        lector.ws.enviar(["REQ", "vivo", {"kinds": [39701, 1111],
                                          "authors": autores}])
        assert lector.ws.recibir()[0] == "EOSE"

        def en_vivo(autor, ev):
            assert autor.publicar(ev)[2] is True, ev
            m = lector.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            return ev

        marcador = en_vivo(ana, crear_evento(
            ana.claves,
            "A marvelous insight by Alice about the nature "
            "of blogs and posts.",
            kind=39701, creado=ahora,
            tags=[["d", "alice.blog/post"],
                  ["published_at", str(ahora - 3600)],
                  ["title", "Blog insights by Alice"],
                  ["t", "post"], ["t", "insight"]]))
        print("  marcador de la spec en vivo")

        http = en_vivo(ana, crear_evento(
            ana.claves, "", kind=39701, creado=ahora + 1,
            tags=[["d", "http://example.com:8080/viejo"],
                  ["t", "archivo"]]))
        de_beto = en_vivo(beto, crear_evento(
            beto.claves, "También lo guardé", kind=39701,
            creado=ahora + 2,
            tags=[["d", "alice.blog/post"], ["t", "post"]]))
        coordenada = f"39701:{ana.claves.publica}:alice.blog/post"
        comentario = en_vivo(beto, crear_evento(
            beto.claves, "Buenísimo", kind=1111,
            creado=ahora + 3,
            tags=[["A", coordenada], ["K", "39701"],
                  ["P", ana.claves.publica],
                  ["a", coordenada], ["k", "39701"],
                  ["p", ana.claves.publica]]))
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  http/mismo d otro autor/comentario en vivo")

        editado = crear_evento(
            ana.claves, "Descripción corregida", kind=39701,
            creado=ahora + 4,
            tags=[["d", "alice.blog/post"],
                  ["published_at", str(ahora - 3600)],
                  ["title", "Blog insights by Alice"],
                  ["t", "post"]])
        assert ana.publicar(editado)[2] is True
        evs, _ = lector.pedir({"kinds": [39701], "authors": autores,
                               "#d": ["alice.blog/post"]})
        assert {e["id"] for e in evs} == {editado["id"],
                                          de_beto["id"]}, evs
        evs, _ = lector.pedir({"kinds": [39701], "#t": ["archivo"],
                               "authors": autores})
        assert [e["id"] for e in evs] == [http["id"]], evs
        print("  edición reemplaza, filtros #d/#t")

        invalidos = [
            ("d con https://", [["d", "https://alice.blog/post"]]),
            ("host en mayúscula", [["d", "Alice.Blog/post"]]),
            ("credenciales en el d",
             [["d", "http://ana:secreto@example.com/"]]),
            ("sin d", [["title", "Sin URI"]]),
            ("title repetido",
             [["d", "example.com/a"], ["title", "Uno"],
              ["title", "Dos"]]),
            ("published_at futuro",
             [["d", "example.com/a"],
              ["published_at", str(ahora + 7200)]]),
            ("t repetido",
             [["d", "example.com/a"], ["t", "post"],
              ["t", "post"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, "x", kind=39701,
                              creado=ahora + 10 + i, tags=tags)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-B0" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [39701], "authors": autores})
        assert {e["id"] for e in evs} == {
            editado["id"], http["id"], de_beto["id"]}, evs
        assert marcador["id"] not in {e["id"] for e in evs}
        evs, _ = lector.pedir({"kinds": [1111], "#A": [coordenada]})
        assert [e["id"] for e in evs] == [comentario["id"]], evs
        print("  guardados solo los válidos vigentes")

        info = info11(url)
        print(f"  extensiones: {info['supported_nip_extensions']}")
        assert "B0" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        ana.cerrar(); beto.cerrar(); lector.cerrar()
        print("NIP-B0 banco Python (marcadores web): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
