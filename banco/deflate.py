"""Bomba permessage-deflate: dart:io acepta la extensión por
defecto y no acota lo descomprimido; el tope maxMensaje mira el
string ya inflado. Medido antes del arreglo (2026-12-13): un
frame de 65.233 bytes en el cable infló 64 MB en memoria y el RSS
del relay pasó de 254 a 386 MB con UN solo mensaje (el rate limit
no ayuda). Arreglo: upgrade WS con compressionOff en relay.dart.

Este banco verifica que la extensión ya no se negocia y que un
cliente normal sigue publicando/recibiendo OK.
"""
import base64
import os
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay  # noqa: E402


def main():
    proc, url = arrancar_relay()
    puerto = int(url.rsplit(":", 1)[1])
    try:
        s = socket.create_connection(("127.0.0.1", puerto), timeout=10)
        clave = base64.b64encode(os.urandom(16)).decode()
        s.sendall((
            f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{puerto}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {clave}\r\nSec-WebSocket-Version: 13\r\n"
            "Sec-WebSocket-Extensions: permessage-deflate; "
            "client_max_window_bits\r\n\r\n").encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            datos = s.recv(65536)
            assert datos, "conexión cerrada en handshake"
            resp += datos
        s.close()
        assert b" 101 " in resp.split(b"\r\n")[0], resp[:120]
        assert b"permessage-deflate" not in resp.lower(), (
            f"el relay negoció permessage-deflate: {resp!r}")
        print("handshake 101 sin permessage-deflate: OK")

        cliente = Cliente(url)
        evento = crear_evento(cliente.claves, "sin compresión igual anda")
        ok = cliente.publicar(evento)
        assert ok[0] == "OK" and ok[2] is True, ok
        print("cliente normal publica y recibe OK: OK")
    finally:
        proc.kill()
    print("deflate: PASA")


if __name__ == "__main__":
    main()
