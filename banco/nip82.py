"""Banco Python NIP-82 contra el relay Dart.

Aplicaciones de software: ficha 32267 completa con
reemplazo por autor+d, assets 3063 APK Android (con
version_code y hash de certificado) y Linux, release
30063 con d=i@version apuntando a ambos, set 30267,
prueba de certificado 30509 y catálogo de relays 10067
con reemplazo; filtros #f/#i/#d. Rechazos sin guardar:
ficha sin name, plataforma desconocida, release con d
que no es i@version, asset zip genérico, Android sin
version_code, APK sin hash, set con a que no es ficha,
prueba vencida, catálogo http y privados en texto plano.
NIP-11 declara 82 (con 65/66 declarados).

Uso: python3 banco/nip82.py
"""
import base64
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402

APP = "org.ejemplo.ndart"
HASH_CERT = "ab" * 32


def main():
    proc, url = arrancar_relay()
    try:
        dev, usuaria, lector = (Cliente(url) for _ in range(3))
        ahora = int(time.time())
        coord_app = f"32267:{dev.claves.publica}:{APP}"

        def ficha(nombre):
            return [["d", APP], ["name", nombre],
                    ["f", "android-arm64-v8a"], ["f", "linux-x86_64"],
                    ["summary", "Relay Nostr en Dart"],
                    ["icon", "https://ejemplo.org/icono.png"],
                    ["image", "https://ejemplo.org/captura.png"],
                    ["t", "nostr"], ["url", "https://ejemplo.org/ndart"],
                    ["repository", "git@ejemplo.org:ndart.git"],
                    ["a", f"30617:{dev.claves.publica}:ndart",
                     "wss://relay.ejemplo.org"],
                    ["license", "MIT"]]

        lector.ws.enviar(["REQ", "vivo", {"kinds": [32267]}])
        assert lector.ws.recibir()[0] == "EOSE"
        ficha1 = crear_evento(dev.claves, "# ndart", kind=32267,
                              creado=ahora, tags=ficha("ndart"))
        assert dev.publicar(ficha1)[2] is True
        m = lector.ws.recibir()
        assert m[0] == "EVENT" and m[2]["id"] == ficha1["id"], m
        lector.ws.enviar(["CLOSE", "vivo"])
        print("  ficha 32267 en vivo")

        ficha2 = crear_evento(dev.claves, "# ndart 2", kind=32267,
                              creado=ahora + 10,
                              tags=ficha("ndart relay"))
        assert dev.publicar(ficha2)[2] is True
        evs, _ = lector.pedir({"kinds": [32267], "#d": [APP]})
        assert [e["id"] for e in evs] == [ficha2["id"]], evs
        print("  reemplazo por autor+d: queda la ficha nueva")

        apk = crear_evento(
            dev.claves, "", kind=3063, creado=ahora + 20,
            tags=[["i", APP], ["x", "cd" * 32], ["version", "1.2.3"],
                  ["m", "application/vnd.android.package-archive"],
                  ["f", "android-arm64-v8a"],
                  ["url", "https://ejemplo.org/ndart.apk"],
                  ["size", "1234567"], ["supported_nip", "82"],
                  ["version_code", "10203"],
                  ["apk_certificate_hash", HASH_CERT]])
        assert dev.publicar(apk)[2] is True
        linux = crear_evento(
            dev.claves, "", kind=3063, creado=ahora + 21,
            tags=[["i", APP], ["x", "ef" * 32], ["version", "v1.2.3"],
                  ["m", "application/vnd.appimage"],
                  ["f", "linux-x86_64"],
                  ["url", "https://ejemplo.org/ndart.AppImage"]])
        assert dev.publicar(linux)[2] is True
        release = crear_evento(
            dev.claves, "Notas 1.2.3", kind=30063, creado=ahora + 22,
            tags=[["i", APP], ["version", "1.2.3"],
                  ["d", f"{APP}@1.2.3"], ["c", "main"],
                  ["f", "android-arm64-v8a"], ["f", "linux-x86_64"],
                  ["e", apk["id"], "wss://relay.ejemplo.org"],
                  ["e", linux["id"]]])
        assert dev.publicar(release)[2] is True
        print("  assets 3063 y release 30063 con d=i@version")

        conjunto = crear_evento(
            usuaria.claves, "", kind=30267, creado=ahora + 23,
            tags=[["d", "mis-apps"], ["title", "Apps que uso"],
                  ["f", "linux-x86_64"],
                  ["a", coord_app, "wss://relay.ejemplo.org"]])
        assert usuaria.publicar(conjunto)[2] is True
        catalogo = crear_evento(
            usuaria.claves, "", kind=10067, creado=ahora + 24,
            tags=[["r", "wss://relay.ejemplo.org"],
                  ["r", "wss://otro.ejemplo.org", "read"]])
        assert usuaria.publicar(catalogo)[2] is True
        catalogo2 = crear_evento(
            usuaria.claves, "cifrado-nip44-simulado", kind=10067,
            creado=ahora + 25,
            tags=[["r", "wss://relay.ejemplo.org", "write"]])
        assert usuaria.publicar(catalogo2)[2] is True
        prueba = crear_evento(
            dev.claves, "", kind=30509, creado=ahora + 26,
            tags=[["d", HASH_CERT],
                  ["signature",
                   base64.b64encode(bytes([7] * 64)).decode()],
                  ["expiry", str(ahora + 86400)]])
        assert dev.publicar(prueba)[2] is True
        print("  set 30267, catálogo 10067 y prueba 30509")

        evs, _ = lector.pedir({"kinds": [32267, 30063, 3063, 30267],
                               "#f": ["linux-x86_64"]})
        assert {e["id"] for e in evs} == {
            ficha2["id"], release["id"], linux["id"],
            conjunto["id"]}, evs
        evs, _ = lector.pedir({"kinds": [30063, 3063], "#i": [APP]})
        assert {e["id"] for e in evs} == {
            release["id"], apk["id"], linux["id"]}, evs
        evs, _ = lector.pedir({"kinds": [30509], "#d": [HASH_CERT]})
        assert [e["id"] for e in evs] == [prueba["id"]], evs
        print("  filtros #f de plataforma, #i de app y #d de cert")

        ficha_base = [["d", APP], ["name", "ndart"],
                      ["f", "linux-x86_64"]]
        asset_base = [["i", APP], ["x", "12" * 32],
                      ["version", "9.9.9"],
                      ["m", "application/vnd.appimage"],
                      ["f", "linux-x86_64"]]
        invalidos = [
            ("ficha sin name", 32267, "", ficha_base[:1] + ficha_base[2:]),
            ("plataforma desconocida", 32267, "",
             ficha_base[:2] + [["f", "linux-x86"]]),
            ("release d no es i@version", 30063, "",
             [["i", APP], ["version", "9.9.9"], ["d", f"{APP}@9.9.8"],
              ["c", "beta"], ["f", "linux-x86_64"],
              ["e", linux["id"]]]),
            ("asset zip genérico", 3063, "",
             asset_base[:3] + [["m", "application/zip"]] + asset_base[4:]),
            ("Android sin version_code", 3063, "",
             asset_base[:4] + [["f", "android-arm64-v8a"]]),
            ("APK sin hash de certificado", 3063, "",
             [["i", APP], ["x", "34" * 32], ["version", "9.9.9"],
              ["m", "application/vnd.android.package-archive"],
              ["f", "android-arm64-v8a"], ["version_code", "90909"]]),
            ("set a que no es ficha", 30267, "",
             [["d", "s"], ["f", "linux-x86_64"],
              ["a", f"30023:{dev.claves.publica}:guia"]]),
            ("prueba vencida", 30509, "",
             [["d", "56" * 32],
              ["signature", base64.b64encode(b"\x01\x02").decode()],
              ["expiry", str(ahora)]]),
            ("catálogo relay http", 10067, "",
             [["r", "https://relay.ejemplo.org"]]),
            ("catálogo privados en texto plano", 10067,
             '[["r","wss://privado.ejemplo.org"]]',
             [["r", "wss://relay.ejemplo.org"]]),
        ]
        for i, (nombre, kind, contenido, tags) in enumerate(invalidos):
            ev = crear_evento(dev.claves, contenido, kind=kind,
                              creado=ahora + 40 + i, tags=tags)
            ok = dev.publicar(ev)
            assert ok[2] is False and "NIP-82" in ok[3], (nombre, ok)
            print(f"  rechazo {nombre}: {ok[3]}")

        evs, _ = lector.pedir(
            {"kinds": [32267, 30063, 3063, 30267, 30509, 10067]})
        assert {e["id"] for e in evs} == {
            ficha2["id"], apk["id"], linux["id"], release["id"],
            conjunto["id"], prueba["id"], catalogo2["id"]}, evs
        print("  guardados solo los válidos")

        nips = info11(url)["supported_nips"]
        print(f"  supported_nips: {nips}")
        assert 82 in nips and 65 in nips and 66 in nips

        for c in (dev, usuaria, lector):
            c.cerrar()
        print("NIP-82 banco Python (software): OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
