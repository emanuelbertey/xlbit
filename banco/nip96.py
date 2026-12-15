"""Banco Python NIP-96 contra el relay Dart.

Archivos HTTP (deprecado a favor de NIP-B7): el autor
publica su lista kind 10096 de servidores en orden de
preferencia, la edita y reemplaza; la lista de otro
autor convive y se sirve por autor+kind con el orden
intacto. Rechazos sin guardar ni pisar la válida: sin
server, server ws(s)/sin host/con credenciales/con
query, repetido exacto y disfrazado (barra final).
NIP-11 declara 96. El relay no es servidor de archivos:
solo guarda la lista.

Uso: python3 banco/nip96.py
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

        lector.ws.enviar(["REQ", "vivo", {"kinds": [10096]}])
        assert lector.ws.recibir()[0] == "EOSE"

        lista = crear_evento(
            autor.claves, "", kind=10096, creado=ahora,
            tags=[["server", "https://archivos.ejemplo.com"],
                  ["server", "https://cdn.ejemplo.com"]])
        assert autor.publicar(lista)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == lista["id"], m
        print("  lista de servidores 10096 en vivo")

        lista2 = crear_evento(
            autor.claves, "", kind=10096, creado=ahora + 10,
            tags=[["server", "https://cdn.ejemplo.com/api"],
                  ["server", "https://archivos.ejemplo.com"]])
        assert autor.publicar(lista2)[2] is True
        assert lector.ws.recibir()[2]["id"] == lista2["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  edición 10096 reemplaza, orden nuevo")

        lista_otro = crear_evento(
            otro.claves, "", kind=10096, creado=ahora + 11,
            tags=[["server", "https://otro.ejemplo.com"]])
        assert otro.publicar(lista_otro)[2] is True

        evs, _ = lector.pedir({"kinds": [10096],
                               "authors": [autor.claves.publica]})
        assert [e["id"] for e in evs] == [lista2["id"]], evs
        assert evs[0]["tags"] == lista2["tags"], evs
        evs, _ = lector.pedir({"kinds": [10096]})
        assert {e["id"] for e in evs} == {lista2["id"],
                                          lista_otro["id"]}, evs
        print("  lista por autor+kind, orden intacto")

        invalidos = [
            ("sin server", []),
            ("server ws", [["server", "wss://archivos.ejemplo.com"]]),
            ("server sin host", [["server", "https://"]]),
            ("server con credenciales",
             [["server", "https://user:pass@archivos.ejemplo.com"]]),
            ("server con query",
             [["server", "https://archivos.ejemplo.com/?token=1"]]),
            ("server repetido",
             [["server", "https://archivos.ejemplo.com"],
              ["server", "https://archivos.ejemplo.com"]]),
            ("repetido con barra final",
             [["server", "https://archivos.ejemplo.com"],
              ["server", "https://archivos.ejemplo.com/"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(autor.claves, "", kind=10096,
                              creado=ahora + 100 + i, tags=tags)
            ok = autor.publicar(ev)
            assert ok[2] is False and "NIP-96" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [10096],
                               "authors": [autor.claves.publica]})
        assert [e["id"] for e in evs] == [lista2["id"]], evs
        print("  guardada solo la lista válida")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 96 in info["supported_nips"]

        for c in (autor, otro, lector):
            c.cerrar()
        print("NIP-96 banco Python (archivos HTTP): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
