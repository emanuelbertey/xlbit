"""Corre los tests Python del banco, uno por NIP, de a uno y en
orden. Cada nipXX.py levanta su propio relay Dart temporal (salvo
nip06.py/nip44.py/nip19.py/nip21.py/nip49.py, librerías con vectores oficiales). Reporta
pasa/falla por NIP y resumen final; exit != 0 si alguno falla.

Uso: python3 banco/correr_todos.py [nip ...]   # ej: 62 77 c7
"""
import os
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
ORDEN = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "12", "13", "14", "15", "16", "17", "18", "19", "20", "21", "27", "22", "23", "24", "25", "26", "28", "29", "30", "31", "40", "42", "43", "44", "45", "46", "47", "48", "49", "50",
         "32", "33", "34", "35", "36", "37", "51", "52", "53", "54", "55", "56", "57", "58", "59", "60", "61", "69", "38", "39", "62", "64", "65", "66", "67", "68", "70", "71", "72", "82", "73", "75", "77", "78", "84", "85", "86", "87", "88", "89", "90", "94", "96", "92", "98", "99", "7d", "a0", "a3", "a4", "b0", "c0", "c7", "5a", "f4", "cd", "cc", "b7"]


def main():
    pedidos = [a.lower().removeprefix("nip") for a in sys.argv[1:]]
    nips = [n for n in ORDEN if not pedidos or n in pedidos]
    if pedidos and len(nips) != len(pedidos):
        print(f"NIP desconocido en {pedidos}; válidos: {ORDEN}")
        return 2
    resultados = []
    for nip in nips:
        archivo = os.path.join(AQUI, f"nip{nip}.py")
        print(f"\n=== NIP-{nip.upper()} ({archivo}) ===", flush=True)
        inicio = time.time()
        r = subprocess.run([sys.executable, archivo])
        dt = time.time() - inicio
        ok = r.returncode == 0
        resultados.append((nip, ok, dt))
        print(f"--- NIP-{nip.upper()}: {'PASA' if ok else 'FALLA'} "
              f"({dt:.1f} s, exit {r.returncode})", flush=True)
    print("\n=== Resumen ===")
    for nip, ok, dt in resultados:
        print(f"  NIP-{nip.upper():<4} {'PASA ' if ok else 'FALLA'}  {dt:5.1f} s")
    pasaron = sum(1 for _, ok, _ in resultados if ok)
    print(f"{pasaron}/{len(resultados)} pasan")
    return 0 if pasaron == len(resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
