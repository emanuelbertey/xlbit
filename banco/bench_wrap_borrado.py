"""Banco: duplicado de gift wrap 1059 con muchos destinatarios p.

La tumba NIP-59 es del destinatario, así que `estaBorrado`
probaba cada tag p contra SQLite con un SELECT por p: un wrap
con ~1.700 p (lo que entra en el mensaje de 128 KiB) pagaba
~1.700 selects en el hilo principal por EVENT, y el duplicado
exacto —que saltea Schnorr— lo repetía gratis. Ahora se traen
las tumbas de ese id (tope 65) y se cruzan con los p en Dart.
Mide, por WebSocket con un usuario Python,
la latencia mediana del OK duplicate de ese wrap ya guardado
(el enmascarado del frame en el cliente es el mismo antes y
después; la diferencia es el relay).

Uso: python3 banco/bench_wrap_borrado.py
"""
import base64
import hashlib
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

DESTINATARIOS = 1700
REPETICIONES = 30


def main():
    proc, url = arrancar_relay()
    try:
        # Payload con forma NIP-44 v2 (versión 2 + 98 bytes):
        # el relay valida la forma sin descifrar.
        payload = base64.b64encode(bytes([2]) + bytes(98)).decode()
        tags = [["p", hashlib.sha256(f"dest-{i}".encode()).hexdigest()]
                for i in range(DESTINATARIOS)]
        wrap = crear_evento(Claves(), payload, kind=1059, tags=tags)
        ws = WsCliente(url)
        ws.enviar(["EVENT", wrap])
        m = ws.recibir()
        assert m[0] == "OK" and m[2], m
        import json
        texto = json.dumps(["EVENT", wrap])
        print(f"wrap {DESTINATARIOS} p, mensaje {len(texto)} caracteres")
        tiempos = []
        for _ in range(REPETICIONES):
            t0 = time.perf_counter()
            ws.enviar_texto(texto)
            m = ws.recibir()
            tiempos.append((time.perf_counter() - t0) * 1000)
            assert m[0] == "OK" and m[2], m
            assert m[3].startswith("duplicate"), m
        print(f"OK duplicate: mediana {statistics.median(tiempos):.2f} ms "
              f"de {REPETICIONES}")
        ws.sock.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
