"""Inundación RPC NIP-86 con tokens NIP-98 de id válido y firma
basura distinta por pedido: cada uno pasa los chequeos baratos y
fuerza una verificación Schnorr. El token reclama la pubkey admin
(RELAY_ADMINS), así que ni el chequeo de admin lo frena: es el
peor caso. Mide cuánto tarda un REQ honesto por WS antes y
durante la inundación (la firma de EVENT y AUTH ya va al pool de
isolates; NIP-98 verificaba en el hilo principal).
"""
import base64
import hashlib
import http.client
import json
import os
import socket
import statistics
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay_local import Cliente, arrancar_relay  # noqa: E402

CUERPO = json.dumps({"method": "supportedmethods", "params": []}).encode()
PUBKEY = "ab" * 32


def token(url, n):
    tags = [["u", url], ["method", "POST"],
            ["payload", hashlib.sha256(CUERPO).hexdigest()],
            ["x", str(n)]]
    creado = int(time.time())
    serial = json.dumps([0, PUBKEY, creado, 27235, tags, ""],
                        separators=(",", ":"))
    ev = {"id": hashlib.sha256(serial.encode()).hexdigest(),
          "pubkey": PUBKEY, "created_at": creado, "kind": 27235,
          "tags": tags, "content": "", "sig": f"{n:0128x}"}
    return "Nostr " + base64.b64encode(json.dumps(ev).encode()).decode()


def latencias_req(cliente, n=15):
    # 15 REQ + 15 CLOSE por fase: más choca con el rate limit
    # por conexión (ráfaga 60, recarga 20/s).
    tiempos = []
    for _ in range(n):
        t0 = time.perf_counter()
        cliente.pedir({"kinds": [1], "limit": 1})
        tiempos.append((time.perf_counter() - t0) * 1000)
    return tiempos


def main():
    proc, url = arrancar_relay({"RELAY_ADMINS": PUBKEY})
    try:
        cliente = Cliente(url)
        # Sin NODELAY, el CLOSE de una vuelta y el REQ de la
        # siguiente pagan ~40 ms de Nagle y tapan el efecto.
        cliente.ws.sock.setsockopt(socket.IPPROTO_TCP,
                                   socket.TCP_NODELAY, 1)
        base = latencias_req(cliente)
        print(f"sin inundación: REQ mediana {statistics.median(base):.1f} ms "
              f"máx {max(base):.1f} ms (n={len(base)})")

        parar = threading.Event()
        conteos = [0] * 8
        rechazados = [0] * 8

        def inundar(i):
            host = url.removeprefix("ws://")
            conn = http.client.HTTPConnection(host, timeout=10)
            n = i * 10**9
            while not parar.is_set():
                n += 1
                try:
                    conn.request("POST", "/", body=CUERPO, headers={
                        "Content-Type": "application/nostr+json+rpc",
                        "Authorization": token(url, n)})
                    r = conn.getresponse()
                    r.read()
                    if r.status == 429:
                        rechazados[i] += 1
                    else:
                        conteos[i] += 1
                except OSError:
                    conn = http.client.HTTPConnection(host, timeout=10)

        hilos = [threading.Thread(target=inundar, args=(i,), daemon=True)
                 for i in range(8)]
        t0 = time.time()
        for h in hilos:
            h.start()
        time.sleep(1)  # que la inundación agarre ritmo
        durante = latencias_req(cliente)
        parar.set()
        for h in hilos:
            h.join(timeout=5)
        seg = time.time() - t0
        print(f"con inundación RPC: {sum(conteos)} POST 401 en {seg:.1f} s "
              f"({sum(conteos)/seg:.0f}/s), {sum(rechazados)} rechazados "
              f"429 por rate limit HTTP; REQ honesto mediana "
              f"{statistics.median(durante):.1f} ms máx {max(durante):.1f} ms "
              f"(n={len(durante)})")
        cliente.cerrar()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
