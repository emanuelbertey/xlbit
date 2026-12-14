"""Primer escenario: N usuarios en paralelo contra el relay Dart.

Cada usuario se suscribe, todos publican a la vez y cada uno debe
recibir los eventos de todos. Reporta latencia OK, throughput y
concurrencia con números reales.

Uso:
  python3 banco/escenario.py                 # levanta el relay Dart solo
  python3 banco/escenario.py --usuarios 50 --mensajes 20
  python3 banco/escenario.py --url ws://127.0.0.1:7777   # relay ya corriendo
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
from usuario import Usuario  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def arrancar_relay(puerto):
    dart = os.path.expanduser("~/workspace/flutter/bin/dart")
    if not os.path.exists(dart):
        dart = "dart"
    db = os.path.join(tempfile.mkdtemp(prefix="banco_relay_"), "relay.db")
    proc = subprocess.Popen(
        [dart, "run", "bin/relay_nostr.dart", str(puerto), db],
        cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    fin = time.time() + 60
    while time.time() < fin:
        try:
            with socket.create_connection(("127.0.0.1", puerto), timeout=1):
                return proc
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError(f"relay murió:\n{proc.stdout.read()}")
            time.sleep(0.2)
    proc.kill()
    raise RuntimeError("relay no levantó en 60 s")


def percentil(valores, p):
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(p / 100 * len(ordenados)))]


def correr(url, n_usuarios, n_mensajes):
    usuarios = [Usuario(i, url) for i in range(n_usuarios)]
    for u in usuarios:
        u.suscribir()
    t_firma = time.perf_counter()
    hilos_firma = [threading.Thread(target=u.preparar, args=(n_mensajes,))
                   for u in usuarios]
    for h in hilos_firma:
        h.start()
    for h in hilos_firma:
        h.join()
    print(f"firma previa en el banco (no cuenta como relay): "
          f"{time.perf_counter() - t_firma:.2f} s")
    total = n_usuarios * n_mensajes
    barrera = threading.Barrier(n_usuarios)

    def publicar(u):
        barrera.wait()
        u.publicar(n_mensajes)

    hilos = [threading.Thread(target=publicar, args=(u,)) for u in usuarios]
    t0 = time.perf_counter()
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    t_publicado = time.perf_counter() - t0
    # Espera en paralelo con un solo deadline, no 30 s por usuario.
    fin = time.time() + 60
    while time.time() < fin and not all(
            len(u.latencias_ok) >= n_mensajes
            and len(set(u.recibidos)) >= total for u in usuarios):
        time.sleep(0.02)
    completos = sum(
        len(u.latencias_ok) >= n_mensajes
        and len(set(u.recibidos)) >= total for u in usuarios)
    for u in usuarios:
        if len(set(u.recibidos)) < total or len(u.latencias_ok) < n_mensajes:
            print(f"  usuario {u.numero}: OK {len(u.latencias_ok)}/{n_mensajes}"
                  f" recibidos {len(set(u.recibidos))}/{total}"
                  f" errores={u.errores[:2]}")
    t_total = time.perf_counter() - t0
    lat = [ms for u in usuarios for ms in u.latencias_ok]
    errores = [e for u in usuarios for e in u.errores]
    for u in usuarios:
        u.cerrar()
    print(f"usuarios={n_usuarios} mensajes/usuario={n_mensajes} "
          f"eventos={total}")
    print(f"publicación (envío): {t_publicado:.2f} s  "
          f"({total / t_publicado:.0f} ev/s enviados)")
    print(f"hasta recibir todos: {t_total:.2f} s  "
          f"({total / t_total:.0f} ev/s confirmados+difundidos)")
    if lat:
        print(f"latencia OK ms: media={statistics.mean(lat):.1f} "
              f"p50={percentil(lat, 50):.1f} p95={percentil(lat, 95):.1f} "
              f"max={max(lat):.1f}  (n={len(lat)})")
    else:
        print("latencia OK: sin respuestas")
    print(f"usuarios que recibieron los {total} eventos: "
          f"{completos}/{n_usuarios}")
    print(f"errores: {len(errores)}" + (f" {errores[:3]}" if errores else ""))
    return completos == n_usuarios and not errores and len(lat) == total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--usuarios", type=int, default=20)
    ap.add_argument("--mensajes", type=int, default=10)
    ap.add_argument("--url", help="relay ya corriendo; si no, se levanta uno")
    args = ap.parse_args()
    proc = None
    url = args.url
    if not url:
        puerto = puerto_libre()
        proc = arrancar_relay(puerto)
        url = f"ws://127.0.0.1:{puerto}"
        print(f"relay Dart levantado en {url}")
    try:
        ok = correr(url, args.usuarios, args.mensajes)
    finally:
        if proc:
            proc.terminate()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
