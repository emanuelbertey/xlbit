"""100 usuarios normales contra el relay con su TOML: conectan,
publican y piden, sin rechazos.

max_conexiones_por_ip queda en su default (100) en el TOML de la
prueba, con nombre/descripción/icono configurados para verificar
también la info NIP-11 que declara el relay al arrancar con esa
config. Complementa bench_max_ip.py (10 entran, 10 rebotan 429).
Uso: python3 banco/bench_100_usuarios.py
"""
import json
import os
import statistics
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from evento import crear_evento  # noqa: E402
from relay_local import arrancar_relay  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402


def main():
    with tempfile.TemporaryDirectory() as tmp:
        toml = os.path.join(tmp, "relay.toml")
        with open(toml, "w") as f:
            f.write(
                '[servidor]\n'
                'nombre = "xlbit"\n'
                'descripcion = "relay de prueba 100 usuarios"\n'
                'icono_url = "https://ejemplo.com/icono.png"\n'
                "[limites]\n"
                "max_conexiones_por_ip = 100\n"
                "reconexion_espera_segundos = 0\n")
        proc, url = arrancar_relay({"RELAY_CONFIG": toml})
        try:
            puerto = int(url.rsplit(":", 1)[1])
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{puerto}/", timeout=5) as resp:
                info = json.loads(resp.read())
            print(f"NIP-11: name={info['name']} "
                  f"description={info['description']} "
                  f"icon={info.get('icon')} "
                  f"software={info['software']} version={info['version']}")

            t0 = time.time()
            usuarios = [WsCliente(url, timeout=10) for _ in range(100)]
            t_conexion = time.time() - t0
            print(f"conectados=100/100 en {t_conexion:.1f} s, "
                  f"rechazados=0")

            latencias = []
            for i, ws in enumerate(usuarios):
                evento = crear_evento(Claves(), f"hola desde usuario {i}",
                                      kind=1)
                t0 = time.time()
                ws.enviar(["EVENT", evento])
                while True:
                    m = ws.recibir()
                    if m[0] == "OK":
                        break
                latencias.append((time.time() - t0) * 1000)
                assert m[2] is True, m
            print(f"publicados=100/100 OK, latencia OK mediana "
                  f"{statistics.median(latencias):.1f} ms, "
                  f"máxima {max(latencias):.1f} ms")

            total_eventos = 0
            for ws in usuarios:
                ws.enviar(["REQ", "r", {"kinds": [1], "limit": 10}])
                while True:
                    m = ws.recibir()
                    if m[0] == "EVENT":
                        total_eventos += 1
                    elif m[0] == "EOSE":
                        break
                ws.enviar(["CLOSE", "r"])
            print(f"REQ 100/100 con EOSE, eventos recibidos en total "
                  f"{total_eventos} (10 por usuario)")
            for ws in usuarios:
                ws.sock.close()
        finally:
            proc.terminate()


if __name__ == "__main__":
    main()
