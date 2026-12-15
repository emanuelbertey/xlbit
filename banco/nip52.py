"""Banco Python NIP-52 calendario contra el relay Dart.

Ana publica evento por hora 31923 (llega en vivo por #D), lo
edita con el mismo d y reemplaza; evento por fecha 31922;
calendario 31924 que los colecciona por #a; Beto pide entrar
al calendario con un a a 31924; RSVP 31925 accepted/declined
por #a. Rechazos: fecha irreal, end no posterior, sin D, D
fuera de tramo, a a kind equivocado, status roto, p de RSVP
que no es el autor. NIP-11 declara 52 (con 65/66 declarados).

Uso: python3 banco/nip52.py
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
        ana, beto, caro, lector = (Cliente(url) for _ in range(4))
        ahora = int(time.time())
        inicio = ahora + 3600
        dia = inicio // 86400

        lector.ws.enviar(["REQ", "hoy",
                          {"kinds": [31923], "#D": [str(dia)]}])
        assert lector.ws.recibir()[0] == "EOSE"

        def tags_hora(titulo):
            tags = [
                ["d", "asado-1"],
                ["title", titulo],
                ["start", str(inicio)],
                ["end", str(inicio + 7200)],
                ["D", str(dia)],
                ["start_tzid", "America/Montevideo"],
                ["location", "Casa de Ana"],
                ["p", beto.claves.publica, url, "invitado"],
                ["t", "asado"],
            ]
            if (inicio + 7200) // 86400 != dia:
                tags.append(["D", str((inicio + 7200) // 86400)])
            return tags

        asado = crear_evento(ana.claves, "Traer ensalada", kind=31923,
                             creado=ahora, tags=tags_hora("Asado"))
        assert ana.publicar(asado)[2] is True
        vivo = lector.ws.recibir()
        assert vivo[0] == "EVENT" and vivo[2]["id"] == asado["id"], vivo
        print(f"  en vivo por #D: {dia}")
        lector.ws.enviar(["CLOSE", "hoy"])

        editado = crear_evento(ana.claves, "Traer ensalada y pan",
                               kind=31923, creado=ahora + 1,
                               tags=tags_hora("Asado (editado)"))
        assert ana.publicar(editado)[2] is True
        evs, _ = lector.pedir({"kinds": [31923],
                               "authors": [ana.claves.publica],
                               "#d": ["asado-1"]})
        assert [e["id"] for e in evs] == [editado["id"]], evs
        print("  reemplazo por d: 1 evento, el editado")

        vacaciones = crear_evento(ana.claves, "Descanso", kind=31922,
                                  creado=ahora + 2, tags=[
                                      ["d", "vacaciones"],
                                      ["title", "Vacaciones"],
                                      ["start", "2026-12-24"],
                                      ["end", "2026-12-27"],
                                  ])
        assert ana.publicar(vacaciones)[2] is True

        coord_asado = f"31923:{ana.claves.publica}:asado-1"
        coord_vac = f"31922:{ana.claves.publica}:vacaciones"
        calendario = crear_evento(ana.claves, "Mi calendario",
                                  kind=31924, creado=ahora + 3, tags=[
                                      ["d", "personal"],
                                      ["title", "Personal"],
                                      ["a", coord_asado, url],
                                      ["a", coord_vac],
                                  ])
        assert ana.publicar(calendario)[2] is True
        evs, _ = lector.pedir({"kinds": [31924], "#a": [coord_asado]})
        assert [e["id"] for e in evs] == [calendario["id"]], evs
        print("  calendario por #a: 1")

        coord_cal = f"31924:{ana.claves.publica}:personal"
        partido = crear_evento(beto.claves, "Fútbol 5", kind=31922,
                               creado=ahora + 4, tags=[
                                   ["d", "partido"],
                                   ["title", "Partido"],
                                   ["start", "2026-12-20"],
                                   ["a", coord_cal],
                               ])
        assert beto.publicar(partido)[2] is True
        evs, _ = lector.pedir({"kinds": [31922], "#a": [coord_cal]})
        assert [e["id"] for e in evs] == [partido["id"]], evs
        print("  pedido de inclusión por #a: 1")

        rsvp_beto = crear_evento(beto.claves, "Llevo postre",
                                 kind=31925, creado=ahora + 5, tags=[
                                     ["d", "rsvp-asado"],
                                     ["a", coord_asado, url],
                                     ["e", editado["id"], url],
                                     ["status", "accepted"],
                                     ["fb", "busy"],
                                     ["p", ana.claves.publica],
                                 ])
        assert beto.publicar(rsvp_beto)[2] is True
        rsvp_caro = crear_evento(caro.claves, "No puedo", kind=31925,
                                 creado=ahora + 6, tags=[
                                     ["d", "rsvp-asado"],
                                     ["a", coord_asado],
                                     ["status", "declined"],
                                 ])
        assert caro.publicar(rsvp_caro)[2] is True
        evs, _ = lector.pedir({"kinds": [31925], "#a": [coord_asado]})
        assert {e["id"] for e in evs} == {
            rsvp_beto["id"], rsvp_caro["id"]}, evs
        print("  RSVP por #a: 2")

        base_fecha = [["d", "x"], ["title", "X"],
                      ["start", "2026-12-24"]]
        base_hora = [["d", "x"], ["title", "X"],
                     ["start", str(inicio)], ["D", str(dia)]]
        invalidos = [
            ("fecha irreal", 31922,
             [base_fecha[0], base_fecha[1], ["start", "2026-02-30"]]),
            ("end no posterior", 31922,
             base_fecha + [["end", "2026-12-24"]]),
            ("sin D", 31923, base_hora[:3]),
            ("D fuera de tramo", 31923,
             base_hora + [["D", str(dia + 30)]]),
            ("a a evento, no calendario", 31922,
             base_fecha + [["a", coord_asado]]),
            ("calendario a a nota", 31924,
             [["d", "x"], ["title", "X"],
              ["a", f"1:{ana.claves.publica}:x"]]),
            ("rsvp status roto", 31925,
             [["d", "x"], ["a", coord_asado], ["status", "maybe"]]),
            ("rsvp p no es autor", 31925,
             [["d", "x"], ["a", coord_asado],
              ["status", "accepted"], ["p", caro.claves.publica]]),
        ]
        for i, (nombre, kind, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, "x", kind=kind, tags=tags,
                              creado=ahora + 10 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-52" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 52 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, caro, lector):
            c.cerrar()
        print("NIP-52 banco Python (calendario 31922-31925): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
