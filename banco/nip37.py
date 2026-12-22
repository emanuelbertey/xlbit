"""Banco Python NIP-37 borradores contra el relay Dart.

Ana cifra un borrador kind 30023 con NIP-44 a su propia clave y
lo guarda como 31234 (d + k + expiration), con checkpoint 1234
y lista de relays privados 10013 cifrada: todo solo con la
dueña autenticada (NIP-42). Sin auth publicar/pedir/contar =
auth-required; Beto autenticado no ve ni cuenta lo ajeno
(tampoco en vivo); editar y borrar (content vacío) reemplaza
por d; lo servido descifra a lo cifrado. Rechazos: sin d/k,
k=31234, texto plano, checkpoint ajeno, 10013 con tag relay
público. NIP-11 declara 37 (con 65/66 declarados).

Uso: python3 banco/nip37.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from nip44 import cifrar, clave_conversacion, descifrar  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def contar(cliente, filtro):
    cliente.ws.enviar(["COUNT", "c1", filtro])
    m = cliente.ws.recibir()
    if m[0] == "AUTH":
        cliente.desafio = m[1]
        m = cliente.ws.recibir()
    print(f"  COUNT {filtro} -> {m}")
    return m


def main():
    proc, url = arrancar_relay()
    try:
        ana, beto, anon = (Cliente(url) for _ in range(3))
        ahora = int(time.time())
        conv = clave_conversacion(ana.claves.d, ana.claves.publica)
        borrador_json = json.dumps({
            "kind": 30023, "created_at": ahora,
            "tags": [["d", "mi-articulo"], ["title", "Todavía no"]],
            "content": "texto sin publicar"})

        borrador = crear_evento(
            ana.claves, cifrar(conv, borrador_json), kind=31234,
            creado=ahora,
            tags=[["d", "borrador-1"], ["k", "30023"],
                  ["expiration", str(ahora + 90 * 24 * 3600)]])

        # Sin auth: no entra, no se pide, no se cuenta.
        ok = ana.publicar(borrador)
        assert ok[2] is False and "auth-required" in ok[3], ok
        assert "NIP-37" in ok[3], ok
        evs, eose = anon.pedir({"kinds": [31234]})
        assert evs == [] and eose[0] == "CLOSED", (evs, eose)
        assert "auth-required" in eose[2], eose
        cerrado = contar(anon, {"kinds": [31234, 1234, 10013]})
        assert cerrado[0] == "CLOSED", cerrado
        assert "auth-required" in cerrado[2], cerrado

        # Dueña autenticada (el desafío vino al publicar).
        ana.autenticar()
        assert ana.publicar(borrador)[2] is True
        checkpoint = crear_evento(
            ana.claves, cifrar(conv, borrador_json), kind=1234,
            creado=ahora + 1,
            tags=[["a", f"31234:{ana.claves.publica}:borrador-1"],
                  ["k", "30023"]])
        assert ana.publicar(checkpoint)[2] is True
        privados = crear_evento(
            ana.claves,
            cifrar(conv, json.dumps(
                [["relay", "wss://privado.example.com"]])),
            kind=10013, creado=ahora + 2)
        assert ana.publicar(privados)[2] is True

        evs, _ = ana.pedir({"kinds": [31234, 1234, 10013],
                            "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {
            borrador["id"], checkpoint["id"], privados["id"]}, evs
        servido = next(e for e in evs if e["id"] == borrador["id"])
        assert descifrar(conv, servido["content"]) == borrador_json
        evs, _ = ana.pedir({"kinds": [31234], "#k": ["30023"],
                            "authors": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [borrador["id"]], evs
        print("  dueña ve 31234+1234+10013, descifra OK, por #k 1")

        # Editar reemplaza por d; content vacío = borrado.
        editado = crear_evento(
            ana.claves, cifrar(conv, '{"kind":30023,"content":"v2"}'),
            kind=31234, creado=ahora + 3,
            tags=[["d", "borrador-1"], ["k", "30023"]])
        assert ana.publicar(editado)[2] is True
        borrado = crear_evento(
            ana.claves, "", kind=31234, creado=ahora + 4,
            tags=[["d", "borrador-1"], ["k", "30023"]])
        assert ana.publicar(borrado)[2] is True
        evs, _ = ana.pedir({"kinds": [31234],
                            "authors": [ana.claves.publica]})
        assert [e["id"] for e in evs] == [borrado["id"]], evs
        assert evs[0]["content"] == ""
        print("  edición y borrado (content vacío) reemplazan por d")

        # Otro autenticado: ni servido ni contado lo ajeno.
        beto.desafiar()
        beto.autenticar()
        evs, eose = beto.pedir({"kinds": [31234, 1234, 10013],
                                "authors": [ana.claves.publica]})
        assert evs == [] and eose[0] == "EOSE", (evs, eose)
        evs, _ = beto.pedir({"authors": [ana.claves.publica]})
        assert evs == [], evs
        assert contar(beto, {"kinds": [31234, 1234, 10013],
                             "authors": [ana.claves.publica]})[2]["count"] == 0
        assert contar(ana, {"kinds": [31234, 1234, 10013],
                            "authors": [ana.claves.publica]})[2]["count"] == 3

        # En vivo tampoco: Beto suscripto a 31234/1 solo recibe
        # la nota pública posterior, no el borrador nuevo de Ana.
        beto.ws.enviar(["REQ", "vivo", {"kinds": [31234, 1],
                                        "authors": [ana.claves.publica]}])
        assert beto.ws.recibir()[0] == "EOSE"
        vivo = crear_evento(
            ana.claves, cifrar(conv, '{"kind":1,"content":"secreto"}'),
            kind=31234, creado=ahora + 10,
            tags=[["d", "borrador-2"], ["k", "1"]])
        assert ana.publicar(vivo)[2] is True
        publica = crear_evento(ana.claves, "hola a todos", kind=1,
                               creado=ahora + 11)
        assert ana.publicar(publica)[2] is True
        m = beto.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == publica["id"], m
        print("  en vivo beto solo recibió la nota pública")
        beto.ws.enviar(["CLOSE", "vivo"])

        # Forma inválida, aun autenticada.
        invalidos = [
            ("31234 sin d", 31234, cifrar(conv, "{}"), [["k", "1"]]),
            ("31234 sin k", 31234, cifrar(conv, "{}"), [["d", "x"]]),
            ("31234 k de sí mismo", 31234, cifrar(conv, "{}"),
             [["d", "x"], ["k", "31234"]]),
            ("31234 en texto plano", 31234, borrador_json,
             [["d", "x"], ["k", "30023"]]),
            ("1234 sin a", 1234, cifrar(conv, "{}"), []),
            ("1234 de borrador ajeno", 1234, cifrar(conv, "{}"),
             [["a", f"31234:{beto.claves.publica}:borrador-1"]]),
            ("10013 con relay público", 10013,
             cifrar(conv, '[["relay","wss://privado.example.com"]]'),
             [["relay", "wss://privado.example.com"]]),
            ("10013 en texto plano", 10013,
             '[["relay","wss://privado.example.com"]]', []),
        ]
        for n, (nombre, kind, content, tags) in enumerate(invalidos):
            ev = crear_evento(ana.claves, content, kind=kind,
                              tags=tags, creado=ahora + 20 + n)
            ok = ana.publicar(ev)
            assert ok[2] is False and "NIP-37" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = ana.pedir({"kinds": [31234, 1234, 10013],
                            "authors": [ana.claves.publica]})
        assert {e["id"] for e in evs} == {
            borrado["id"], checkpoint["id"], privados["id"],
            vivo["id"]}, evs

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 37 in nips and 65 in nips and 66 in nips

        for c in (ana, beto, anon):
            c.cerrar()
        print("NIP-37 banco Python (borradores solo dueño): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
