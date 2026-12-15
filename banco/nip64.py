"""Banco Python NIP-64 contra el relay Dart.

Ajedrez kind 64 con PGN en content: ejemplos de la spec
(`*`, `1. e4 *`, Fischer vs Spassky con tag alt, base de
dos partidas), variante con NAG/glifo/comentarios, en vivo
y por REQ; filtro #t. Rechazos sin guardar: content vacío,
sin marcador de resultado, jugada no SAN, tag mal formado
o repetido, Result que no coincide, variante/comentario
sin cerrar, resultado en variante, tag en medio de las
jugadas. NIP-11 declara 64 (con 65/66 declarados).

Uso: python3 banco/nip64.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

FISCHER = (
    '[Event "F/S Return Match"]\n'
    '[Site "Belgrade, Serbia JUG"]\n'
    '[Date "1992.11.04"]\n'
    '[Round "29"]\n'
    '[White "Fischer, Robert J."]\n'
    '[Black "Spassky, Boris V."]\n'
    '[Result "1/2-1/2"]\n'
    '\n'
    '1. e4 e5 2. Nf3 Nc6 3. Bb5 {This opening is called the '
    'Ruy Lopez.} 3... a6\n'
    '4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O '
    '9. h3 Nb8 10. d4 Nbd7\n'
    '11. c4 c6 12. cxb5 axb5 13. Nc3 Bb7 14. Bg5 b4 15. Nb1 '
    'h6 16. Bh4 c5 17. dxe5\n'
    'Nxe4 18. Bxe7 Qxe7 19. exd6 Qf6 20. Nbd2 Nxd6 21. Nc4 '
    'Nxc4 22. Bxc4 Nb6\n'
    '23. Ne5 Rae8 24. Bxf7+ Rxf7 25. Nxf7 Rxe1+ 26. Qxe1 '
    'Kxf7 27. Qe3 Qg5 28. Qxg5\n'
    'hxg5 29. b3 Ke6 30. a3 Kd6 31. axb4 cxb4 32. Ra5 Nd5 '
    '33. f3 Bc8 34. Kf2 Bf5\n'
    '35. Ra7 g6 36. Ra6+ Kc5 37. Ke1 Nf4 38. g3 Nxh3 39. Kd2 '
    'Kb5 40. Rd6 Kc5 41. Ra6\n'
    'Nf2 42. g4 Bd3 43. Re6 1/2-1/2')

BASE = (
    '[Event "Arena"]\n[White "T_LUKE"]\n[Black "decidement"]\n'
    '[Result "1-0"]\n\n1. e4 1-0\n\n'
    '[Event "Arena"]\n[White "Bastel"]\n[Black "oslochess"]\n'
    '[Result "1-0"]\n\n'
    '1. b3 d5 2. Bb2 c6 3. Nc3 Bf5 4. d4 Nf6 5. e3 Nbd7 '
    '6. f4 Bg6 7. Nf3 Bh5 8. Bd3 e6 9. O-O Be7 10. Qe1 O-O '
    '11. Ne5 Bg6 12. Nxg6 hxg6 13. e4 dxe4 14. Nxe4 Nxe4 '
    '15. Bxe4 Nf6 16. c4 Bd6 17. Bc2 Qc7 18. f5 Be7 '
    '19. fxe6 fxe6 20. Qxe6+ Kh8 21. Qh3+ Kg8 22. Bxg6 Qd7 '
    '23. Qe3 Bd6 24. Bf5 Qe7 25. Be6+ Kh8 26. Qh3+ Nh7 '
    '27. Bf5 Rf6 28. Qxh7# 1-0')


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())

        lector.ws.enviar(["REQ", "vivo", {"kinds": [64]}])
        assert lector.ws.recibir()[0] == "EOSE"

        validos = [
            ("desconocida de la spec", "*", []),
            ("una jugada de la spec", "1. e4 *", []),
            ("Fischer vs Spassky con alt", FISCHER, [
                ["alt", "Fischer vs. Spassky in Belgrade on "
                        "1992-11-04 (F/S Return Match, Round 29)"],
                ["t", "ajedrez"],
            ]),
            ("base de dos partidas", BASE, []),
            ("variante, NAG, glifo y comentarios",
             '[White "Ana"]\n[Black "Beto"]\n[Result "*"]\n\n'
             '1.e4! e5 ; apertura\n'
             '2. Nf3 (2. Bc4 Bc5 3. c3 Nf6) Nc6 $1 3. Bb5 a6 *',
             []),
        ]
        ids = set()
        for i, (nombre, pgn, tags) in enumerate(validos):
            autor = ana if i % 2 == 0 else beto
            ev = crear_evento(autor.claves, pgn, kind=64,
                              creado=ahora + i, tags=tags)
            ok = autor.publicar(ev)
            assert ok[2] is True, (nombre, ok)
            m = lector.ws.recibir()
            assert m[2]["id"] == ev["id"], (nombre, m)
            assert m[2]["content"] == pgn, nombre
            ids.add(ev["id"])
            print(f"  en vivo {nombre}")
        lector.ws.enviar(["CLOSE", "vivo"])

        evs, _ = lector.pedir({"kinds": [64]})
        assert {e["id"] for e in evs} == ids, evs
        evs, _ = lector.pedir({"kinds": [64], "#t": ["ajedrez"]})
        assert len(evs) == 1 and evs[0]["content"] == FISCHER, evs
        print(f"  REQ kind 64: {len(ids)}; por #t solo Fischer")

        invalidos = [
            ("content vacío", ""),
            ("sin marcador de resultado", "1. e4 e5 2. Nf3"),
            ("jugada que no es SAN", "1. e4 hola 2. Nf3 *"),
            ("casilla imposible", "1. e9 *"),
            ("tag sin comillas", '[White Fischer]\n\n1. e4 *'),
            ("tag repetido",
             '[White "Ana"]\n[White "Beto"]\n\n1. e4 *'),
            ("Result no coincide", '[Result "1-0"]\n\n1. e4 0-1'),
            ("variante sin cerrar", "1. e4 (1. d4 d5 *"),
            ("comentario sin cerrar", "1. e4 {sin cerrar *"),
            ("resultado en variante", "1. e4 (1. d4 1-0) e5 *"),
            ("tag en medio de jugadas",
             '1. e4 [White "Ana"] e5 *'),
        ]
        for i, (nombre, pgn) in enumerate(invalidos):
            ev = crear_evento(ana.claves, pgn, kind=64,
                              creado=ahora + 100 + i)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-64" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": [64]})
        assert {e["id"] for e in evs} == ids, evs
        print(f"  guardados solo los {len(ids)} válidos")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 64 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-64 banco Python (ajedrez PGN): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
