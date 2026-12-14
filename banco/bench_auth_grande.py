"""Inundación AUTH gigante: kind 22242 con contenido de ~110 KB.

El AUTH legítimo trae content vacío y dos tags (relay/challenge),
pero el relay no acotaba su tamaño: cada AUTH de 110 KB pagaba
jsonDecode + serializar + SHA-256 del contenido entero en el hilo
principal (validarSinFirma) antes de mirar siquiera el challenge,
y con challenge correcto además la Schnorr en el pool. Repetible
20 veces/s por conexión x100 conexiones por IP: el hash solo
satura el isolate y un REQ honesto espera detrás.

El frame WS se arma una vez por atacante y se reenvía tal cual:
enmascarar 110 KB en Python por envío taparía la medición.
"""
import json
import struct
import sys
import threading
import time

from claves import Claves
from evento import crear_evento
from relay_local import Cliente, arrancar_relay
from ws_cliente import WsCliente

CONEXIONES = 10
POR_CONEXION = 40  # bajo la ráfaga de 60 del rate limit
CONTENIDO = "x" * 110000


def frame(texto):
    datos = texto.encode()
    mascara = b"\x01\x02\x03\x04"
    cabeza = struct.pack("!BBQ", 0x81, 0x80 | 127, len(datos))
    enmascarado = bytes(b ^ mascara[i % 4] for i, b in enumerate(datos))
    return cabeza + mascara + enmascarado


def main():
    proc, url = arrancar_relay()
    try:
        normal = Cliente(url)
        t0 = time.time()
        normal.pedir({"kinds": [1], "limit": 1})
        print(f"EOSE sin inundación: {(time.time()-t0)*1000:.0f} ms")

        # Cada atacante pide su desafío y firma un AUTH gigante
        # con el challenge correcto: pasa todo chequeo barato y
        # el relay hashea los 110 KB en el hilo principal.
        atacantes = []
        for _ in range(CONEXIONES):
            ws = WsCliente(url)
            ws.enviar(["REQ", "auth", {"kinds": [1059]}])
            desafio = ws.recibir()[1]
            assert ws.recibir()[0] == "CLOSED"
            grande = crear_evento(
                Claves(), CONTENIDO, kind=22242,
                tags=[["relay", url], ["challenge", desafio]])
            atacantes.append((ws, frame(json.dumps(["AUTH", grande]))))

        def inundar(ws, crudo):
            for _ in range(POR_CONEXION):
                ws.sock.sendall(crudo)

        hilos = [threading.Thread(target=inundar, args=a)
                 for a in atacantes]
        t0 = time.time()
        for h in hilos:
            h.start()
        t1 = time.time()
        normal.pedir({"kinds": [1], "limit": 1})
        espera = (time.time() - t1) * 1000
        for h in hilos:
            h.join()
        oks = rechazos = 0
        for ws, _ in atacantes:
            ws.sock.settimeout(30)
            for _ in range(POR_CONEXION):
                m = ws.recibir()
                if m[0] == "OK" and m[2] is True:
                    oks += 1
                elif m[0] == "OK":
                    rechazos += 1
        total = (time.time() - t0) * 1000
        print(f"{CONEXIONES}x{POR_CONEXION} AUTH de 110 KB: "
              f"EOSE normal esperó {espera:.0f} ms, "
              f"drenaje total {total:.0f} ms, "
              f"aceptados {oks}, rechazados {rechazos}")
        # Ningún AUTH gigante autentica: el legítimo es chico.
        assert oks == 0, "un AUTH de 110 KB autenticó"
        assert rechazos == CONEXIONES * POR_CONEXION
        # Y el AUTH legítimo sigue andando.
        c = Cliente(url)
        c.desafiar()
        c.autenticar()
        print("AUTH legítimo OK")
    finally:
        proc.kill()


if __name__ == "__main__":
    sys.exit(main())
