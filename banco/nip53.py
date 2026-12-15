"""Banco Python NIP-53 actividades en vivo contra el relay Dart.

Ana publica un 30311 completo (title/image/t/streaming/
starts/status live/conteos/relays/pinned/participantes con
rol y prueba; llega en vivo) y lo cierra ended con el mismo
d (reemplaza), Beto abre espacio 30312 y sala 30313 por a,
Carla chatea 1311 por a y marca presencia 10312 hand 1 que
reemplaza la anterior. Se consulta por #a/#d. Rechazos:
sin d, status roto, ends antes que starts, conteo que
supera, relays roto, pinned roto, participante sin rol/
prueba rota/repetido, chat sin a/vacío, presencia hand
roto, sala con a que no es 30312. NIP-11 declara 53
(con 65/66 declarados).

Uso: python3 banco/nip53.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, carla, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())
        coord_vivo = f"30311:{ana.claves.publica}:charla-1"
        coord_espacio = f"30312:{beto.claves.publica}:sala-general"

        lector.ws.enviar(["REQ", "vivos", {"kinds": [30311]}])
        assert lector.ws.recibir()[0] == "EOSE"

        vivo = crear_evento(
            ana.claves, "", kind=30311, creado=ahora,
            tags=[
                ["d", "charla-1"],
                ["title", "Charla de relay"],
                ["summary", "Cómo anda ndart"],
                ["image", "https://example.com/portada.jpg"],
                ["t", "nostr"],
                ["streaming", "https://example.com/vivo.m3u8"],
                ["starts", str(ahora)],
                ["status", "live"],
                ["current_participants", "3"],
                ["total_participants", "10"],
                ["relays", "wss://relay.example.com",
                 "ws://127.0.0.1:7777"],
                ["pinned", "a" * 64],
                ["p", ana.claves.publica, "", "Host"],
                ["p", beto.claves.publica,
                 "wss://relay.example.com", "Speaker", "b" * 128],
            ])
        assert ana.publicar(vivo)[2] is True
        en_vivo = lector.ws.recibir()
        assert en_vivo[0] == "EVENT" and en_vivo[2]["id"] == vivo["id"]
        print("  en vivo 30311: OK")
        lector.ws.enviar(["CLOSE", "vivos"])

        cierre = crear_evento(
            ana.claves, "", kind=30311, creado=ahora + 10,
            tags=[
                ["d", "charla-1"],
                ["title", "Charla de relay"],
                ["t", "nostr"],
                ["recording", "https://example.com/grabacion.mp4"],
                ["starts", str(ahora)],
                ["ends", str(ahora + 3600)],
                ["status", "ended"],
                ["p", ana.claves.publica, "", "Host"],
            ])
        assert ana.publicar(cierre)[2] is True
        evs, _ = lector.pedir({"kinds": [30311], "#d": ["charla-1"]})
        assert {e["id"] for e in evs} == {cierre["id"]}, evs
        print("  reemplazo por d: solo queda el cierre")

        espacio = crear_evento(
            beto.claves, "", kind=30312, creado=ahora + 20,
            tags=[
                ["d", "sala-general"],
                ["room", "Sala general"],
                ["status", "open"],
                ["service", "https://meet.example.com"],
                ["endpoint", "wss://meet.example.com/ws"],
                ["p", beto.claves.publica, "", "Owner"],
            ])
        assert beto.publicar(espacio)[2] is True
        sala = crear_evento(
            beto.claves, "", kind=30313, creado=ahora + 21,
            tags=[
                ["d", "mesa-1"],
                ["a", coord_espacio, "wss://relay.example.com", "root"],
                ["title", "Mesa 1"],
                ["status", "open"],
                ["p", beto.claves.publica, "", "Host"],
                ["p", carla.claves.publica, "", "Speaker"],
            ])
        assert beto.publicar(sala)[2] is True

        chat = crear_evento(
            carla.claves, "¡Buenas! Llego justo", kind=1311,
            creado=ahora + 30,
            tags=[["a", coord_vivo, "wss://relay.example.com"],
                  ["p", ana.claves.publica]])
        assert carla.publicar(chat)[2] is True
        presencia1 = crear_evento(
            carla.claves, "", kind=10312, creado=ahora + 31,
            tags=[["a", coord_espacio], ["hand", "0"]])
        assert carla.publicar(presencia1)[2] is True
        presencia2 = crear_evento(
            carla.claves, "", kind=10312, creado=ahora + 32,
            tags=[["a", coord_espacio], ["hand", "1"],
                  ["muted", "0"], ["onstage", "1"]])
        assert carla.publicar(presencia2)[2] is True
        evs, _ = lector.pedir(
            {"kinds": [10312], "authors": [carla.claves.publica]})
        assert {e["id"] for e in evs} == {presencia2["id"]}, evs
        print("  presencia 10312 reemplaza: solo hand=1")

        evs, _ = lector.pedir({"kinds": [1311], "#a": [coord_vivo]})
        assert {e["id"] for e in evs} == {chat["id"]}, evs
        print("  filtro #a del chat: OK")

        base = [["d", "rota"], ["title", "Rota"],
                ["status", "planned"], ["starts", str(ahora)],
                ["p", ana.claves.publica, "", "Host"]]
        invalidos = [
            ("sin d", 30311, "", base[1:]),
            ("status roto", 30311, "",
             [t if t[0] != "status" else ["status", "abierto"]
              for t in base]),
            ("ends antes que starts", 30311, "",
             base + [["ends", str(ahora - 10)]]),
            ("actual supera total", 30311, "",
             base + [["current_participants", "11"],
                     ["total_participants", "10"]]),
            ("relays roto", 30311, "",
             base + [["relays", "https://relay.example.com"]]),
            ("pinned roto", 30311, "", base + [["pinned", "xyz"]]),
            ("participante sin rol", 30311, "",
             base + [["p", beto.claves.publica,
                      "wss://relay.example.com"]]),
            ("participante prueba rota", 30311, "",
             base + [["p", beto.claves.publica, "", "Speaker", "xyz"]]),
            ("participante repetido", 30311, "",
             base + [["p", ana.claves.publica, "", "Speaker"]]),
            ("chat sin a", 1311, "hola",
             [["p", ana.claves.publica]]),
            ("chat vacío", 1311, "  ", [["a", coord_vivo]]),
            ("presencia hand roto", 10312, "",
             [["a", coord_espacio], ["hand", "sí"]]),
            ("sala a que no es espacio", 30313, "",
             [["d", "mesa-rota"], ["a", coord_vivo],
              ["status", "open"]]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=kind,
                              tags=tags, creado=ahora + 100 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-53" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir(
            {"kinds": [30311, 30312, 30313, 1311, 10312]})
        assert {e["id"] for e in evs} == {
            cierre["id"], espacio["id"], sala["id"],
            chat["id"], presencia2["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 53 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, carla, lector):
            c.cerrar()
        print("NIP-53 banco Python (actividades en vivo): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
