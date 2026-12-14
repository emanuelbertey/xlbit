"""Bench de difusión en vivo por WebSocket: muchos suscriptos,
cuatro publicadores (uno solo chocaba el rate-limit de 60 de
ráfaga entre calentamiento y medidos, y con n<50 el calentamiento
esperaba OK que nunca mandó). Mide cuánto tarda el relay en
aceptar N eventos
pre-firmados (pipeline) cuando cada uno se difunde a S
suscripciones con el mismo subId, y verifica que lleguen todas
las entregas. El OK sale antes de difundir, pero el relay procesa
un mensaje por vez: el OK del evento i+1 espera la difusión del i,
así que el tiempo total incluye el costo de difusión.

Uso: python3 banco/difusion_ws.py [suscriptos] [eventos] [bytes] [distintos]
Con `distintos` cada suscripto usa su propio subId (el caso real:
cada cliente elige el suyo), que es donde codificar el evento por
subId dolía (ver bench_difusion_subids.dart).
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402


def main():
    subs = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 150
    largo = int(sys.argv[3]) if len(sys.argv) > 3 else 1024
    distintos = len(sys.argv) > 4 and sys.argv[4] == "distintos"

    proc, url = arrancar_relay()
    try:
        recibidos = [0] * subs
        errores = []

        def escuchar(i, ws):
            try:
                while True:
                    m = ws.recibir()
                    if m[0] == "EVENT":
                        recibidos[i] += 1
            except (ConnectionError, OSError):
                pass
            except Exception as e:  # noqa: BLE001
                errores.append(f"sub{i}: {e}")

        conexiones = []
        for i in range(subs):
            ws = WsCliente(url)
            ws.enviar(["REQ", f"s{i}" if distintos else "s",
                       {"kinds": [1]}])
            while ws.recibir()[0] != "EOSE":
                pass
            conexiones.append(ws)
            threading.Thread(target=escuchar, args=(i, ws),
                             daemon=True).start()

        claves = Claves()
        relleno = "x" * largo
        pubs = [WsCliente(url) for _ in range(4)]

        def publicar(pub, eventos):
            for ev in eventos:
                pub.enviar(["EVENT", ev])
            for _ in eventos:
                m = pub.recibir()
                assert m[0] == "OK" and m[2] is True, m

        def en_paralelo(eventos):
            hilos = [threading.Thread(
                target=publicar, args=(pubs[k], eventos[k::4]))
                for k in range(4)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()

        # Calentamiento JIT del relay: 40 eventos no medidos.
        en_paralelo([crear_evento(claves, f"cal {i} {relleno}",
                                  tags=[["t", "difusion"]])
                     for i in range(40)])
        fin = time.time() + 30
        while sum(recibidos) < subs * 40 and time.time() < fin:
            time.sleep(0.01)
        for i in range(subs):
            recibidos[i] = 0
        # Los medidos van con created_at distinto: ids nuevos.
        eventos = [crear_evento(claves, f"{i} {relleno}",
                                tags=[["t", "difusion"]],
                                creado=1700000000 + i)
                   for i in range(n)]
        t0 = time.perf_counter()
        en_paralelo(eventos)
        t_ok = time.perf_counter() - t0

        fin = time.time() + 30
        while sum(recibidos) < subs * n and time.time() < fin:
            time.sleep(0.01)
        t_todo = time.perf_counter() - t0
        entregas = sum(recibidos)
        assert entregas == subs * n, f"entregas {entregas} != {subs * n}"
        assert not errores, errores
        print(f"difusión WS: {subs} subs × {n} eventos de ~{largo} B: "
              f"OKs en {t_ok * 1000:.0f} ms "
              f"({n / t_ok:.0f} ev/s, {t_ok / n * 1000:.2f} ms/ev), "
              f"{entregas} entregas en {t_todo * 1000:.0f} ms "
              f"({entregas / t_todo:.0f} entregas/s)")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
