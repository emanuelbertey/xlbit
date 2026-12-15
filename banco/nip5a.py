"""Banco Python NIP-5A contra el relay Dart.

Sitios estáticos (nsites): raíz kind 15128 con el ejemplo de
la spec (path/x aggregate/app/server/title/description/
source) en vivo, nombrado kind 35128 blog, copia con a+A,
snapshot kind 5128 de la raíz (a + x obligatorios), edición
de la raíz que reemplaza, REQ por #d, por #x agregado y por
#a. El agregado se recomputa acá desde la spec (líneas
<hash> <ruta> ordenadas, SHA-256). Rechazos sin guardar:
raíz con d, d mayúscula, sin path, path relativo/repetido,
x que no coincide, snapshot sin x, copia solo con a, server
ftp, app sin relay. NIP-11 declara 5A en extensiones
(con 65/66 declarados).

Uso: python3 banco/nip5a.py
"""
import hashlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

HASH_INDEX = ("186ea5fd14e88fd1ac49351759e7ab906fa94892002b"
              "60bf7f5a428f28ca1c99")
HASH_ABOUT = ("a1b2c3d4e5f6789012345678901234567890abcdef1234"
              "567890abcdef123456")
HASH_FAVICON = ("fedcba0987654321fedcba0987654321fedcba0987654321"
                "fedcba0987654321")


def agregado(paths):
    lineas = sorted(f"{t[2]} {t[1]}\n" for t in paths)
    return hashlib.sha256("".join(lineas).encode()).hexdigest()


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, carla, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())
        lector.ws.enviar(["REQ", "vivo",
                          {"kinds": [15128, 35128, 5128]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def en_vivo(autor, ev):
            assert autor.publicar(ev)[2] is True, ev
            m = lector.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == ev["id"], m
            return ev

        paths_raiz = [["path", "/index.html", HASH_INDEX],
                      ["path", "/about.html", HASH_ABOUT],
                      ["path", "/favicon.ico", HASH_FAVICON]]
        agg_raiz = agregado(paths_raiz)
        raiz = en_vivo(ana, crear_evento(
            ana.claves, "", kind=15128, creado=ahora,
            tags=paths_raiz + [
                ["x", agg_raiz, "aggregate"],
                ["app", f"31990:{ana.claves.publica}:my-app",
                 "wss://relay.example.com"],
                ["server", "https://blossom.example.com"],
                ["title", "My Nostr Site"],
                ["description", "A static website hosted on Nostr"],
                ["source", "https://github.com/example/my-nostr-site"],
            ]))
        paths_blog = [["path", "/index.html", HASH_INDEX],
                      ["path", "/post.html", HASH_ABOUT]]
        blog = en_vivo(beto, crear_evento(
            beto.claves, "", kind=35128, creado=ahora + 1,
            tags=[["d", "blog"]] + paths_blog + [
                ["x", agregado(paths_blog), "aggregate"],
                ["server", "https://blossom.example.com"],
                ["title", "My Blog"],
            ]))
        coord_raiz = f"15128:{ana.claves.publica}:"
        copia = en_vivo(carla, crear_evento(
            carla.claves, "", kind=35128, creado=ahora + 2,
            tags=[["d", "copia"],
                  ["path", "/index.html", HASH_INDEX],
                  ["a", coord_raiz, "wss://relay.example.com"],
                  ["A", coord_raiz]]))
        snapshot = en_vivo(ana, crear_evento(
            ana.claves, "", kind=5128, creado=ahora + 3,
            tags=paths_raiz + [["x", agg_raiz, "aggregate"],
                               ["a", coord_raiz]]))
        paths2 = [["path", "/index.html", HASH_ABOUT]]
        raiz2 = en_vivo(ana, crear_evento(
            ana.claves, "", kind=15128, creado=ahora + 4,
            tags=paths2 + [["x", agregado(paths2), "aggregate"]]))
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  raíz/nombrado/copia/snapshot/edición en vivo")

        evs, _ = lector.pedir({"kinds": [15128],
                               "authors": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [raiz2["id"]], evs
        evs, _ = lector.pedir({"kinds": [35128], "#d": ["blog"]})
        assert [e["id"] for e in evs] == [blog["id"]], evs
        evs, _ = lector.pedir({"#x": [agg_raiz]})
        assert [e["id"] for e in evs] == [snapshot["id"]], evs
        evs, _ = lector.pedir({"#a": [coord_raiz]})
        assert {e["id"] for e in evs} == {copia["id"],
                                          snapshot["id"]}, evs
        assert raiz["id"] != raiz2["id"]
        print("  REQ reemplazo, #d, #x agregado, #a")

        base = [["path", "/index.html", HASH_INDEX]]
        invalidos = [
            ("raíz con d", ana, 15128, [["d", "sitio"]] + base),
            ("d mayúscula", beto, 35128, [["d", "Blog"]] + base),
            ("sin path", ana, 15128, [["title", "Vacío"]]),
            ("path relativo", ana, 15128,
             [["path", "index.html", HASH_INDEX]]),
            ("path repetido", ana, 15128, base + base),
            ("x no coincide", ana, 15128,
             base + [["x", HASH_FAVICON, "aggregate"]]),
            ("snapshot sin x", ana, 5128, base + [["a", coord_raiz]]),
            ("copia solo a", carla, 35128,
             [["d", "copia2"]] + base + [["a", coord_raiz]]),
            ("server ftp", ana, 15128,
             base + [["server", "ftp://blossom.example.com"]]),
            ("app sin relay", ana, 15128,
             base + [["app", f"31990:{ana.claves.publica}:my-app"]]),
        ]
        for i, (nombre, autor, kind, tags) in enumerate(invalidos):
            ev = crear_evento(autor.claves, "", kind=kind,
                              creado=ahora + 10 + i, tags=tags)
            ok = autor.publicar(ev)
            assert ok[2] is False and "NIP-5A" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [15128, 35128, 5128]})
        assert {e["id"] for e in evs} == {raiz2["id"], blog["id"],
                                          copia["id"],
                                          snapshot["id"]}, evs
        print("  guardados solo los válidos")

        info = info11(url)
        print(f"  extensiones: {info['supported_nip_extensions']}")
        assert "5A" in info["supported_nip_extensions"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-5A banco Python (nsites): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
