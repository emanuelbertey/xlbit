"""Desafío AUTH NIP-42 re-emitido: no debe rotar ni regenerarse.

Cada REQ/COUNT/NEG-OPEN/EVENT que exige auth llamaba a
emitirDesafio, que generaba un desafío nuevo (Random.secure +
32 bytes a hex, ~60-90 us en el hilo principal) y pisaba el
anterior. Dos daños: un cliente sin autenticar cobra ese costo
20 veces/s por conexión (x100 conexiones por IP) pidiendo
kinds[1059], y el AUTH que el cliente honesto ya estaba
firmando con el primer desafío quedaba inválido si otra
suscripción suya disparaba un segundo desafío en el medio.
El desafío es por conexión y se reusa (limites.dart): se genera
una vez y se re-manda el mismo.
"""
import statistics
import sys
import threading
import time

from claves import Claves
from evento import crear_evento
from relay_local import Cliente, arrancar_relay
from ws_cliente import WsCliente

REPETICIONES = 50  # bajo la ráfaga de 60 mensajes/conexión
CONEXIONES = 10
POR_CONEXION = 60  # ráfaga del rate limit


def main():
    proc, url = arrancar_relay()
    try:
        # Una conexión pide 1059 muchas veces: desafíos y latencia.
        ws = WsCliente(url)
        desafios = []
        latencias = []
        for _ in range(REPETICIONES):
            t0 = time.time()
            ws.enviar(["REQ", "auth", {"kinds": [1059]}])
            m = ws.recibir()
            assert m[0] == "AUTH", m
            desafios.append(m[1])
            assert ws.recibir()[0] == "CLOSED"
            latencias.append((time.time() - t0) * 1000)
        distintos = len(set(desafios))
        print(f"{REPETICIONES} REQ kinds[1059] en una conexión: "
              f"{distintos} desafíos distintos, mediana "
              f"{statistics.median(latencias):.2f} ms/REQ")

        # El primer desafío sigue valiendo tras los demás REQ:
        # firmar con él autentica (antes la rotación lo invalidaba).
        claves = Claves()
        auth = crear_evento(claves, "", kind=22242,
                            tags=[["relay", url],
                                  ["challenge", desafios[0]]])
        ws.enviar(["AUTH", auth])
        m = ws.recibir()
        print(f"AUTH con el primer desafío tras {REPETICIONES} REQ -> {m}")
        assert m[0] == "OK" and m[2] is True, m
        assert distintos == 1, desafios
        ws.cerrar()

        # Inundación: 10 conexiones x 60 REQ que exigen auth,
        # usuario honesto en el medio.
        normal = Cliente(url)
        atacantes = [WsCliente(url) for _ in range(CONEXIONES)]

        def inundar(cliente):
            for _ in range(POR_CONEXION):
                cliente.enviar(["REQ", "auth", {"kinds": [1059]}])

        hilos = [threading.Thread(target=inundar, args=(c,))
                 for c in atacantes]
        t0 = time.time()
        for h in hilos:
            h.start()
        t1 = time.time()
        normal.pedir({"kinds": [1], "limit": 1})
        espera = (time.time() - t1) * 1000
        for h in hilos:
            h.join()
        for c in atacantes:
            vistos = set()
            for _ in range(POR_CONEXION):
                m = c.recibir()
                assert m[0] == "AUTH", m
                vistos.add(m[1])
                assert c.recibir()[0] == "CLOSED"
            assert len(vistos) == 1, vistos
            c.cerrar()
        total = (time.time() - t0) * 1000
        print(f"{CONEXIONES}x{POR_CONEXION} REQ auth-required: "
              f"EOSE normal esperó {espera:.0f} ms, "
              f"drenaje total {total:.0f} ms, 1 desafío por conexión")
        print("OK bench_desafio_auth")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
