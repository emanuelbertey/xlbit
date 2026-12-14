"""Inundación AUTH: firma válida pero challenge que no coincide.

El AUTH no debería costar una verificación Schnorr en el hilo
principal: el challenge/relay/vencimiento se miran antes (barato)
y la firma va al pool como en EVENT. Sin eso, 10 conexiones x 60
de ráfaga bloquean el isolate y un usuario normal espera su EOSE.
"""
import sys
import threading
import time

from claves import Claves
from evento import crear_evento
from relay_local import Cliente, arrancar_relay
from ws_cliente import WsCliente

CONEXIONES = 10
POR_CONEXION = 60  # ráfaga del rate limit


def main():
    proc, url = arrancar_relay()
    try:
        # Evento AUTH bien firmado, challenge inventado: nunca
        # autentica, pero hoy igual paga Schnorr antes de mirarlo.
        falso = crear_evento(Claves(), "", kind=22242,
                             tags=[["relay", url],
                                   ["challenge", "0" * 64]])
        normal = Cliente(url)
        # Calentar: EOSE sin inundación.
        t0 = time.time()
        normal.pedir({"kinds": [1], "limit": 1})
        print(f"EOSE sin inundación: {(time.time()-t0)*1000:.0f} ms")

        atacantes = [WsCliente(url) for _ in range(CONEXIONES)]
        # Cada atacante pide su desafío (REQ 1059): sin desafío
        # emitido el relay rechaza antes de verificar, el costo
        # aparece recién con desafío vivo y challenge ajeno.
        for ws in atacantes:
            ws.enviar(["REQ", "auth", {"kinds": [1059]}])
            assert ws.recibir()[0] == "AUTH"
            assert ws.recibir()[0] == "CLOSED"

        def inundar(ws):
            for _ in range(POR_CONEXION):
                ws.enviar(["AUTH", falso])

        hilos = [threading.Thread(target=inundar, args=(ws,))
                 for ws in atacantes]
        t0 = time.time()
        for h in hilos:
            h.start()
        # Usuario normal en plena inundación.
        t1 = time.time()
        normal.pedir({"kinds": [1], "limit": 1})
        espera = (time.time() - t1) * 1000
        for h in hilos:
            h.join()
        # Drenar respuestas y confirmar que ninguna autenticó.
        oks = 0
        for ws in atacantes:
            for _ in range(POR_CONEXION):
                m = ws.recibir()
                if m[0] == "OK" and m[2] is True:
                    oks += 1
        total = (time.time() - t0) * 1000
        print(f"{CONEXIONES}x{POR_CONEXION} AUTH falsos: "
              f"EOSE normal esperó {espera:.0f} ms, "
              f"drenaje total {total:.0f} ms, autenticados {oks}")
        assert oks == 0
        # Challenge correcto pero firma corrupta: rechaza el pool.
        c = Cliente(url)
        c.desafiar()
        malo = crear_evento(c.claves, "", kind=22242,
                            tags=[["relay", url],
                                  ["challenge", c.desafio]])
        malo["sig"] = "00" * 64
        c.ws.enviar(["AUTH", malo])
        m = c.ws.recibir()
        print(f"AUTH firma corrupta -> {m}")
        assert m[0] == "OK" and m[2] is False, m
        # Y el AUTH legítimo sigue andando.
        c.autenticar()
        print("AUTH legítimo OK")
    finally:
        proc.kill()


if __name__ == "__main__":
    sys.exit(main())
