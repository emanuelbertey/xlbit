"""Usuario simulado: clave propia, publica y lee por WS, mide."""
import threading
import time

from claves import Claves
from evento import crear_evento
from ws_cliente import WsCliente


class Usuario:
    def __init__(self, numero, url):
        self.numero = numero
        self.claves = Claves()
        self.ws = WsCliente(url)
        self.recibidos = []          # ids de eventos vistos por suscripción
        self.latencias_ok = []       # ms hasta el OK de cada publicación
        self.errores = []
        self._esperando_ok = {}
        self._eose = threading.Event()
        self._hilo = threading.Thread(target=self._escuchar, daemon=True)
        self._hilo.start()

    def _escuchar(self):
        try:
            while True:
                m = self.ws.recibir()
                if m[0] == "EVENT":
                    self.recibidos.append(m[2]["id"])
                elif m[0] == "EOSE":
                    self._eose.set()
                elif m[0] == "OK":
                    t0 = self._esperando_ok.pop(m[1], None)
                    if t0 is not None:
                        self.latencias_ok.append((time.perf_counter() - t0) * 1000)
                    if not m[2]:
                        self.errores.append(f"OK falso: {m}")
                elif m[0] in ("NOTICE", "CLOSED"):
                    self.errores.append(str(m))
        except (ConnectionError, OSError):
            pass
        except Exception as e:  # no morir en silencio en el banco
            self.errores.append(f"escuchar: {type(e).__name__}: {e}")

    def suscribir(self):
        self.ws.enviar(["REQ", f"sub{self.numero}", {"kinds": [1]}])
        if not self._eose.wait(10):
            self.errores.append("sin EOSE")

    def preparar(self, cantidad):
        # Firmar antes de medir: la firma Python pura es costo del
        # banco, no del relay, y no debe entrar en la latencia.
        self._eventos = [
            crear_evento(self.claves, f"usuario {self.numero} mensaje {i}",
                         tags=[["t", "banco"]])
            for i in range(cantidad)]

    def publicar(self, cantidad):
        for ev in self._eventos[:cantidad]:
            self._esperando_ok[ev["id"]] = time.perf_counter()
            self.ws.enviar(["EVENT", ev])

    def esperar(self, publicados, recibidos_esperados, timeout=30):
        fin = time.time() + timeout
        while time.time() < fin:
            if (len(self.latencias_ok) >= publicados
                    and len(set(self.recibidos)) >= recibidos_esperados):
                return True
            time.sleep(0.01)
        return False

    def cerrar(self):
        self.ws.cerrar()
