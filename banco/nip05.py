"""Banco Python NIP-05 contra el relay Dart.

Identificador DNS nip05 en kind 0: válido en vivo, raíz
_@domain, local-part con ._- y dominio en mayúsculas,
nip05 vacío que retira, ficha 31990 con nip05 válido e
inválido. Rechazos sin guardar ni pisar el perfil válido:
sin/doble @, local-part con mayúsculas/espacio/+, punto
inicial/doble, dominio sin punto, guión bajo en el dominio,
puerto, IP y nip05 no string. Verificar el
.well-known/nostr.json es del cliente. NIP-11 declara 5
(con 65/66 declarados).

Uso: python3 banco/nip05.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def perfil(cliente, nip05, creado):
    return crear_evento(
        cliente.claves,
        json.dumps({"name": "Ana", "nip05": nip05}),
        kind=0, creado=creado)


def main():
    proc, url = arrancar_relay()
    try:
        autor, raiz, otra, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {"kinds": [0],
                          "authors": [autor.claves.publica,
                                      raiz.claves.publica,
                                      otra.claves.publica]}])
        assert lector.ws.recibir()[0] == "EOSE"
        valido = perfil(autor, "ana@example.com", ahora)
        assert autor.publicar(valido)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == valido["id"], m
        assert json.loads(m[2]["content"])["nip05"] == \
            "ana@example.com", m
        print("  perfil con nip05 en vivo")

        de_raiz = perfil(raiz, "_@example.com", ahora)
        assert raiz.publicar(de_raiz)[2] is True
        assert lector.ws.recibir()[2]["id"] == de_raiz["id"]
        completo = perfil(
            otra, "ana.maria_2-x@Nostr.Example-Domain.com", ahora)
        assert otra.publicar(completo)[2] is True
        assert lector.ws.recibir()[2]["id"] == completo["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  raíz _@domain y forma completa entran")

        ficha_ok = crear_evento(
            otra.claves,
            json.dumps({"name": "App", "nip05": "app@example.com"}),
            kind=31990, creado=ahora + 1,
            tags=[["d", "app1"], ["k", "1"]])
        assert otra.publicar(ficha_ok)[2] is True
        ficha_mala = crear_evento(
            otra.claves,
            json.dumps({"name": "App", "nip05": "App@example.com"}),
            kind=31990, creado=ahora + 2,
            tags=[["d", "app2"], ["k", "1"]])
        ok = otra.publicar(ficha_mala)
        assert ok[2] is False and "NIP-05" in ok[3], ok
        print("  ficha 31990 exige la misma forma")

        invalidos = [
            ("sin arroba", "ana.example.com"),
            ("doble arroba", "ana@x@example.com"),
            ("local con mayúsculas", "Ana@example.com"),
            ("local con espacio", "ana maria@example.com"),
            ("local con más", "ana+nostr@example.com"),
            ("punto inicial", ".ana@example.com"),
            ("punto doble", "ana..maria@example.com"),
            ("dominio sin punto", "ana@localhost"),
            ("guión bajo en dominio", "ana@exa_mple.com"),
            ("con puerto", "ana@example.com:8443"),
            ("IP", "ana@192.168.0.1"),
            ("nip05 no string", 42),
        ]
        for i, (nombre, nip05) in enumerate(invalidos):
            ev = perfil(autor, nip05, ahora + 10 + i)
            ok = autor.publicar(ev)
            assert ok[2] is False and "NIP-05" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir(
            {"kinds": [0], "authors": [autor.claves.publica]})
        assert [e["id"] for e in evs] == [valido["id"]], evs
        print("  el perfil válido no fue pisado")

        retirado = perfil(autor, "", ahora + 100)
        assert autor.publicar(retirado)[2] is True
        evs, _ = lector.pedir(
            {"kinds": [0], "authors": [autor.claves.publica]})
        assert [e["id"] for e in evs] == [retirado["id"]], evs
        print("  nip05 vacío retira el identificador")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 5 in info["supported_nips"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        for c in (autor, raiz, otra, lector):
            c.cerrar()
        print("NIP-05 banco Python (identificador DNS): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
