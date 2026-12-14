"""Muchas pubkeys autenticadas en UNA conexión (NIP-42).

El desafío de la conexión no vence y se reusa: sin tope, una
conexión autentica claves nuevas a 20/s para siempre (ráfaga 60).
Cada pubkey queda en el conjunto `autenticados` y cada
REQ/COUNT/NEG-OPEN lo ordena y lo une como clave de cache de
grupos ocultos y arma un `IN (?, ...)` con 2 parámetros por
pubkey en el portón de privados: el costo por pedido y la
memoria crecen sin techo con la antigüedad de la conexión.

Acá: 40 AUTH de claves distintas en una conexión (dentro de la
ráfaga), re-AUTH de la primera y latencia de REQ después.
Con el tope, entran 16, el resto se rechaza sin verificar firma
y re-autenticar una ya autenticada sigue andando.
"""
import statistics
import sys
import time

from claves import Claves
from evento import crear_evento
from relay_local import Cliente, arrancar_relay

TOTAL = 40
TOPE = 16


def req_ms(cliente):
    tiempos = []
    for _ in range(3):
        t0 = time.time()
        cliente.ws.enviar(["REQ", "q", {"kinds": [1], "limit": 1}])
        while True:
            m = cliente.ws.recibir()
            if m[0] == "EOSE":
                break
            assert m[0] == "EVENT", m
        tiempos.append((time.time() - t0) * 1000)
    return statistics.median(tiempos)


def main():
    proc, url = arrancar_relay()
    try:
        # Usuario normal: 1 pubkey autenticada.
        normal = Cliente(url)
        normal.desafiar()
        normal.autenticar()
        print(f"REQ con 1 autenticada: {req_ms(normal):.2f} ms mediana")

        atacante = Cliente(url)
        desafio = atacante.desafiar()
        # Pre-firmar: la firma del banco no cuenta como relay.
        eventos = [
            crear_evento(Claves(), "", kind=22242,
                         tags=[["relay", url], ["challenge", desafio]])
            for _ in range(TOTAL)
        ]
        aceptadas = rechazadas = 0
        t0 = time.time()
        for ev in eventos:
            atacante.ws.enviar(["AUTH", ev])
            m = atacante.ws.recibir()
            assert m[0] == "OK" and m[1] == ev["id"], m
            if m[2] is True:
                aceptadas += 1
            else:
                rechazadas += 1
                ultimo = m[3]
        total_ms = (time.time() - t0) * 1000
        print(f"{TOTAL} AUTH distintas en 1 conexión: "
              f"{aceptadas} aceptadas, {rechazadas} rechazadas "
              f"en {total_ms:.0f} ms")
        if rechazadas:
            print(f"  motivo del rechazo: {ultimo}")
        print(f"REQ tras los AUTH: {req_ms(atacante):.2f} ms mediana")
        # Re-autenticar una ya autenticada no consume cupo nuevo.
        atacante.ws.enviar(["AUTH", eventos[0]])
        m = atacante.ws.recibir()
        print(f"re-AUTH de la primera -> {m}")
        assert m[0] == "OK" and m[2] is True, m
        assert aceptadas == TOPE, f"aceptadas {aceptadas} != tope {TOPE}"
        assert rechazadas == TOTAL - TOPE
        print("bench_auth_muchas: OK")
    finally:
        proc.kill()


if __name__ == "__main__":
    sys.exit(main())
