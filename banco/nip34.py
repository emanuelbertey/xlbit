"""Banco Python NIP-34 contra el relay Dart.

Git: anuncio de repo 30617 + estado 30618, patch 1617 root,
PR 1618 + actualización 1619, issue 1621 con etiqueta libre,
estado aplicado 1631 y cerrado 1632, lista grasp 10317, en
vivo y por REQ (#a/#d/#r/#e); edición del anuncio reemplaza
por autor+d. Rechazos sin guardar por kind. NIP-11 declara
34 (con 65/66 declarados).

Uso: python3 banco/nip34.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

EUC = "a" * 40
TIP = "b" * 40
TIP2 = "c" * 40
MERGE = "d" * 40
KINDS = [30617, 30618, 1617, 1618, 1619, 1621, 1631, 1632, 10317]


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())
        coord = f"30617:{ana.claves.publica}:ndart"

        lector.ws.enviar(["REQ", "vivo", {"kinds": KINDS}])
        assert lector.ws.recibir()[0] == "EOSE"

        def en_vivo(cliente, evento):
            assert cliente.publicar(evento)[2] is True, evento
            m = lector.ws.recibir()
            assert m[0] == "EVENT" and m[2]["id"] == evento["id"], m

        repo = crear_evento(ana.claves, "", kind=30617, creado=ahora, tags=[
            ["d", "ndart"], ["name", "ndart"],
            ["description", "Relay Nostr en Dart"],
            ["web", "https://example.com/ndart"],
            ["clone", "https://example.com/ndart.git",
             "git@example.com:ndart.git"],
            ["relays", "wss://relay.example.com"],
            ["r", EUC, "euc"],
            ["maintainers", beto.claves.publica],
            ["t", "nostr"],
        ])
        en_vivo(ana, repo)

        estado = crear_evento(ana.claves, "", kind=30618,
                              creado=ahora + 1, tags=[
                                  ["d", "ndart"],
                                  ["refs/heads/main", TIP],
                                  ["refs/tags/v0.1", EUC],
                                  ["HEAD", "ref: refs/heads/main"],
                              ])
        en_vivo(ana, estado)

        patch = crear_evento(
            beto.claves,
            "From abc Mon Sep 17 00:00:00 2001\n"
            "Subject: [PATCH] arreglo\n\n---\n",
            kind=1617, creado=ahora + 2, tags=[
                ["a", coord], ["r", EUC], ["r", TIP],
                ["p", ana.claves.publica], ["t", "root"],
                ["commit", TIP], ["parent-commit", EUC],
                ["commit-pgp-sig", ""],
                ["committer", "Beto", "beto@example.com",
                 str(ahora), "-180"],
            ])
        en_vivo(beto, patch)

        pr = crear_evento(beto.claves, "Propongo esto", kind=1618,
                          creado=ahora + 3, tags=[
                              ["a", coord], ["r", EUC],
                              ["p", ana.claves.publica],
                              ["subject", "Mejora del relay"],
                              ["t", "enhancement"], ["c", TIP],
                              ["clone", "https://example.com/beto/ndart.git"],
                              ["branch-name", "mejora"],
                              ["merge-base", EUC],
                          ])
        en_vivo(beto, pr)

        update = crear_evento(beto.claves, "", kind=1619,
                              creado=ahora + 4, tags=[
                                  ["a", coord], ["r", EUC],
                                  ["p", ana.claves.publica],
                                  ["E", pr["id"]],
                                  ["P", beto.claves.publica],
                                  ["c", TIP2],
                                  ["clone",
                                   "https://example.com/beto/ndart.git"],
                                  ["merge-base", EUC],
                              ])
        en_vivo(beto, update)

        issue = crear_evento(beto.claves, "Falla al conectar", kind=1621,
                             creado=ahora + 5, tags=[
                                 ["a", coord],
                                 ["p", ana.claves.publica],
                                 ["subject", "Falla de conexión"],
                                 ["t", "Bug"],
                             ])
        en_vivo(beto, issue)

        aplicado = crear_evento(ana.claves, "Aplicado, gracias",
                                kind=1631, creado=ahora + 6, tags=[
                                    ["e", patch["id"], "", "root"],
                                    ["p", ana.claves.publica],
                                    ["p", beto.claves.publica],
                                    ["a", coord], ["r", EUC],
                                    ["q", patch["id"],
                                     "wss://relay.example.com",
                                     beto.claves.publica],
                                    ["merge-commit", MERGE],
                                    ["r", MERGE],
                                    ["applied-as-commits", MERGE],
                                ])
        en_vivo(ana, aplicado)

        cerrado = crear_evento(ana.claves, "", kind=1632,
                               creado=ahora + 7, tags=[
                                   ["e", issue["id"], "", "root"],
                                   ["p", ana.claves.publica],
                                   ["p", beto.claves.publica],
                                   ["a", coord],
                               ])
        en_vivo(ana, cerrado)

        grasp = crear_evento(beto.claves, "", kind=10317,
                             creado=ahora + 8, tags=[
                                 ["g", "wss://grasp.example.com"]])
        en_vivo(beto, grasp)
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  en vivo: repo, estado, patch, PR+update, issue, "
              "1631, 1632, grasp")

        evs, _ = lector.pedir({"#a": [coord]})
        assert {e["id"] for e in evs} == {
            patch["id"], pr["id"], update["id"], issue["id"],
            aplicado["id"], cerrado["id"]}, evs
        evs, _ = lector.pedir({"kinds": [30617, 30618], "#d": ["ndart"]})
        assert {e["id"] for e in evs} == {repo["id"], estado["id"]}, evs
        evs, _ = lector.pedir({"#r": [EUC]})
        assert {e["id"] for e in evs} == {
            repo["id"], patch["id"], pr["id"], update["id"],
            aplicado["id"]}, evs
        evs, _ = lector.pedir({"kinds": [1631, 1632], "#e": [patch["id"]]})
        assert [e["id"] for e in evs] == [aplicado["id"]], evs
        print("  REQ #a: 6, #d: 2, #r euc: 5, #e root: aplicado")

        repo2 = crear_evento(ana.claves, "", kind=30617,
                             creado=ahora + 20, tags=[
                                 ["d", "ndart"], ["name", "ndart"],
                                 ["description",
                                  "Relay Nostr en Dart + SQLite"],
                                 ["r", EUC, "euc"],
                             ])
        assert ana.publicar(repo2)[2] is True
        evs, _ = lector.pedir({"kinds": [30617]})
        assert [e["id"] for e in evs] == [repo2["id"]], evs
        print("  edición 30617 reemplaza por autor+d")

        invalidos = [
            ("repo sin d", 30617, "", [["name", "x"]]),
            ("repo clone no git", 30617, "",
             [["d", "x"], ["clone", "no es url"]]),
            ("repo r sin euc", 30617, "", [["d", "x"], ["r", EUC]]),
            ("estado HEAD roto", 30618, "",
             [["d", "x"], ["HEAD", "main"]]),
            ("patch sin a", 1617, "patch", [["p", ana.claves.publica]]),
            ("PR sin clone", 1618, "pr",
             [["a", coord], ["p", ana.claves.publica], ["c", TIP]]),
            ("update sin E", 1619, "",
             [["a", coord], ["p", ana.claves.publica],
              ["P", beto.claves.publica], ["c", TIP],
              ["clone", "https://e.com/x.git"]]),
            ("issue sin p", 1621, "issue", [["a", coord]]),
            ("estado sin root", 1630, "",
             [["e", issue["id"]], ["p", ana.claves.publica]]),
            ("estado q en cerrado", 1632, "",
             [["e", issue["id"], "", "root"],
              ["p", ana.claves.publica], ["q", patch["id"]]]),
            ("grasp http", 10317, "",
             [["g", "https://grasp.example.com"]]),
        ]
        for i, (nombre, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(beto.claves, content, kind=kind,
                              creado=ahora + 30 + i, tags=tags)
            ok = beto.publicar(ev)
            assert ok[2] is False and "NIP-34" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir({"kinds": KINDS})
        assert {e["id"] for e in evs} == {
            repo2["id"], estado["id"], patch["id"], pr["id"],
            update["id"], issue["id"], aplicado["id"], cerrado["id"],
            grasp["id"]}, evs
        print("  guardados solo los 9 válidos vigentes")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 34 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, lector):
            c.cerrar()
        print("NIP-34 banco Python (git): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
