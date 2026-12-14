"""Banco Python NIP-23 artículos contra el relay Dart.

Ana publica kind 30023 con d/title/summary/published_at/t, lo
edita (mismo d reemplaza), una versión vieja no pisa, el mismo d
de Beto coexiste, borrador 30024, REQ #d/#t y rechazos (sin d,
published_at roto). NIP-11 declara 23.

Uso: python3 banco/nip23.py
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

        def articulo(cliente, contenido, dt, d="mate-amargo", extra=()):
            return crear_evento(
                cliente.claves, contenido, kind=30023, creado=ahora + dt,
                tags=[["d", d], ["title", "El mate amargo"],
                      ["summary", "Guía breve"],
                      ["published_at", str(ahora)],
                      ["t", "mate"], ["t", "uruguay"], *extra])

        v1 = articulo(ana, "# Mate\n\nPrimera versión.", 0)
        assert ana.publicar(v1)[2] is True
        v2 = articulo(ana, "# Mate\n\nSegunda versión corregida.", 10)
        assert ana.publicar(v2)[2] is True
        vieja = articulo(ana, "# Mate\n\nVersión vieja tardía.", 5)
        ok = ana.publicar(vieja)
        assert "duplicate" in ok[3], ok
        de_beto = articulo(beto, "# Mate de Beto", 11)
        assert beto.publicar(de_beto)[2] is True

        borrador = crear_evento(
            ana.claves, "contenido-cifrado-por-el-cliente", kind=30024,
            creado=ahora + 12,
            tags=[["d", "borrador-mate"], ["title", "Borrador"]])
        assert ana.publicar(borrador)[2] is True

        evs, _ = lector.pedir({"kinds": [30023], "#d": ["mate-amargo"]})
        print(f"  #d=mate-amargo: {[e['content'] for e in evs]}")
        assert {e["id"] for e in evs} == {v2["id"], de_beto["id"]}, evs
        vigente = next(e for e in evs if e["id"] == v2["id"])
        assert ["title", "El mate amargo"] in vigente["tags"], vigente
        assert ["published_at", str(ahora)] in vigente["tags"], vigente

        evs, _ = lector.pedir({"kinds": [30023],
                               "authors": [ana.claves.publica],
                               "#t": ["uruguay"]})
        assert [e["id"] for e in evs] == [v2["id"]], evs
        evs, _ = lector.pedir({"kinds": [30024], "#d": ["borrador-mate"]})
        assert [e["id"] for e in evs] == [borrador["id"]], evs

        rotos = [
            crear_evento(ana.claves, "# Sin d", kind=30023,
                         creado=ahora + 20),
            crear_evento(ana.claves, "# Fecha rota", kind=30023,
                         creado=ahora + 21,
                         tags=[["d", "fecha"],
                               ["published_at", "ayer"]]),
        ]
        for roto in rotos:
            ok = ana.publicar(roto)
            assert ok[2] is False and "NIP-23" in ok[3], ok

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 23 in info["supported_nips"], info

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-23 banco Python (artículo editable, borrador, "
              "rechazos): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
