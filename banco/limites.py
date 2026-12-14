"""Banco de abuso: límites del relay contra usuarios Python por WS.

Levanta el relay solo (SQLite e identidad temporales), o usa --url.
Un cliente abusivo intenta: evento firmado de ~200 KB, 30
suscripciones, REQ con 50 filtros, filtro con 5.000 autores,
inundación de 300 EVENT, POST RPC NIP-86 de 32 MiB sin auth,
130 conexiones de una IP y un cliente mudo sin pong.
Cada intento debe rechazarse (NOTICE/CLOSED) sin tumbar al relay:
después, un usuario normal publica y lee lo suyo. Mide el tiempo
de cada rechazo.

Uso:
  python3 banco/limites.py
  python3 banco/limites.py --url ws://127.0.0.1:7777
"""
import argparse
import http.client
import os
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def arrancar_relay():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    dart = os.path.expanduser("~/workspace/flutter/bin/dart")
    if not os.path.exists(dart):
        dart = "dart"
    tmp = tempfile.mkdtemp(prefix="banco_limites_")
    # Ping WS corto (defecto 30 s) para medir el corte del cliente
    # mudo sin esperar medio minuto; los clientes del banco que
    # leen responden pong en recibir().
    env = dict(os.environ, RELAY_PING_SEGUNDOS="3")
    proc = subprocess.Popen(
        [dart, "run", "bin/relay_nostr.dart", str(puerto),
         os.path.join(tmp, "relay.db"), os.path.join(tmp, "identidad.key")],
        cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        env=env)
    fin = time.time() + 60
    while time.time() < fin:
        try:
            with socket.create_connection(("127.0.0.1", puerto), timeout=1):
                return proc, f"ws://127.0.0.1:{puerto}"
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError(f"relay murió:\n{proc.stdout.read()}")
            time.sleep(0.2)
    proc.kill()
    raise RuntimeError("relay no levantó en 60 s")


