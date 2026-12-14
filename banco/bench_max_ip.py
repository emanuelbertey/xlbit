"""Fuerza pedida por Emanuel: max_conexiones_por_ip=10 en el
TOML e intentar 20 conexiones WS simultáneas desde la misma IP.

Tienen que entrar 10 y las otras 10 rechazadas 429 antes del
upgrade; las de adentro siguen funcionando (EVENT+REQ honesto
durante el intento) y al cerrar una, una nueva puede entrar.
La espera de reconexión va en 0 acá: con enfriamiento activo la
IP quedaría marcada por el exceso y la nueva esperaría (eso lo
prueba test/config_relay_test.dart).
Uso: python3 banco/bench_max_ip.py
"""
import os
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402


def main():
    with tempfile.TemporaryDirectory() as tmp:
        toml = os.path.join(tmp, "relay.toml")
        with open(toml, "w") as f:
            f.write("[limites]\nmax_conexiones_por_ip = 10\n"
                    "reconexion_espera_segundos = 0\n")
        proc, url = arrancar_relay({"RELAY_CONFIG": toml})
        try:
            aceptadas, rechazadas = [], []
            for _ in range(20):
                try:
                    aceptadas.append(WsCliente(url, timeout=5))
                except ConnectionError as e:
                    rechazadas.append(str(e))
            codigos = [r.split("HTTP/1.1 ")[-1][:3] for r in rechazadas]
            print(f"intentos=20 aceptadas={len(aceptadas)} "
                  f"rechazadas={len(rechazadas)} códigos={set(codigos)}")

            # Honesto adentro durante el intento: publicar y pedir.
            claves = Claves()
            latencias = []
            for i in range(10):
                evento = crear_evento(claves, f"nota {i}", kind=1)
                t0 = time.time()
                aceptadas[0].enviar(["EVENT", evento])
                while True:
                    m = aceptadas[0].recibir()
                    if m[0] == "OK":
                        break
                latencias.append((time.time() - t0) * 1000)
                assert m[2] is True, m
            aceptadas[1].enviar(["REQ", "r1", {"kinds": [1], "limit": 5}])
            eventos = 0
            while True:
                m = aceptadas[1].recibir()
                if m[0] == "EVENT":
                    eventos += 1
                elif m[0] == "EOSE":
                    break
            print(f"honesto: 10 EVENT OK, REQ trajo {eventos} eventos, "
                  f"latencia OK mediana "
                  f"{statistics.median(latencias):.1f} ms")

            # Al cerrar una, una nueva entra.
            aceptadas[0].sock.close()
            time.sleep(0.3)
            nueva = WsCliente(url, timeout=5)
            print("tras cerrar una, la nueva entró: sí")
            nueva.sock.close()
            for ws in aceptadas[1:]:
                ws.sock.close()
            assert len(aceptadas) == 10 and len(rechazadas) == 10
            assert set(codigos) == {"429"}
        finally:
            proc.terminate()


if __name__ == "__main__":
    main()
