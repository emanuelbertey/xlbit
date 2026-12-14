"""Banco de eco: rechazos que devuelven en eco texto del cliente.

Un id/subId/tipo/clave de filtro de ~100 KB (entra en maxMensaje
128 KiB) no debe volver entero en la respuesta: el relay pagaba
jsonEncode + envío de ~100 KB por rechazo, a 20/s por conexión y
100 conexiones por IP (amplificación de salida ~1:1 con texto que
el cliente elige, sin guardar nada). La respuesta de rechazo debe
quedar chica (< 1 KiB) y un REQ honesto seguir rápido.

Uso: python3 banco/bench_eco.py
"""
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

GRANDE = "x" * 100_000


def medir(ws, mensaje, etiqueta):
    texto = json.dumps(mensaje)
    t0 = time.perf_counter()
    ws.enviar_texto(texto)
    r = ws.recibir()
    ms = (time.perf_counter() - t0) * 1000
    salida = len(json.dumps(r))
    print(f"{etiqueta}: entrada {len(texto)} B -> respuesta "
          f"{r[0]} de {salida} B en {ms:.1f} ms")
    return salida


def main():
    proc, url = arrancar_relay()
    try:
        ws = WsCliente(url)
        salidas = [
            medir(ws, [GRANDE], "tipo desconocido gigante"),
            medir(ws, ["REQ", GRANDE, {"kinds": [1]}], "REQ subId gigante"),
            medir(ws, ["COUNT", GRANDE, {"kinds": [1]}],
                  "COUNT queryId gigante"),
            medir(ws, ["NEG-OPEN", GRANDE, {"kinds": [1]}, ""],
                  "NEG-OPEN subId gigante"),
            medir(ws, ["REQ", "ok", {"#" + GRANDE: ["a"]}],
                  "REQ clave de filtro gigante"),
            medir(ws, ["EVENT", {"id": GRANDE}], "EVENT id gigante"),
            medir(ws, ["EVENT", {
                "id": GRANDE, "pubkey": "a" * 64, "created_at": 1,
                "kind": 1, "tags": [], "content": "", "sig": "b" * 128,
            }], "EVENT id gigante con forma de evento"),
        ]
        # Ráfaga dentro del rate limit (60): 50 tipos gigantes en
        # una conexión, cuánto tarda y cuántos bytes vuelven.
        honesto = WsCliente(url)
        t0 = time.perf_counter()
        total = 0
        for _ in range(50):
            ws.enviar_texto(json.dumps([GRANDE]))
            total += len(json.dumps(ws.recibir()))
        rafaga_s = time.perf_counter() - t0
        lat = []
        for i in range(10):
            t0 = time.perf_counter()
            honesto.enviar(["REQ", f"h{i}", {"kinds": [1], "limit": 1}])
            while honesto.recibir()[0] != "EOSE":
                pass
            lat.append((time.perf_counter() - t0) * 1000)
        print(f"ráfaga 50 rechazos gigantes: {rafaga_s * 1000:.0f} ms, "
              f"{total} B de respuesta total")
        print(f"REQ honesto tras la ráfaga: mediana "
              f"{statistics.median(lat):.2f} ms")
        assert max(salidas) < 1024, \
            f"eco sin acotar: respuesta de {max(salidas)} B"
        assert total < 50 * 1024, f"ráfaga devolvió {total} B"
        print("OK: ningún rechazo devuelve el texto gigante en eco")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
