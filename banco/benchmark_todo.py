"""Benchmark por todo: escenario completo contra el relay Dart.

N usuarios Python concurrentes (defecto 10): suscripciones vivas,
notas kind 1, chat C7 kind 9, artículos NIP-23 kind 30023 (v1+v2,
queda la última), búsqueda NIP-50, conteo NIP-45, auth NIP-42,
grupo NIP-29 privado/restringido (create 9007 + join 9021 + chat
kind 9 con h) y DM NIP-17 (gift wrap 1059 real NIP-44/59).
Todo pre-firmado: la preparación del banco se mide aparte y no
cuenta como relay. Reporta por fase y total: eventos/s, latencia
OK media/p50/p95/max, errores, y resta la línea base SQL
(banco/LINEA_BASE_SQL.md: guardar ≈0,56 ms/op tras WAL+transacción).

Uso: python3 banco/benchmark_todo.py [--usuarios 10]
     python3 banco/benchmark_todo.py --url ws://127.0.0.1:7777
"""
import argparse
import os
import statistics
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dm import abrir_dm, crear_dm  # noqa: E402
from escenario10 import Usuario, arrancar_relay, percentil  # noqa: E402
from evento import crear_evento  # noqa: E402

SQL_MS_POR_EVENTO = 0.56  # línea base: guardar lote a 10k, WAL+NORMAL
GRUPO = "benchmark-grupo"
CANAL = "benchmark-canal"


def rafaga(usuarios, eventos_por_usuario):
    """Todos publican a la vez; devuelve segundos hasta el último OK
    y hasta que cada suscripción viva recibió lo esperado se mide
    afuera, según la fase."""
    barrera = threading.Barrier(len(usuarios))

    def publicar(u):
        barrera.wait()
        for ev in eventos_por_usuario[u.numero]:
            u.publicar(ev)

    hilos = [threading.Thread(target=publicar, args=(u,))
             for u in usuarios]
    t0 = time.perf_counter()
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return t0


def esperar_oks(usuarios, cantidad_por_usuario):
    for u in usuarios:
        u.esperar(
            lambda m, u=u: len(u.latencias_ok) >= cantidad_por_usuario)


def esperar_recibidos(usuarios, sub, cantidad):
    for u in usuarios:
        u.esperar(
            lambda m, u=u: len({e["id"] for e in u.eventos_sub(sub)})
            >= cantidad)


