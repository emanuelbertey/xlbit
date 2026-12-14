"""Banco: eventos con `created_at` muy futuro (pin de feed).

Sin tope de futuro, una nota kind 1 fechada en el año 9999 queda
primera en todo REQ `created_at DESC` para siempre: con `limit`
chico desplaza a las notas honestas recientes, y un reemplazable
(kind 0) futuro bloquea cualquier actualización posterior del
perfil (el guardado pierde contra el de fecha mayor). Mide por
WebSocket con usuarios Python: 20 notas honestas de ahora, 20
futuras y un REQ limit=20; más el perfil futuro contra su
actualización honesta.

Uso: python3 banco/bench_futuro.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

FUTURO = 253402300799  # 9999-12-31 23:59:59 UTC
NOTAS = 20


def publicar(ws, evento):
    ws.enviar(["EVENT", evento])
    m = ws.recibir()
    assert m[0] == "OK", m
    return m


def req(ws, sub, filtro):
    ws.enviar(["REQ", sub, filtro])
    eventos = []
    while True:
        m = ws.recibir()
        if m[0] == "EOSE":
            return eventos
        if m[0] == "EVENT":
            eventos.append(m[2])


def main():
    proc, url = arrancar_relay()
    try:
        honesto, spammer = Claves(), Claves()
        ws = WsCliente(url)
        for i in range(NOTAS):
            m = publicar(ws, crear_evento(honesto, f"nota honesta {i}"))
            assert m[2], m
        aceptadas = 0
        for i in range(NOTAS):
            m = publicar(ws, crear_evento(spammer, f"spam futuro {i}",
                                          creado=FUTURO - i))
            aceptadas += 1 if m[2] else 0
        eventos = req(ws, "feed", {"kinds": [1], "limit": NOTAS})
        futuras = sum(1 for e in eventos if e["created_at"] > time.time())
        print(f"futuras aceptadas: {aceptadas}/{NOTAS}; "
              f"REQ kinds[1] limit={NOTAS}: {futuras}/{len(eventos)} "
              f"futuras, {len(eventos) - futuras} honestas")

        # Reemplazable futuro contra actualización honesta.
        autor = Claves()
        m = publicar(ws, crear_evento(autor, '{"name":"futuro"}', kind=0,
                                      creado=FUTURO))
        futuro_ok = bool(m[2])
        m = publicar(ws, crear_evento(autor, '{"name":"actual"}', kind=0))
        perfiles = req(ws, "perfil",
                       {"kinds": [0], "authors": [autor.publica]})
        nombre = perfiles[0]["content"] if perfiles else "(ninguno)"
        print(f"perfil futuro aceptado: {futuro_ok}; actualización "
              f"honesta OK={m[2]} motivo={m[3]!r}; perfil servido: {nombre}")
        ws.sock.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
