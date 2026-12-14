"""Banco Python NIP-B7 contra el relay Dart.

Blossom: el autor publica su lista kind 10063 de
servidores (BUD-03) en orden de preferencia, la edita y
reemplaza; la lista de otro autor convive y se sirve por
autor+kind con el orden intacto. Rechazos sin guardar ni
pisar la válida: sin server, server ws(s)/sin host/con
credenciales/con query, repetido exacto y disfrazado
(barra final). NIP-11 declara B7 en extensiones (no
65/66).

Uso: python3 banco/nipb7.py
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
        autor, otro, lector = Cliente(url), Cliente(url), Cliente(url)
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {"kinds": [10063]}])
        assert lector.ws.recibir()[0] == "EOSE"

        lista = crear_evento(
            autor.claves, "", kind=10063, creado=ahora,
            tags=[["server", "https://blossom.ejemplo.com"],
                  ["server", "https://cdn.ejemplo.com"]])
        assert autor.publicar(lista)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == lista["id"], m
        print("  lista Blossom 10063 en vivo")

        lista2 = crear_evento(
            autor.claves, "", kind=10063, creado=ahora + 10,
            tags=[["server", "https://cdn.ejemplo.com"],
                  ["server", "https://blossom.ejemplo.com/base"]])
        assert autor.publicar(lista2)[2] is True
        assert lector.ws.recibir()[2]["id"] == lista2["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  edición 10063 reemplaza, orden nuevo")

        lista_otro = crear_evento(
            otro.claves, "", kind=10063, creado=ahora + 11,
            tags=[["server", "https://otro.ejemplo.com"]])
        assert otro.publicar(lista_otro)[2] is True

        evs, _ = lector.pedir({"kinds": [10063],
                               "authors": [autor.claves.publica]})
        assert [e["id"] for e in evs] == [lista2["id"]], evs
        assert evs[0]["tags"] == lista2["tags"], evs
        evs, _ = lector.pedir({"kinds": [10063]})
        assert {e["id"] for e in evs} == {lista2["id"],
                                          lista_otro["id"]}, evs
        print("  lista por autor+kind, orden intacto")

        invalidos = [
            ("sin server", []),
            ("server ws", [["server", "wss://blossom.ejemplo.com"]]),
            ("server sin host", [["server", "https://"]]),
            ("server con credenciales",
             [["server", "https://user:pass@blossom.ejemplo.com"]]),
            ("server con query",
             [["server", "https://blossom.ejemplo.com/?token=1"]]),
            ("server repetido",
             [["server", "https://blossom.ejemplo.com"],
              ["server", "https://blossom.ejemplo.com"]]),
            ("repetido con barra final",
             [["server", "https://blossom.ejemplo.com"],
              ["server", "https://blossom.ejemplo.com/"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(autor.claves, "", kind=10063,
                              creado=ahora + 100 + i, tags=tags)
            ok = autor.publicar(ev)
            assert ok[2] is False and "NIP-B7" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [10063],
                               "authors": [autor.claves.publica]})
        assert [e["id"] for e in evs] == [lista2["id"]], evs
        print("  guardada solo la lista válida")

        info = info11(url)
        print(f"  supported_nip_extensions: "
              f"{info['supported_nip_extensions']}")
        assert "B7" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (autor, otro, lector):
            c.cerrar()
        print("NIP-B7 banco Python (Blossom): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
