"""Banco Python NIP-CD contra el relay Dart.

Comandos slash: el servicio publica la definición 31992
del ejemplo de la spec (/ban, arg pubkey requerido + text
opcional, alcances kind/tag/relay), la edita y reemplaza;
una usuaria lo instala en su lista 10992 y lo invoca en un
chat kind 9 con calificador @nostr:npub… en vivo; texto
que no parsea entra como nota común. Rechazos sin guardar:
31992 sin d, command con /, sin description, arg enum sin
opciones, required tras optional, alcance kind roto y
desconocido; 10992 a otro kind e instalado repetido.
NIP-11 declara CD en extensiones (con 65/66 declarados).

Uso: python3 banco/nipcd.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from nip19 import codificar  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def npub(cliente):
    return codificar("npub", bytes.fromhex(cliente.claves.publica))


def main():
    proc, url = arrancar_relay()
    try:
        servicio, usuaria = Cliente(url), Cliente(url)
        molesto, lector = Cliente(url), Cliente(url)
        ahora = int(time.time())

        # Filtros acotados a los autores del test: la DB de la
        # auditoría 100 usuarios no está vacía.
        autores = [servicio.claves.publica,
                   usuaria.claves.publica]
        lector.ws.enviar(["REQ", "vivo", {"kinds": [31992, 9],
                                          "authors": autores}])
        assert lector.ws.recibir()[0] == "EOSE"

        def tags_ban(titulo):
            return [["d", "8f2c1a"],
                    ["command", "ban"],
                    ["title", titulo],
                    ["description", "Removes a user."],
                    ["arg", "target", "pubkey", "required",
                     "Who to ban"],
                    ["arg", "reason", "text", "optional", "Why"],
                    ["s", "kind:9"],
                    ["s", "kind:11"],
                    ["s", "tag:h:62af9b0"],
                    ["s", "relay:wss://relay.example"]]

        definicion = crear_evento(servicio.claves, "", kind=31992,
                                  creado=ahora, tags=tags_ban("Ban"))
        assert servicio.publicar(definicion)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == definicion["id"], m
        print("  definición 31992 en vivo")

        def2 = crear_evento(servicio.claves, "", kind=31992,
                            creado=ahora + 10,
                            tags=tags_ban("Ban (v2)"))
        assert servicio.publicar(def2)[2] is True
        assert lector.ws.recibir()[2]["id"] == def2["id"]
        print("  edición 31992 reemplaza por d")

        coord = f"31992:{servicio.claves.publica}:8f2c1a"
        instalados = crear_evento(
            usuaria.claves, "", kind=10992, creado=ahora + 11,
            tags=[["a", coord, "wss://relay.example"]])
        assert usuaria.publicar(instalados)[2] is True
        print("  instalados 10992")

        invocacion = crear_evento(
            usuaria.claves,
            f"/ban@nostr:{npub(servicio)} nostr:{npub(molesto)} "
            "repeatedly spamming links",
            kind=9, creado=ahora + 12, tags=[["h", "62af9b0"]])
        assert usuaria.publicar(invocacion)[2] is True
        assert lector.ws.recibir()[2]["id"] == invocacion["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  invocación kind 9 en vivo")

        nota = crear_evento(usuaria.claves, "/banana no es /ban",
                            kind=1, creado=ahora + 13, tags=[])
        assert usuaria.publicar(nota)[2] is True
        print("  texto que no parsea entra como nota común")

        evs, _ = lector.pedir({"kinds": [31992],
                               "authors": [servicio.claves.publica]})
        assert [e["id"] for e in evs] == [def2["id"]], evs
        evs, _ = lector.pedir({"kinds": [10992], "#a": [coord]})
        assert [e["id"] for e in evs] == [instalados["id"]], evs
        print("  definición e instalados por REQ")

        def sin(nombre):
            return [t for t in tags_ban("Ban") if t[0] != nombre]

        invalidos = [
            ("31992 sin d", servicio, 31992, sin("d")),
            ("31992 command con /", servicio, 31992,
             [["command", "/ban"] if t[0] == "command" else t
              for t in tags_ban("Ban")]),
            ("31992 sin description", servicio, 31992,
             sin("description")),
            ("31992 enum sin opciones", servicio, 31992,
             sin("arg") + [["arg", "modo", "enum", "required",
                            "Modo"]]),
            ("31992 required tras optional", servicio, 31992,
             sin("arg") + [["arg", "a", "word", "optional", "A"],
                           ["arg", "b", "word", "required", "B"]]),
            ("31992 alcance kind roto", servicio, 31992,
             tags_ban("Ban") + [["s", "kind:abc"]]),
            ("31992 alcance desconocido", servicio, 31992,
             tags_ban("Ban") + [["s", "grupo:62af9b0"]]),
            ("10992 a otro kind", usuaria, 10992,
             [["a", f"30023:{servicio.claves.publica}:articulo"]]),
            ("10992 instalado repetido", usuaria, 10992,
             [["a", coord], ["a", coord, "wss://relay.example"]]),
        ]
        for i, (nombre, cliente, kind, tags) in enumerate(invalidos):
            ev = crear_evento(cliente.claves, "", kind=kind,
                              creado=ahora + 100 + i, tags=tags)
            ok = cliente.publicar(ev)
            assert ok[2] is False and "NIP-CD" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [31992],
                               "authors": autores})
        assert [e["id"] for e in evs] == [def2["id"]], evs
        print("  guardada solo la definición válida")

        info = info11(url)
        print(f"  supported_nip_extensions: "
              f"{info['supported_nip_extensions']}")
        assert "CD" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (servicio, usuaria, molesto, lector):
            c.cerrar()
        print("NIP-CD banco Python (comandos slash): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
