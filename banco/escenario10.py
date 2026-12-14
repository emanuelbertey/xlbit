"""Escenario completo: 10 usuarios Python contra el relay Dart.

Cada usuario: se suscribe kind 1, publica 5 notas, busca NIP-50,
cuenta NIP-45, se autentica NIP-42, se suscribe kind 1059 y manda
un DM NIP-17 real (gift wrap 1059, NIP-44/59) al siguiente.
Verifica que cada DM solo lo recibe/abre su destinatario
autenticado y que ningún otro lo ve ni con filtro amplio.
Benchmark: ev/s, latencia OK media/p50/p95/max, tiempos, errores.
La preparación (firmas + cifrado Python puro) se mide aparte y no
cuenta como relay.

Uso: python3 banco/escenario10.py [--url ws://127.0.0.1:7777]
"""
import argparse
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claves import Claves  # noqa: E402
from dm import abrir_dm, crear_dm  # noqa: E402
from evento import crear_evento  # noqa: E402
from ws_cliente import WsCliente  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N, NOTAS = 10, 5


def arrancar_relay():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    dart = os.path.expanduser("~/workspace/flutter/bin/dart")
    if not os.path.exists(dart):
        dart = "dart"
    tmp = tempfile.mkdtemp(prefix="banco_esc10_")
    proc = subprocess.Popen(
        [dart, "run", "bin/relay_nostr.dart", str(puerto),
         os.path.join(tmp, "relay.db"), os.path.join(tmp, "id.key")],
        cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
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


class Usuario:
    def __init__(self, numero, url):
        self.numero, self.url = numero, url
        self.claves = Claves()
        self.ws = WsCliente(url)
        self.mensajes = []
        self.cond = threading.Condition()
        self.latencias_ok = []
        self._ok_desde = {}
        self.errores = []
        threading.Thread(target=self._escuchar, daemon=True).start()

    def _escuchar(self):
        try:
            while True:
                m = self.ws.recibir()
                with self.cond:
                    self.mensajes.append(m)
                    if m[0] == "OK":
                        t0 = self._ok_desde.pop(m[1], None)
                        if t0 is not None:
                            self.latencias_ok.append(
                                (time.perf_counter() - t0) * 1000)
                        if not m[2]:
                            self.errores.append(f"OK falso {m}")
                    self.cond.notify_all()
        except (ConnectionError, OSError):
            pass
        except Exception as e:
            self.errores.append(f"escuchar {type(e).__name__}: {e}")

    def esperar(self, pred, timeout=30, desde=0):
        fin = time.time() + timeout
        with self.cond:
            while True:
                for m in self.mensajes[desde:]:
                    if pred(m):
                        return m
                if time.time() >= fin:
                    raise TimeoutError(f"u{self.numero} esperando; "
                                       f"últimos={self.mensajes[-3:]}")
                self.cond.wait(0.5)

    def eventos_sub(self, sub):
        with self.cond:
            return [m[2] for m in self.mensajes
                    if m[0] == "EVENT" and m[1] == sub]

    def req(self, sub, filtro):
        """REQ de una vez: devuelve eventos hasta EOSE (o CLOSED)."""
        with self.cond:
            desde = len(self.mensajes)
        self.ws.enviar(["REQ", sub, filtro])
        fin = self.esperar(
            lambda m: m[0] in ("EOSE", "CLOSED") and m[1] == sub,
            desde=desde)
        eventos = [m[2] for m in self.mensajes[desde:]
                   if m[0] == "EVENT" and m[1] == sub]
        if fin[0] == "EOSE":
            self.ws.enviar(["CLOSE", sub])
        return fin, eventos

    def publicar(self, evento):
        self._ok_desde[evento["id"]] = time.perf_counter()
        self.ws.enviar(["EVENT", evento])

    def contar(self, filtro):
        qid = f"count{self.numero}-{len(self.mensajes)}"
        with self.cond:
            desde = len(self.mensajes)
        self.ws.enviar(["COUNT", qid, filtro])
        m = self.esperar(lambda m: m[0] == "COUNT" and m[1] == qid,
                         desde=desde)
        assert m[2]["approximate"] is False, m
        return m[2]["count"]

    def autenticar(self):
        fin, _ = self.req(f"auth{self.numero}", {"kinds": [1059]})
        assert fin[0] == "CLOSED" and fin[2].startswith("auth-required:"), fin
        desafio = self.esperar(lambda m: m[0] == "AUTH")[1]
        ev = crear_evento(self.claves, "", kind=22242,
                          tags=[["relay", self.url],
                                ["challenge", desafio]])
        with self.cond:
            desde = len(self.mensajes)
        self.ws.enviar(["AUTH", ev])
        ok = self.esperar(lambda m: m[0] == "OK" and m[1] == ev["id"],
                          desde=desde)
        assert ok[2] is True, ok


def percentil(valores, p):
    o = sorted(valores)
    return o[min(len(o) - 1, int(p / 100 * len(o)))]


def correr(url):
    usuarios = [Usuario(i, url) for i in range(N)]
    t_prep = time.perf_counter()
    notas = [[crear_evento(u.claves, f"mate usuario {u.numero} nota {j}",
                           tags=[["t", "banco"]])
              for j in range(NOTAS)] for u in usuarios]
    dms = [crear_dm(u.claves, usuarios[(i + 1) % N].claves.publica,
                    f"secreto de {i} para {(i + 1) % N}")
           for i, u in enumerate(usuarios)]
    print(f"preparación banco (firmas+cifrado NIP-44, no es relay): "
          f"{time.perf_counter() - t_prep:.2f} s")

    # Suscripción viva kind 1 + publicación concurrente de notas.
    for u in usuarios:
        u.ws.enviar(["REQ", "notas", {"kinds": [1]}])
        u.esperar(lambda m: m[0] == "EOSE" and m[1] == "notas")
    barrera = threading.Barrier(N)
    t0 = time.perf_counter()

    def publicar_notas(u):
        barrera.wait()
        for ev in notas[u.numero]:
            u.publicar(ev)

    hilos = [threading.Thread(target=publicar_notas, args=(u,))
             for u in usuarios]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    for u in usuarios:
        u.esperar(lambda m, u=u: len({e["id"] for e in
                                      u.eventos_sub("notas")}) >= N * NOTAS)
    t_notas = time.perf_counter() - t0
    print(f"notas: {N * NOTAS} publicadas y recibidas por los {N} "
          f"en {t_notas:.2f} s ({N * NOTAS / t_notas:.0f} ev/s)")

    # NIP-50 + NIP-45 por usuario.
    t0 = time.perf_counter()
    for u in usuarios:
        fin, halladas = u.req(f"buscar{u.numero}", {"search": "MATE"})
        assert fin[0] == "EOSE" and len(halladas) == N * NOTAS, \
            (fin, len(halladas))
        assert u.contar({"kinds": [1]}) == N * NOTAS
        assert u.contar({"authors": [u.claves.publica]}) == NOTAS
    print(f"NIP-50 search + NIP-45 count x{N} usuarios: "
          f"{time.perf_counter() - t0:.2f} s, todos correctos")

    # NIP-42 + suscripción 1059 + DMs NIP-17 concurrentes.
    t0 = time.perf_counter()
    for u in usuarios:
        u.autenticar()
        u.ws.enviar(["REQ", "dm", {"kinds": [1059]}])
        u.esperar(lambda m: m[0] == "EOSE" and m[1] == "dm")
    print(f"NIP-42 auth x{N}: {time.perf_counter() - t0:.2f} s")
    barrera = threading.Barrier(N)
    t0 = time.perf_counter()

    def publicar_dm(u):
        barrera.wait()
        u.publicar(dms[u.numero])

    hilos = [threading.Thread(target=publicar_dm, args=(u,))
             for u in usuarios]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    for u in usuarios:
        u.esperar(lambda m, u=u: len(u.eventos_sub("dm")) >= 1)
    t_dm = time.perf_counter() - t0
    print(f"DM NIP-17: {N} gift wraps en {t_dm:.2f} s "
          f"({N / t_dm:.0f} ev/s)")

    # Cada DM: solo su destinatario, y abre con remitente correcto.
    for i, u in enumerate(usuarios):
        recibidos = u.eventos_sub("dm")
        assert len(recibidos) == 1, (i, len(recibidos))
        esperado = dms[(i - 1) % N]
        assert recibidos[0]["id"] == esperado["id"], i
        remitente, texto = abrir_dm(u.claves, recibidos[0])
        assert remitente == usuarios[(i - 1) % N].claves.publica
        assert texto == f"secreto de {(i - 1) % N} para {i}", texto
    print(f"DM: {N}/{N} recibidos solo por su destinatario y "
          f"descifrados (rumor 14 + sello 13 + wrap 1059)")

    # Privacidad: filtro amplio y COUNT de cada uno; anónimo aparte.
    ids_dm = {d["id"] for d in dms}
    for u in usuarios:
        fin, todos = u.req(f"amplio{u.numero}", {})
        vistos_dm = {e["id"] for e in todos if e["kind"] == 1059}
        assert vistos_dm == {dms[(u.numero - 1) % N]["id"]}, \
            (u.numero, vistos_dm)
        assert u.contar({"kinds": [1059]}) == 1
    anon = Usuario(99, url)
    fin, todos = anon.req("anon", {})
    assert not [e for e in todos if e["kind"] == 1059], todos
    fin, _ = anon.req("anon1059", {"kinds": [1059]})
    assert fin[0] == "CLOSED" and fin[2].startswith("auth-required:"), fin
    anon.ws.cerrar()
    print("privacidad: filtro amplio solo muestra el DM propio; "
          "anónimo ve 0 DM y 1059 le da auth-required")

    lat = [ms for u in usuarios for ms in u.latencias_ok]
    errores = [e for u in usuarios for e in u.errores]
    total_ev = N * NOTAS + N
    t_pub = t_notas + t_dm
    print(f"benchmark: {total_ev} eventos publicados "
          f"({N * NOTAS} notas + {N} DM) en {t_pub:.2f} s de "
          f"publicación = {total_ev / t_pub:.0f} ev/s")
    print(f"latencia OK ms: media={statistics.mean(lat):.1f} "
          f"p50={percentil(lat, 50):.1f} p95={percentil(lat, 95):.1f} "
          f"max={max(lat):.1f} (n={len(lat)})")
    print(f"errores: {len(errores)}" + (f" {errores[:3]}" if errores else ""))
    for u in usuarios:
        u.ws.cerrar()
    assert len(lat) == total_ev and not errores
    print("escenario 10 usuarios NIP-17/42/45/50: OK")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="relay ya corriendo; si no, se levanta uno")
    args = ap.parse_args()
    proc, url = (None, args.url) if args.url else arrancar_relay()
    if proc:
        print(f"relay Dart levantado en {url}")
    try:
        correr(url)
    finally:
        if proc:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
