"""Genera lib/nfkc_datos.dart: tablas Unicode para normalizar
NFKC en Dart (dart:core no trae normalización y NIP-49 la pide
para la contraseña). Datos de unicodedata de Python (stdlib),
comprimidos con zlib y en base64; el formato binario lo lee
lib/normalizacion_nfkc.dart:

- descomposiciones: por codepoint creciente, varint(delta),
  byte con el largo de la descomposición (0 = solo clase de
  combinación), varint por cada codepoint destino y un byte
  con la clase de combinación canónica (ccc).
- composiciones: pares canónicos (a, b) -> compuesto que no
  están excluidos de composición (verificado contra NFC),
  ordenados por (a, b): varint(delta de a), varint(b),
  varint(compuesto).

Hangul no va en las tablas: se descompone y compone por
algoritmo. Correr: python3 banco/generar_nfkc.py
"""
import base64
import os
import unicodedata as u
import zlib


def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def tablas():
    desc = bytearray()
    prev = 0
    composiciones = []
    for cp in range(0x110000):
        c = chr(cp)
        d = u.decomposition(c)
        ccc = u.combining(c)
        if not d and not ccc:
            continue
        desc += varint(cp - prev)
        prev = cp
        if d:
            partes = d.split()
            if partes[0].startswith("<"):
                partes = partes[1:]
            valores = [int(x, 16) for x in partes]
            assert 1 <= len(valores) < 32, (cp, valores)
            desc.append(len(valores))
            for v in valores:
                desc += varint(v)
            # Par canónico componible salvo exclusión: NFC de la
            # descomposición tiene que volver al carácter.
            if (not d.startswith("<") and len(valores) == 2
                    and u.normalize("NFC", "".join(map(chr, valores))) == c):
                composiciones.append((valores[0], valores[1], cp))
        else:
            desc.append(0)
        desc.append(ccc)
    comp = bytearray()
    prev = 0
    for a, b, cp in sorted(composiciones):
        comp += varint(a - prev)
        prev = a
        comp += varint(b)
        comp += varint(cp)
    return bytes(desc), bytes(comp)


def bloque(nombre, datos):
    b64 = base64.b64encode(zlib.compress(datos, 9)).decode()
    lineas = [b64[i:i + 72] for i in range(0, len(b64), 72)]
    cuerpo = "\n".join(f"    '{l}'" for l in lineas)
    return f"const {nombre} =\n{cuerpo};\n"


def main():
    desc, comp = tablas()
    destino = os.path.join(os.path.dirname(__file__), "..", "lib",
                           "nfkc_datos.dart")
    with open(destino, "w", encoding="utf-8") as f:
        f.write(
            "/// Tablas Unicode "
            f"{u.unidata_version} para NFKC, generadas por\n"
            "/// banco/generar_nfkc.py (no editar a mano): "
            "descomposiciones\n"
            "/// y clases de combinación, y pares de composición "
            "canónica,\n"
            "/// en binario varint comprimido con zlib y base64. "
            "El formato\n"
            "/// está documentado en el generador; lo lee "
            "normalizacion_nfkc.dart.\n"
            "library;\n\n")
        f.write(bloque("nfkcDescomposicionesB64", desc))
        f.write("\n")
        f.write(bloque("nfkcComposicionesB64", comp))
    print(f"nfkc_datos.dart: descomposiciones {len(desc)} bytes, "
          f"composiciones {len(comp)} bytes, "
          f"Unicode {u.unidata_version}")


if __name__ == "__main__":
    main()
