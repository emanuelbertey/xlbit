"""Banco Python NIP-C0 contra el relay Dart.

Fragmentos de código kind 1337: ejemplo de la spec en
vivo, mínimo sin tags, multi-licencia con referencia +
deps + repo coordenada NIP-34 con hint (el l es lenguaje,
no etiqueta NIP-32), c++ y filtro #l. Rechazos sin
guardar: content vacío, l en mayúscula, extension con
punto, license repetida, dep repetido, repo inválido e
hint http. NIP-11 declara C0 en extensiones (con 65/66 declarados).

Uso: python3 banco/nipc0.py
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
        dev, lector = Cliente(url), Cliente(url)
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {"kinds": [1337]}])
        assert lector.ws.recibir()[0] == "EOSE"
        ejemplo = crear_evento(
            dev.claves,
            "function helloWorld() {\n"
            "  console.log('Hello, Nostr!');\n}\n\nhelloWorld();",
            kind=1337, creado=ahora,
            tags=[["l", "javascript"], ["extension", "js"],
                  ["name", "hello-world.js"],
                  ["description", "A basic JavaScript function"],
                  ["runtime", "node v18.15.0"], ["license", "MIT"],
                  ["repo", "https://github.com/nostr-protocol/nostr"]])
        assert dev.publicar(ejemplo)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == ejemplo["id"], m
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  ejemplo de la spec en vivo")

        minimo = crear_evento(dev.claves, 'print("hola")',
                              kind=1337, creado=ahora + 1)
        assert dev.publicar(minimo)[2] is True
        completo = crear_evento(
            dev.claves, "fn main() {}", kind=1337, creado=ahora + 2,
            tags=[["l", "rust"], ["extension", "rs"],
                  ["name", "main.rs"],
                  ["license", "MIT", "https://ejemplo.org/licencia-mit"],
                  ["license", "Apache-2.0"],
                  ["dep", "serde 1.0"], ["dep", "tokio 1"],
                  ["repo", f"30617:{dev.claves.publica}:ndart",
                   "wss://relay.ejemplo.org"],
                  ["L", "ugc"], ["t", "rust"]])
        assert dev.publicar(completo)[2] is True
        cpp = crear_evento(dev.claves, "int main() { return 0; }",
                           kind=1337, creado=ahora + 3,
                           tags=[["l", "c++"], ["extension", "cpp"]])
        assert dev.publicar(cpp)[2] is True
        print("  mínimo, multi-licencia/deps/repo 30617 y c++")

        evs, _ = lector.pedir({"kinds": [1337], "#l": ["rust"]})
        assert [e["id"] for e in evs] == [completo["id"]], evs
        print("  filtro #l por lenguaje")

        invalidos = [
            ("content vacío", "   ", []),
            ("l en mayúscula", "x", [["l", "Rust"]]),
            ("extension con punto", "x", [["extension", ".rs"]]),
            ("license repetida", "x",
             [["license", "MIT"], ["license", "MIT"]]),
            ("dep repetido", "x", [["dep", "serde"], ["dep", "serde"]]),
            ("repo inválido", "x", [["repo", "mi-repo"]]),
            ("repo hint http", "x",
             [["repo", f"30617:{dev.claves.publica}:ndart",
               "https://relay.ejemplo.org"]]),
        ]
        for i, (nombre, contenido, tags) in enumerate(invalidos):
            ev = crear_evento(dev.claves, contenido, kind=1337,
                              creado=ahora + 10 + i, tags=tags)
            ok = dev.publicar(ev)
            assert ok[2] is False and "NIP-C0" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1337]})
        assert {e["id"] for e in evs} == {
            ejemplo["id"], minimo["id"], completo["id"], cpp["id"]}, evs
        print("  guardados solo los válidos")

        info = info11(url)
        print(f"  supported_nip_extensions: "
              f"{info['supported_nip_extensions']}")
        assert "C0" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        dev.cerrar(); lector.cerrar()
        print("NIP-C0 banco Python (fragmentos de código): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
