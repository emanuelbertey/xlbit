"""Banco: memoria de un REQ grande con cliente que no lee.

Siembra 1.000 eventos kind 1 de ~90 KB directo en SQLite (la firma
no se re-verifica al servir) y un usuario Python pide
kinds[1] limit=1000 y deja de leer el socket. Si el handler
materializa los 1.000 textos (~90 MB) antes de mandar por tandas,
esa memoria queda retenida mientras el cliente no drena, aunque la
cola de salida esté acotada; rotando conexiones se multiplica.
Mide RSS del relay antes/después, que un REQ honesto sigue
respondiendo y que al drenar llegan los 1.000 EVENT + EOSE.

Uso: python3 banco/bench_req_memoria.py
"""
import hashlib
import os
import shutil
import socket
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_consumidor_lento import rss_relay_mb  # noqa: E402
from bench_req_count import arrancar  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

N_EVENTOS = 1000
TAMANO = 90_000


def sembrar(ruta_db):
    db = sqlite3.connect(ruta_db)
    # Sin triggers FTS: indexar trigramas de 86 MB tarda minutos y
    # deja una base de ~320 MB en /tmp; este banco no busca texto
    # (el relay recrea los triggers al abrir, sin rebuild).
    for (nombre,) in db.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"):
        db.execute(f"DROP TRIGGER {nombre}")
    pub = "ab" * 32
    filas = []
    for i in range(N_EVENTOS):
        eid = hashlib.sha256(f"grande-{i}".encode()).hexdigest()
        filas.append((eid, pub, 1700000000 + i, 1, "[]",
                      f"{i:06d}" + "x" * TAMANO, "cd" * 64, None))
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)", filas)
    db.commit()
    db.close()


T0=time.time()


def marca(msg):
    print(f"[{time.time()-T0:6.1f}s] {msg}", flush=True)


def main():
    # El cliente Python no responde pong mientras parsea frames
    # grandes: sin esto el ping de 30 s corta el drenaje (86 MB
    # parseados en Python puro tardan más que eso).
    os.environ.setdefault("RELAY_PING_SEGUNDOS", "600")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    tmp = tempfile.mkdtemp(prefix="banco_req_memoria_")
    proc = arrancar(puerto, tmp)  # crea el esquema
    proc.terminate()
    proc.wait(timeout=10)
    sembrar(os.path.join(tmp, "relay.db"))
    proc = arrancar(puerto, tmp)
    url = f"ws://127.0.0.1:{puerto}"
    try:
        # Calentar: un REQ chico honesto antes de medir RSS.
        honesto = WsCliente(url)
        honesto.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        honesto.enviar(["REQ", "h", {"kinds": [9999], "limit": 1}])
        assert honesto.recibir()[0] == "EOSE"
        honesto.enviar(["CLOSE", "h"])
        time.sleep(0.5)
        rss_antes = rss_relay_mb(proc)

        lento = WsCliente(url)
        # Sin achicar SO_RCVBUF: una ventana de 4 KB hace el
        # drenaje final de 86 MB eternamente lento (ACK demorado)
        # y no cambia lo medido, que es memoria del relay.
        lento.enviar(["REQ", "grande", {"kinds": [1], "limit": 1000}])
        # Desde acá el lento no lee: el REQ queda a mitad de camino.
        time.sleep(3)
        rss_despues = rss_relay_mb(proc)
        marca(f"eventos sembrados: {N_EVENTOS} x {TAMANO} B "
              f"({N_EVENTOS * TAMANO / 1048576:.0f} MB en el REQ)")
        marca(f"RSS relay: {rss_antes:.0f} MB -> {rss_despues:.0f} MB "
              f"({rss_despues - rss_antes:+.0f} MB) con el cliente sin leer")

        t0 = time.perf_counter()
        honesto.enviar(["REQ", "h", {"kinds": [9999], "limit": 1}])
        assert honesto.recibir()[0] == "EOSE"
        marca(f"REQ honesto durante: "
              f"{(time.perf_counter() - t0) * 1000:.0f} ms")

        # Drenaje crudo sin parsear JSON (86 MB en Python puro
        # tardan más que el ping): contar frames EVENT y el EOSE
        # en el flujo; el contenido sembrado no trae esas cadenas.
        lento.sock.settimeout(60)
        recibidos, pista, cola = 0, None, lento.buf
        while pista is None:
            datos = lento.sock.recv(262144)
            if not datos:
                raise ConnectionError("relay cerró drenando")
            trozo = cola + datos
            recibidos += trozo.count(b'["EVENT","grande"')
            if b'["EOSE","grande"' in trozo:
                pista = trozo.split(b'["EOSE","grande",')[1][:20]
            cola = trozo[-16:]
        marca(f"al drenar: {recibidos} EVENT + EOSE {pista}")
        assert recibidos == N_EVENTOS, recibidos
    finally:
        proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
