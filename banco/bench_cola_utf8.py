"""Banco: la cola de salida cuenta bytes UTF-8, no caracteres.

El tope de cola por conexión (RELAY_COLA_SALIDA_BYTES) se
contaba con String.length (code units UTF-16): un evento con
contenido CJK ocupa 3 bytes UTF-8 por carácter, así que un
consumidor lento acumulaba ~3x el tope en bytes reales antes
de que el relay lo cortara (con emoji, 2x: 2 code units, 4
bytes). El nombre del tope dice bytes; tiene que contar bytes.

Escenario: tope de cola 4 MiB, lento con 20 suscripciones que
deja de leer, 6 eventos efímeros de 30.000 caracteres CJK
(90 KB UTF-8 cada uno, difundidos x20 = 1,8 MB por evento).
Contando caracteres: 6 x 600.000 = 3,6 M < 4 MiB, no se corta
y quedan ~10,8 MB encolados. Contando bytes: se corta al
tercer evento y lo encolado se descarta; al drenar solo sale
el buffer interno del socket.

Uso: python3 banco/bench_cola_utf8.py
"""
import json
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

TOPE = 4 * 1024 * 1024
SUBS = 20
EVENTOS = 6
CARACTERES = 30_000  # CJK: 3 bytes UTF-8 por carácter


def main():
    # Ping bien lejos: si no, en una VM cargada el lento (que no
    # lee ni responde pong) cae por ping y no por la cola.
    proc, url = arrancar_relay({"RELAY_COLA_SALIDA_BYTES": str(TOPE),
                                "RELAY_PING_SEGUNDOS": "3600"})
    try:
        lento = WsCliente(url)
        lento.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
        for i in range(SUBS):
            lento.enviar(["REQ", f"s{i}", {"kinds": [20001]}])
        for _ in range(SUBS):
            assert lento.recibir()[0] == "EOSE"
        # Desde acá el lento no lee nunca más.

        claves = Claves()
        publicador = WsCliente(url)
        for i in range(EVENTOS):
            ev = crear_evento(claves, f"{i:06d}" + "漢" * CARACTERES,
                              kind=20001)
            # JSON crudo en UTF-8 (como dart:io/navegador): con
            # json.dumps el CJK va escapado \uXXXX y el mensaje
            # pasa el tope de 128 Ki caracteres antes de difundir.
            publicador.enviar_texto(
                json.dumps(["EVENT", ev], ensure_ascii=False))
            m = publicador.recibir()
            assert m[0] == "OK" and m[2], m
        time.sleep(1)

        honesto = WsCliente(url)
        t0 = time.perf_counter()
        honesto.enviar(["REQ", "h", {"kinds": [1], "limit": 1}])
        assert honesto.recibir()[0] == "EOSE"
        print(f"REQ honesto tras la inundación: "
              f"{(time.perf_counter() - t0) * 1000:.0f} ms")

        # Drenar el lento: cuánto había encolado y si lo cortaron.
        # Con ventana de 4 KB el drenaje va a ~100 KB/s (silly
        # window) y se mide TCP, no la cola: 64 KB alcanza para
        # drenar rápido y sigue muy por debajo de lo difundido.
        lento.sock.settimeout(15)
        drenados = 0
        cortado = False
        try:
            while True:
                datos = lento.sock.recv(262144)
                if not datos:
                    cortado = True
                    break
                drenados += len(datos)
        except ConnectionResetError:
            cortado = True
        except socket.timeout:
            cortado = False
        esperado_mb = EVENTOS * SUBS * CARACTERES * 3 / 1048576
        print(f"tope cola {TOPE // 1048576} MiB, difundido al lento "
              f"{esperado_mb:.1f} MB UTF-8 "
              f"({EVENTOS * SUBS * CARACTERES / 1048576:.1f} M caracteres)")
        print(f"lento: {'cortado por el relay' if cortado else 'sigue conectado'}, "
              f"{drenados / 1048576:.1f} MB drenados al leer")
    finally:
        proc.kill()


if __name__ == "__main__":
    main()
