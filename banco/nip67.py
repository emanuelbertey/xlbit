"""Banco Python NIP-67: EOSE more/auth; completo sin pista.

Comportamiento tras ndart c8f3c63 (corrección auditoría
nostr.watch): un REQ amplio o solo público anónimo se sirve en
silencio, sin desafío AUTH ni pista auth, aunque haya gift
wraps guardados. La pista auth + desafío quedan para kinds
privados explícitos mezclados con públicos (o grupo #h), y
pedir solo kinds privados sin AUTH sigue dando desafío +
CLOSED auth-required.
"""
import base64
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def recolectar(cli, sub):
    """Lee hasta EOSE/CLOSED; devuelve (mensajes, eventos, cierre)."""
    mensajes, eventos = [], []
    while True:
        m = cli.ws.recibir()
        mensajes.append(m)
        if m[0] == "EVENT":
            assert m[1] == sub, m
            eventos.append(m[2])
        elif m[0] in ("EOSE", "CLOSED"):
            assert m[1] == sub, m
            return mensajes, eventos, m


def main():
    proc, url = arrancar_relay()
    try:
        yo = Cliente(url)
        for i in range(3):
            assert yo.publicar(crear_evento(yo.claves, f"n{i}"))[2] is True
        evs, eose = yo.pedir({"kinds": [1],
                              "authors": [yo.claves.publica]})
        assert len(evs) == 3 and len(eose) == 2, eose  # completo: EOSE NIP-01 de 2 elementos
        evs, eose = yo.pedir({"kinds": [1], "limit": 2,
                              "authors": [yo.claves.publica]})
        assert len(evs) == 2 and "more" in eose[2], eose

        ana, envoltorio = Cliente(url), Cliente(url)
        wrap = crear_evento(envoltorio.claves, base64.b64encode(bytes([2]) + bytes(98)).decode(), kind=1059,
                            tags=[["p", ana.claves.publica]])
        assert envoltorio.publicar(wrap)[2] is True

        # REQ amplio anónimo: sirve lo público en silencio, sin
        # AUTH ni pista auth, y no filtra el 1059.
        anon = Cliente(url)
        anon.ws.enviar(["REQ", "amplio", {"limit": 5}])
        mensajes, eventos, eose = recolectar(anon, "amplio")
        assert all(m[0] != "AUTH" for m in mensajes), mensajes
        assert eose[0] == "EOSE" and (len(eose) < 3 or "auth" not in eose[2]), eose
        assert eventos and all(e["kind"] != 1059 for e in eventos), eventos
        anon.ws.enviar(["CLOSE", "amplio"])

        # Mixto público+privado explícito: AUTH antes del EOSE y
        # pista auth; lo público se sirve, el 1059 no.
        mixto = Cliente(url)
        mixto.ws.enviar(["REQ", "mixto",
                         {"kinds": [1, 1059], "limit": 5,
                          "authors": [yo.claves.publica,
                                      envoltorio.claves.publica]}])
        mensajes, eventos, eose = recolectar(mixto, "mixto")
        tipos = [m[0] for m in mensajes]
        assert mixto.ws.desafio, "sin desafío AUTH"
        assert eose[0] == "EOSE" and "auth" in eose[2], eose
        assert eventos and all(e["kind"] == 1 for e in eventos), eventos
        mixto.ws.enviar(["CLOSE", "mixto"])

        # Solo privados sin AUTH: desafío + CLOSED auth-required.
        privado = Cliente(url)
        privado.ws.enviar(["REQ", "privado", {"kinds": [1059]}])
        m2 = privado.ws.recibir()
        assert privado.ws.desafio, "sin desafío AUTH"
        assert m2[0] == "CLOSED" and m2[2].startswith("auth-required"), m2
        assert 67 in info11(url)["supported_nips"]
        print("NIP-67 banco Python: OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
