"""Banco Python NIP-14 contra el relay Dart.

Asunto en notas kind 1: raíz con subject en vivo,
respuesta de otro usuario que lo replica con Re: y tag e,
asunto de más de 80 caracteres (recomendado corto, no
exigido) y nota sin asunto. Rechazos sin guardar: dos
subject, sin valor, elemento de más, vacío y con salto
de línea. NIP-11 declara 14 (con 65/66 declarados).

Uso: python3 banco/nip14.py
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

        # Acotado a los autores del test: la DB puede traer mugre.
        autores = [autor.claves.publica, otro.claves.publica]
        lector.ws.enviar(["REQ", "vivo", {"kinds": [1],
                                          "authors": autores}])
        assert lector.ws.recibir()[0] == "EOSE"
        raiz = crear_evento(
            autor.claves, "Propongo juntarnos el sábado.",
            kind=1, creado=ahora,
            tags=[["subject", "Juntada del sábado"]])
        assert autor.publicar(raiz)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == raiz["id"], m
        assert m[2]["tags"] == [["subject", "Juntada del sábado"]], m
        print("  raíz con asunto en vivo")

        respuesta = crear_evento(
            otro.claves, "Me sumo, llevo mate.",
            kind=1, creado=ahora + 1,
            tags=[["subject", "Re: Juntada del sábado"],
                  ["e", raiz["id"], "", "root"],
                  ["p", autor.claves.publica]])
        assert otro.publicar(respuesta)[2] is True
        assert lector.ws.recibir()[2]["id"] == respuesta["id"]
        print("  respuesta replica el asunto con Re:")

        largo = crear_evento(
            autor.claves, "Asunto largo pero válido.",
            kind=1, creado=ahora + 2, tags=[["subject", "a" * 120]])
        assert autor.publicar(largo)[2] is True
        assert lector.ws.recibir()[2]["id"] == largo["id"]
        sin_asunto = crear_evento(
            autor.claves, "Nota común.", kind=1, creado=ahora + 3)
        assert autor.publicar(sin_asunto)[2] is True
        assert lector.ws.recibir()[2]["id"] == sin_asunto["id"]
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  asunto >80 y nota sin asunto entran")

        invalidos = [
            ("dos subject", [["subject", "uno"], ["subject", "dos"]]),
            ("sin valor", [["subject"]]),
            ("elemento de más", [["subject", "asunto", "extra"]]),
            ("vacío", [["subject", "  "]]),
            ("salto de línea", [["subject", "primera\nsegunda"]]),
        ]
        for i, (nombre, tags) in enumerate(invalidos):
            ev = crear_evento(autor.claves, f"no entra: {nombre}",
                              kind=1, creado=ahora + 10 + i, tags=tags)
            ok = autor.publicar(ev)
            assert ok[2] is False and "NIP-14" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [1], "authors": autores})
        assert {e["id"] for e in evs} == {
            raiz["id"], respuesta["id"], largo["id"],
            sin_asunto["id"]}, evs
        print("  guardadas solo las válidas")

        info = info11(url)
        print(f"  supported_nips: {info['supported_nips']}")
        assert 14 in info["supported_nips"]
        assert 65 in info["supported_nips"]
        assert 66 in info["supported_nips"]

        autor.cerrar(); otro.cerrar(); lector.cerrar()
        print("NIP-14 banco Python (asunto en notas): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
