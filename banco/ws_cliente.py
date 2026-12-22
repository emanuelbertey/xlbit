"""Cliente WebSocket mínimo con socket stdlib (RFC 6455, texto)."""
import base64
import json
import os
import socket
import struct
from urllib.parse import urlparse


class WsCliente:
    def __init__(self, url, timeout=10):
        u = urlparse(url)
        self.sock = socket.create_connection(
            (u.hostname, u.port or 80), timeout=timeout)
        # Sin NODELAY, el CLOSE chico sin ACK frenaba el REQ
        # siguiente por Nagle hasta el ACK demorado del relay
        # (~41 ms medidos): se medía TCP, no el relay. Los
        # clientes reales (navegador, dart:io) lo desactivan.
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.buf = b""
        self.desafio = None  # desafío AUTH (NIP-42), llega al conectar
        clave = base64.b64encode(os.urandom(16)).decode()
        ruta = u.path or "/"
        self.sock.sendall((
            f"GET {ruta} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {clave}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode())
        respuesta = self._leer_hasta(b"\r\n\r\n")
        if b" 101 " not in respuesta.split(b"\r\n")[0]:
            raise ConnectionError(f"handshake WS rechazado: {respuesta[:120]}")
        self.sock.settimeout(None)  # timeout solo para conectar

    def _leer_hasta(self, marca):
        while marca not in self.buf:
            datos = self.sock.recv(65536)
            if not datos:
                raise ConnectionError("conexión cerrada en handshake")
            self.buf += datos
        corte = self.buf.index(marca) + len(marca)
        cabeza, self.buf = self.buf[:corte], self.buf[corte:]
        return cabeza

    def _exacto(self, n):
        while len(self.buf) < n:
            datos = self.sock.recv(65536)
            if not datos:
                raise ConnectionError("conexión cerrada")
            self.buf += datos
        salida, self.buf = self.buf[:n], self.buf[n:]
        return salida

    def enviar(self, mensaje):
        self.enviar_texto(json.dumps(mensaje))

    def enviar_texto(self, texto):
        # Texto ya codificado: json.dumps escapa lo no-ASCII como
        # \uXXXX (6 caracteres por carácter CJK), así que para
        # medir bytes UTF-8 reales hay que mandar el JSON crudo.
        datos = texto.encode()
        mascara = os.urandom(4)
        if len(datos) < 126:
            cabeza = struct.pack("!BB", 0x81, 0x80 | len(datos))
        elif len(datos) < 65536:
            cabeza = struct.pack("!BBH", 0x81, 0x80 | 126, len(datos))
        else:
            cabeza = struct.pack("!BBQ", 0x81, 0x80 | 127, len(datos))
        enmascarado = bytes(b ^ mascara[i % 4] for i, b in enumerate(datos))
        self.sock.sendall(cabeza + mascara + enmascarado)

    def recibir(self):
        """Devuelve el próximo mensaje JSON; responde ping con pong."""
        fragmentos = b""
        while True:
            b0, b1 = self._exacto(2)
            opcode, largo = b0 & 0x0F, b1 & 0x7F
            if largo == 126:
                largo = struct.unpack("!H", self._exacto(2))[0]
            elif largo == 127:
                largo = struct.unpack("!Q", self._exacto(8))[0]
            if b1 & 0x80:
                mascara = self._exacto(4)
            carga = self._exacto(largo)
            if b1 & 0x80:
                carga = bytes(b ^ mascara[i % 4] for i, b in enumerate(carga))
            if opcode == 9:  # ping -> pong
                self.sock.sendall(struct.pack("!BB", 0x8A, 0x80) + os.urandom(4))
                continue
            if opcode == 8:
                raise ConnectionError("relay cerró la conexión")
            if opcode in (0, 1, 2):
                fragmentos += carga
                if b0 & 0x80:  # FIN
                    m = json.loads(fragmentos)
                    if m[0] == "AUTH":
                        # Desafío al conectar (NIP-42): se guarda,
                        # no es respuesta a lo que se pidió.
                        self.desafio = m[1]
                        fragmentos = b""
                        continue
                    return m

    def cerrar(self):
        try:
            self.sock.sendall(struct.pack("!BB", 0x88, 0x80) + os.urandom(4))
            self.sock.close()
        except OSError:
            pass