def correr(url, n):
    usuarios = [Usuario(i, url) for i in range(n)]
    notas_n, chat_n, grupo_n = 5, 5, 3
    ahora = int(time.time())

    t_prep = time.perf_counter()
    notas = [[crear_evento(u.claves, f"mate benchmark usuario {u.numero} "
                           f"nota {j}", tags=[["t", "benchmark"]],
                           creado=ahora + j)
              for j in range(notas_n)] for u in usuarios]
    chats = [[crear_evento(u.claves, f"chat benchmark {u.numero}-{j}",
                           kind=9, tags=[["h", CANAL]],
                           creado=ahora + j)
              for j in range(chat_n)] for u in usuarios]
    articulos = []
    for u in usuarios:
        base = [["d", f"articulo-{u.numero}"],
                ["title", f"Artículo {u.numero}"],
                ["summary", "benchmark"],
                ["published_at", str(ahora)],
                ["t", "benchmark"]]
        articulos.append([
            crear_evento(u.claves, f"# Artículo {u.numero}\n\nv1 mate",
                         kind=30023, tags=base, creado=ahora),
            crear_evento(u.claves, f"# Artículo {u.numero}\n\nv2 mate",
                         kind=30023, tags=base, creado=ahora + 60),
        ])
    crear_grupo = crear_evento(
        usuarios[0].claves, "", kind=9007, creado=ahora,
        tags=[["h", GRUPO], ["name", "Benchmark"],
              ["private"], ["restricted"],
              ["supported_kinds", "9", "1"]])
    joins = [None] + [
        crear_evento(u.claves, "", kind=9021, creado=ahora + 1,
                     tags=[["h", GRUPO]]) for u in usuarios[1:]]
    grupo_chat = [[crear_evento(u.claves,
                                f"grupo benchmark {u.numero}-{j}",
                                kind=9, tags=[["h", GRUPO]],
                                creado=ahora + 2 + j)
                   for j in range(grupo_n)] for u in usuarios]
    dms = [crear_dm(u.claves, usuarios[(i + 1) % n].claves.publica,
                    f"secreto benchmark de {i}")
           for i, u in enumerate(usuarios)]
    print(f"preparación banco (firmas+cifrado NIP-44, no es relay): "
          f"{time.perf_counter() - t_prep:.2f} s")

    fases = {}

    # Suscripciones vivas: notas, chat canal, artículos.
    for u in usuarios:
        for sub, filtro in (
                ("notas", {"kinds": [1]}),
                ("chat", {"kinds": [9], "#h": [CANAL]}),
                ("articulos", {"kinds": [30023]})):
            u.ws.enviar(["REQ", sub, filtro])
            u.esperar(lambda m, s=sub: m[0] == "EOSE" and m[1] == s)

    publicados = 0
    t0 = rafaga(usuarios, [notas[i] + chats[i] + articulos[i]
                           for i in range(n)])
    por_usuario = notas_n + chat_n + 2
    esperar_oks(usuarios, por_usuario)
    esperar_recibidos(usuarios, "notas", n * notas_n)
    esperar_recibidos(usuarios, "chat", n * chat_n)
    esperar_recibidos(usuarios, "articulos", 2 * n)
    fases["notas+chat+artículos"] = time.perf_counter() - t0
    publicados += n * por_usuario
    print(f"notas+chat+artículos: {n * por_usuario} eventos "
          f"({n * notas_n} notas, {n * chat_n} chat, {2 * n} "
          f"artículos v1+v2) recibidos por los {n} en "
          f"{fases['notas+chat+artículos']:.2f} s "
          f"({n * por_usuario / fases['notas+chat+artículos']:.0f} ev/s)")

    # Búsqueda NIP-50 + conteo NIP-45 por usuario.
    t0 = time.perf_counter()
    for u in usuarios:
        fin, halladas = u.req(f"buscar{u.numero}",
                              {"kinds": [1], "search": "MATE"})
        assert fin[0] == "EOSE" and len(halladas) == n * notas_n, \
            (fin, len(halladas))
        assert u.contar({"kinds": [1]}) == n * notas_n
        assert u.contar({"kinds": [30023]}) == n  # solo última versión
        assert u.contar({"kinds": [9], "#h": [CANAL]}) == n * chat_n
    fases["búsqueda+conteo"] = time.perf_counter() - t0
    print(f"NIP-50 search + NIP-45 count x{n} usuarios: "
          f"{fases['búsqueda+conteo']:.2f} s, todos correctos")

    # Auth NIP-42 de todos (necesario para grupo privado y DM).
    t0 = time.perf_counter()
    for u in usuarios:
        u.autenticar()
    fases["auth"] = time.perf_counter() - t0
    print(f"NIP-42 auth x{n}: {fases['auth']:.2f} s")

    # Grupo NIP-29: admin crea, el resto join, suscripción y chat.
    t0 = time.perf_counter()
    usuarios[0].publicar(crear_grupo)
    esperar_oks(usuarios[:1], por_usuario + 1)
    for u in usuarios[1:]:
        u.publicar(joins[u.numero])
    esperar_oks(usuarios[1:], por_usuario + 1)
    publicados += n  # 1 create + (n-1) join
    for u in usuarios:
        u.ws.enviar(["REQ", "grupo", {"kinds": [9], "#h": [GRUPO]}])
        u.esperar(lambda m: m[0] == "EOSE" and m[1] == "grupo")
        u.ws.enviar(["REQ", "dm", {"kinds": [1059]}])
        u.esperar(lambda m: m[0] == "EOSE" and m[1] == "dm")
    fases["grupo create+join"] = time.perf_counter() - t0
    print(f"NIP-29 create+join x{n}: "
          f"{fases['grupo create+join']:.2f} s")

    t0 = rafaga(usuarios, grupo_chat)
    esperar_oks(usuarios, por_usuario + 1 + grupo_n)
    esperar_recibidos(usuarios, "grupo", n * grupo_n)
    fases["chat grupo"] = time.perf_counter() - t0
    publicados += n * grupo_n
    print(f"chat grupo NIP-29: {n * grupo_n} eventos recibidos por "
          f"los {n} miembros en {fases['chat grupo']:.2f} s "
          f"({n * grupo_n / fases['chat grupo']:.0f} ev/s)")
    assert usuarios[0].contar({"kinds": [9], "#h": [GRUPO]}) == \
        n * grupo_n
    anon = Usuario(99, url)
    fin, vistos = anon.req("anon-grupo", {"kinds": [9], "#h": [GRUPO]})
    assert vistos == [], vistos
    anon.ws.cerrar()
    print("privacidad grupo: anónimo ve 0 mensajes del grupo privado")

    # DM NIP-17 concurrentes, solo destinatario.
    t0 = rafaga(usuarios, [[dms[i]] for i in range(n)])
    esperar_oks(usuarios, por_usuario + 1 + grupo_n + 1)
    esperar_recibidos(usuarios, "dm", 1)
    fases["DM"] = time.perf_counter() - t0
    publicados += n
    print(f"DM NIP-17: {n} gift wraps en {fases['DM']:.2f} s "
          f"({n / fases['DM']:.0f} ev/s)")
    for i, u in enumerate(usuarios):
        recibidos = u.eventos_sub("dm")
        assert len(recibidos) == 1, (i, len(recibidos))
        remitente, texto = abrir_dm(u.claves, recibidos[0])
        assert remitente == usuarios[(i - 1) % n].claves.publica
        assert texto == f"secreto benchmark de {(i - 1) % n}", texto
    print(f"DM: {n}/{n} recibidos solo por su destinatario y "
          f"descifrados")

    lat = [ms for u in usuarios for ms in u.latencias_ok]
    errores = [e for u in usuarios for e in u.errores]
    t_pub = (fases["notas+chat+artículos"] + fases["grupo create+join"]
             + fases["chat grupo"] + fases["DM"])
    t_total = sum(fases.values())
    sql_s = publicados * SQL_MS_POR_EVENTO / 1000
    print(f"benchmark total: {publicados} eventos publicados por "
          f"{n} usuarios en {t_pub:.2f} s de publicación "
          f"= {publicados / t_pub:.0f} ev/s "
          f"(escenario completo {t_total:.2f} s con "
          f"búsqueda/conteo/auth)")
    print(f"línea base SQL restada: {publicados} x "
          f"{SQL_MS_POR_EVENTO} ms = {sql_s:.2f} s "
          f"({100 * sql_s / t_pub:.1f}% de la publicación); "
          f"sin SQL ≈ {publicados / max(t_pub - sql_s, 0.001):.0f} ev/s, "
          f"el resto es verificación Schnorr + difusión WS + cola")
    print(f"latencia OK ms: media={statistics.mean(lat):.1f} "
          f"p50={percentil(lat, 50):.1f} p95={percentil(lat, 95):.1f} "
          f"max={max(lat):.1f} (n={len(lat)})")
    print(f"errores: {len(errores)}"
          + (f" {errores[:3]}" if errores else ""))
    for u in usuarios:
        u.ws.cerrar()
    assert len(lat) == publicados and not errores, (len(lat), errores)
    print("benchmark por todo (notas/chat/artículos/grupo/DM/"
          "búsqueda/conteo/auth): OK")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--usuarios", type=int, default=10)
    ap.add_argument("--url", help="relay ya corriendo; si no, se levanta uno")
    args = ap.parse_args()
    proc, url = (None, args.url) if args.url else arrancar_relay()
    if proc:
        print(f"relay Dart levantado en {url}")
    try:
        correr(url, args.usuarios)
    finally:
        if proc:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