def esperar(ws, tipos, timeout=15):
    """Lee hasta un mensaje de los tipos pedidos; devuelve (msg, ms)."""
    ws.sock.settimeout(timeout)
    t0 = time.perf_counter()
    try:
        while True:
            m = ws.recibir()
            if m[0] in tipos:
                return m, (time.perf_counter() - t0) * 1000
    finally:
        ws.sock.settimeout(None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="relay ya corriendo; si no, se levanta uno")
    args = ap.parse_args()
    proc = None
    url = args.url
    if not url:
        proc, url = arrancar_relay()
        print(f"relay Dart levantado en {url}")
    fallos = []
    try:
        abusivo = WsCliente(url)
        claves = Claves()

        # 1. Evento firmado gigante (~200 KB de contenido).
        grande = crear_evento(claves, "x" * 200_000)
        abusivo.enviar(["EVENT", grande])
        m, ms = esperar(abusivo, ("OK", "NOTICE"))
        rechazado = m[0] == "NOTICE" or (m[0] == "OK" and not m[2])
        print(f"evento 200 KB: {m[0]} {str(m[-1])[:70]} en {ms:.1f} ms "
              f"-> {'rechazado' if rechazado else 'ACEPTADO (mal)'}")
        if not rechazado:
            fallos.append("evento gigante aceptado")

        # 2. 30 suscripciones: las que pasen el tope deben dar CLOSED.
        eose = closed = 0
        t0 = time.perf_counter()
        for i in range(30):
            abusivo.enviar(["REQ", f"abuso{i}", {"kinds": [1], "limit": 1}])
        for _ in range(30):
            m, _ = esperar(abusivo, ("EOSE", "CLOSED"))
            if m[0] == "EOSE":
                eose += 1
            else:
                closed += 1
        ms = (time.perf_counter() - t0) * 1000
        print(f"30 suscripciones: {eose} EOSE + {closed} CLOSED en {ms:.1f} ms")
        if closed == 0:
            fallos.append("sin tope de suscripciones")

        # 3. REQ con 50 filtros.
        abusivo.enviar(["REQ", "muchosfiltros",
                        *[{"kinds": [1]} for _ in range(50)]])
        m, ms = esperar(abusivo, ("EOSE", "CLOSED"))
        print(f"REQ 50 filtros: {m[0]} {str(m[-1])[:70]} en {ms:.1f} ms")
        if m[0] != "CLOSED":
            fallos.append("REQ con 50 filtros aceptado")

        # 4. Filtro con 5.000 autores (SQL con 10.000 parámetros).
        abusivo.enviar(["REQ", "muchosautores",
                        {"authors": [f"{i:064x}" for i in range(5000)]}])
        # El mensaje mismo supera 128 KiB: puede caer por tamaño
        # (NOTICE) antes que por valores del filtro (CLOSED).
        m, ms = esperar(abusivo, ("EOSE", "CLOSED", "NOTICE"))
        print(f"filtro 5.000 autores: {m[0]} {str(m[-1])[:70]} en {ms:.1f} ms")
        if m[0] == "EOSE":
            fallos.append("filtro con 5.000 autores aceptado")
        abusivo.cerrar()

        # 5. Inundación: 300 EVENT en una conexión. Sin rate limit
        # se procesaban los 300 en 0,97 s y un usuario normal
        # esperaba 926 ms; con cubeta (ráfaga 60 + 20/s) el resto
        # se rechaza sin verificar firma. El aviso rate-limited
        # tiene tope de 1/s: sin él, 20.000 mensajes inundados
        # generaron 19.929 NOTICE; ahora el resto cae en silencio,
        # así que se lee hasta 1,5 s sin respuestas.
        inundador = WsCliente(url)
        ev = crear_evento(claves, "inundación")
        t0 = time.perf_counter()
        for _ in range(300):
            inundador.enviar(["EVENT", ev])
        ok = rate = 0
        inundador.sock.settimeout(1.5)
        try:
            while True:
                m = inundador.recibir()
                if m[0] == "OK":
                    ok += 1
                elif str(m[1]).startswith("rate-limited"):
                    rate += 1
        except (socket.timeout, TimeoutError):
            pass
        ms = (time.perf_counter() - t0) * 1000
        print(f"inundación 300 EVENT: {ok} OK + {rate} avisos "
              f"rate-limited en {ms:.0f} ms")
        if rate == 0 or rate > 5 or ok >= 300:
            fallos.append("inundación sin rate limit o aviso sin tope")
        inundador.cerrar()

        # 6. RPC NIP-86 con cuerpo gigante sin auth: el cuerpo se
        # lee para hashear el payload NIP-98, así que sin tope se
        # acumulaba entero en memoria antes del 401 (medido: POST
        # de 32 MiB, 2.238 ms, RSS 259 -> 758 MB). Con tope de
        # 128 KiB debe dar 413 (o cortar la conexión al responder
        # sin leer el resto) y el RSS no debe dispararse.
        def rss_kb():
            if not proc:
                return None
            try:
                with open(f"/proc/{proc.pid}/status") as f:
                    for linea in f:
                        if linea.startswith("VmRSS"):
                            return int(linea.split()[1])
            except OSError:
                return None
            return None

        puerto = int(url.rsplit(":", 1)[1])
        rss_antes = rss_kb()
        t0 = time.perf_counter()
        estado = None
        conn = http.client.HTTPConnection("127.0.0.1", puerto, timeout=30)
        try:
            conn.request("POST", "/", body=b"x" * (32 * 1024 * 1024),
                         headers={"Content-Type":
                                  "application/nostr+json+rpc"})
            resp = conn.getresponse()
            resp.read()
            estado = resp.status
        except (ConnectionResetError, BrokenPipeError):
            estado = "corte"  # respondió 413 y cerró sin leer el resto
        finally:
            conn.close()
        ms = (time.perf_counter() - t0) * 1000
        time.sleep(0.3)
        rss_despues = rss_kb()
        delta = (rss_despues - rss_antes) // 1024 \
            if rss_antes and rss_despues else None
        print(f"RPC 32 MiB sin auth: HTTP {estado} en {ms:.0f} ms, "
              f"RSS {rss_antes // 1024 if rss_antes else '?'} -> "
              f"{rss_despues // 1024 if rss_despues else '?'} MB "
              f"(delta {delta} MB)")
        if estado not in (413, "corte"):
            fallos.append(f"RPC gigante sin tope (HTTP {estado})")
        if delta is not None and delta > 64:
            fallos.append(f"RPC gigante infló el RSS +{delta} MB")

        # 7. Tope de conexiones por IP: rate limit y suscripciones
        # son por conexión, así que sin tope se multiplican
        # abriendo conexiones (antes: 250/250 aceptadas de una IP
        # en 313 ms). Tope 100/IP: de 130 intentos entran <=100.
        time.sleep(0.5)  # que el relay procese los cierres previos
        abiertas = []
        rechazadas = 0
        t0 = time.perf_counter()
        for _ in range(130):
            try:
                abiertas.append(WsCliente(url))
            except Exception:  # noqa: BLE001 - handshake 429
                rechazadas += 1
        ms = (time.perf_counter() - t0) * 1000
        print(f"130 conexiones misma IP: {len(abiertas)} aceptadas, "
              f"{rechazadas} rechazadas en {ms:.0f} ms")
        if len(abiertas) > 100 or rechazadas < 25:
            fallos.append("sin tope de conexiones por IP")
        for c in abiertas:
            c.cerrar()
        time.sleep(0.5)  # liberar lugares para el usuario normal

        # 8. Cliente mudo: handshake crudo, se suscribe y no lee
        # ni responde pong (desapareció sin FIN). Sin ping WS
        # retenía cupo y suscripciones para siempre (medido:
        # seguía conectado a los 8 s sin recibir ni un ping).
        # Con ping cada 3 s en este banco, el relay lo corta en
        # ~2 intervalos.
        import base64 as _b64
        import json as _json
        import struct as _struct
        mudo = socket.create_connection(("127.0.0.1", puerto), timeout=10)
        clave = _b64.b64encode(os.urandom(16)).decode()
        mudo.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{puerto}\r\n"
                      "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {clave}\r\n"
                      "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += mudo.recv(65536)
        datos = _json.dumps(["REQ", "muerto", {"kinds": [1]}]).encode()
        mascara = os.urandom(4)
        mudo.sendall(_struct.pack("!BB", 0x81, 0x80 | len(datos)) + mascara +
                     bytes(b ^ mascara[i % 4] for i, b in enumerate(datos)))
        mudo.settimeout(0.5)
        t0 = time.perf_counter()
        opcodes = []
        cerrado_en = None
        # Relay propio: ping 3 s; externo (--url): defecto 30 s.
        while time.perf_counter() - t0 < (12 if proc else 70):
            try:
                d = mudo.recv(65536)
            except socket.timeout:
                continue
            if not d:
                cerrado_en = time.perf_counter() - t0
                break
            opcodes.append(d[0] & 0x0F)
            if 8 in opcodes:
                cerrado_en = time.perf_counter() - t0
                break
        mudo.close()
        print(f"cliente mudo sin pong: ping={9 in opcodes} "
              f"cerrado_en={cerrado_en and round(cerrado_en, 2)} s")
        if cerrado_en is None or 9 not in opcodes:
            fallos.append("cliente mudo sin pong no cortado")
        time.sleep(0.5)  # liberar el cupo del mudo

        # 9. El relay sigue vivo para un usuario normal.
        normal = WsCliente(url)
        claves2 = Claves()
        ev = crear_evento(claves2, "hola normal tras el abuso")
        t0 = time.perf_counter()
        normal.enviar(["EVENT", ev])
        m, _ = esperar(normal, ("OK",))
        ms_ok = (time.perf_counter() - t0) * 1000
        normal.enviar(["REQ", "lectura", {"authors": [claves2.publica]}])
        m2, _ = esperar(normal, ("EVENT", "EOSE"))
        print(f"usuario normal: OK={m[2]} en {ms_ok:.1f} ms, "
              f"lectura={m2[0]}")
        if not m[2] or m2[0] != "EVENT" or m2[2]["id"] != ev["id"]:
            fallos.append("usuario normal no pudo publicar/leer")
        normal.cerrar()
    finally:
        if proc:
            proc.terminate()
    if fallos:
        print("FALLOS:", "; ".join(fallos))
        sys.exit(1)
    print("límites OK: abuso rechazado y relay sano")


if __name__ == "__main__":
    main()
