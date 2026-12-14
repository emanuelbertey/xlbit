"""Banco Python NIP-13 contra el relay Dart: dificultad = bits
cero iniciales del id, minado variando el tag nonce con
dificultad comprometida. Relay por defecto no exige (nota sin
minar entra, min_pow_difficulty 0); relay con RELAY_MIN_POW=12
rechaza con pow: lo no minado, lo de compromiso bajo (suerte),
lo que no alcanza su compromiso y lo sin compromiso; el minado
honesto entra. NIP-11 declara 13."""
import argparse
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

MINIMA = 12


def dificultad(id_hex):
    bits = bin(int(id_hex, 16))[2:].zfill(256)
    return len(bits) - len(bits.lstrip("0"))


def minar(claves, real, tag_nonce, contenido="pow"):
    """Varía el nonce hasta dificultad real; firma una vez."""
    creado = int(time.time())
    nonce = 0
    while True:
        tags = [tag_nonce(nonce)]
        serial = json.dumps([0, claves.publica, creado, 1, tags, contenido],
                            separators=(",", ":"), ensure_ascii=False)
        id_bytes = hashlib.sha256(serial.encode()).digest()
        if dificultad(id_bytes.hex()) >= real:
            return {"id": id_bytes.hex(), "pubkey": claves.publica,
                    "created_at": creado, "kind": 1, "tags": tags,
                    "content": contenido, "sig": claves.firmar(id_bytes)}
        nonce += 1


def rechazado(cliente, evento, que):
    ok = cliente.publicar(evento)
    print(f"  {que} (dificultad {dificultad(evento['id'])}) -> {ok}")
    assert ok[2] is False and ok[3].startswith("pow:"), ok


def correr_defecto(url):
    ana = Cliente(url)
    ok = ana.publicar(crear_evento(ana.claves, "sin minar"))
    assert ok[2] is True, ok
    info = info11(url)
    print(f"  NIP-11 supported_nips: {info['supported_nips']}")
    print(f"  limitation: {info['limitation']}")
    assert 13 in info["supported_nips"], info
    assert info["limitation"]["min_pow_difficulty"] == 0, info
    ana.cerrar()


def correr_con_minima(url):
    ana = Cliente(url)
    rechazado(ana, crear_evento(ana.claves, "sin minar"), "sin minar")
    rechazado(ana, minar(ana.claves, MINIMA,
                         lambda n: ["nonce", str(n), "4"]),
              "real >=12, compromiso 4")
    rechazado(ana, minar(ana.claves, MINIMA,
                         lambda n: ["nonce", str(n), "20"]),
              "real >=12, compromiso 20")
    rechazado(ana, minar(ana.claves, MINIMA,
                         lambda n: ["nonce", str(n)]), "sin compromiso")
    rechazado(ana, minar(ana.claves, MINIMA,
                         lambda n: ["nonce", str(n), "x"]),
              "compromiso inválido")

    minado = minar(ana.claves, MINIMA,
                   lambda n: ["nonce", str(n), str(MINIMA)], "minado")
    print(f"  minado id={minado['id']} "
          f"dificultad={dificultad(minado['id'])} tags={minado['tags']}")
    assert dificultad(minado["id"]) >= MINIMA
    ok = ana.publicar(minado)
    assert ok[2] is True, ok
    eventos, _ = ana.pedir({"ids": [minado["id"]]})
    assert [e["id"] for e in eventos] == [minado["id"]], eventos

    info = info11(url)
    assert info["limitation"]["min_pow_difficulty"] == MINIMA, info
    ana.cerrar()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="relay ya corriendo (sin mínima); "
                    "si no, se levantan dos: defecto y RELAY_MIN_POW=12")
    args = ap.parse_args()
    if args.url:
        correr_defecto(args.url)
    else:
        proc, url = arrancar_relay()
        try:
            correr_defecto(url)
        finally:
            proc.terminate()
        proc, url = arrancar_relay({"RELAY_MIN_POW": str(MINIMA)})
        try:
            correr_con_minima(url)
        finally:
            proc.terminate()
    print("NIP-13 banco Python: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
