"""Espejo Python puro del núcleo Negentropy V1 (NIP-77).

Misma semántica que lib/negentropy.dart: sirve para generar/verificar
vectores y para probar convergencia sin el relay. No prueba contra el
relay (todavía no integra NEG-OPEN/NEG-MSG); eso será banco/nip77.py
cuando la integración exista.

Uso: python3 banco/negentropy_proto.py   (auto-test de vectores)
"""

import hashlib
import random

VERSION = 0x61
SKIP, FINGERPRINT, IDLIST = 0, 1, 2
UMBRAL_IDLIST = 16  # rango con <= esto y fingerprint distinto -> IdList
CUBETAS = 16        # al partir un rango grande, hasta esta cantidad


def codificar_varint(n):
    if n < 0:
        raise ValueError("varint negativo")
    grupos = [n & 0x7F]
    n >>= 7
    while n:
        grupos.append(n & 0x7F)
        n >>= 7
    grupos.reverse()
    return bytes(g | (0x80 if i < len(grupos) - 1 else 0)
                 for i, g in enumerate(grupos))


def _leer_varint(msg, pos):
    valor = 0
    for _ in range(10):
        if pos >= len(msg):
            raise ValueError("mensaje truncado (varint)")
        b = msg[pos]
        pos += 1
        valor = (valor << 7) | (b & 0x7F)
        if valor > (1 << 63) - 1:
            raise ValueError("varint demasiado grande")
        if not (b & 0x80):
            return valor, pos
    raise ValueError("varint demasiado largo")


def huella(ids):
    """Fingerprint: suma LE mod 2^256 || varint(cantidad), sha256[:16]."""
    suma = sum(int.from_bytes(i, "little") for i in ids) & ((1 << 256) - 1)
    datos = suma.to_bytes(32, "little") + codificar_varint(len(ids))
    return hashlib.sha256(datos).digest()[:16]


class _Bound:
    """Límite superior de rango. timestamp None = infinito."""

    __slots__ = ("timestamp", "prefijo")

    def __init__(self, timestamp, prefijo=b""):
        self.timestamp = timestamp
        self.prefijo = bytes(prefijo)

    def clave(self):
        # Para ordenar bounds entre sí: infinito al final; prefijo más
        # corto primero si es prefijo del otro.
        ts = float("inf") if self.timestamp is None else self.timestamp
        return (ts, self.prefijo)

    def __eq__(self, otro):
        return (self.timestamp == otro.timestamp
                and self.prefijo == otro.prefijo)

    def __hash__(self):
        return hash((self.timestamp, self.prefijo))


_INFINITO = _Bound(None)


class Negentropy:
    """Una instancia = una sesión de reconciliación.

    registros: iterable de (timestamp:int, id:bytes de 32).
    initiate() -> bytes
    reconcile(msg) -> (respuesta: bytes|None, have: list[bytes],
                       need: list[bytes])
    respuesta None = no hay nada más que decir (terminó).
    """

    def __init__(self, registros):
        vistos = set()
        items = []
        for ts, id_ in registros:
            id_ = bytes(id_)
            if ts < 0:
                raise ValueError("timestamp negativo")
            if len(id_) != 32:
                raise ValueError("id debe tener 32 bytes")
            if (ts, id_) in vistos:
                continue
            vistos.add((ts, id_))
            items.append((ts, id_))
        items.sort(key=lambda r: (r[0], r[1]))
        self._items = items
        # Rangos (bound_desde, bound_hasta) ya enviados como IdList:
        # si el par vuelve con su IdList, respondemos Skip y termina.
        self._idlist_enviados = set()

    # -- codificación -------------------------------------------------
    def _mensaje(self, rangos):
        """rangos: lista de (bound, modo, payload bytes)."""
        out = bytearray([VERSION])
        prev_ts = 0
        for bound, modo, payload in rangos:
            if bound.timestamp is None:
                out += codificar_varint(0)
            else:
                out += codificar_varint(1 + bound.timestamp - prev_ts)
                prev_ts = bound.timestamp
            out += codificar_varint(len(bound.prefijo))
            out += bound.prefijo
            out += codificar_varint(modo)
            out += payload
        return bytes(out)

    def _payload_idlist(self, desde, hasta):
        ids = [id_ for _, id_ in self._items[desde:hasta]]
        return codificar_varint(len(ids)) + b"".join(ids)

    def _bound_entre(self, indice):
        """Bound mínimo que separa items[indice-1] de items[indice]."""
        ts_prev, id_prev = self._items[indice - 1]
        ts, id_ = self._items[indice]
        if ts != ts_prev:
            return _Bound(ts)
        i = 0
        while id_[i] == id_prev[i]:
            i += 1
        return _Bound(ts, id_[:i + 1])

    def initiate(self):
        fp = huella([id_ for _, id_ in self._items])
        return self._mensaje([(_INFINITO, FINGERPRINT, fp)])

    # -- reconciliación ------------------------------------------------
    def _lower_bound(self, bound):
        """Primer índice cuyo registro es >= bound."""
        lo, hi = 0, len(self._items)
        while lo < hi:
            mid = (lo + hi) // 2
            ts, id_ = self._items[mid]
            if bound.timestamp is None:
                menor = True
            elif ts != bound.timestamp:
                menor = ts < bound.timestamp
            else:
                menor = id_[:len(bound.prefijo)] < bound.prefijo
            if menor:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def reconcile(self, msg):
        msg = bytes(msg)
        if not msg:
            raise ValueError("mensaje vacío")
        if msg[0] != VERSION:
            return bytes([VERSION]), [], []
        if len(msg) == 1:
            return None, [], []

        rangos_in = []  # (desde_bound, bound, modo, payload_crudo)
        pos = 1
        prev_bound = _Bound(0)
        prev_ts = 0
        while pos < len(msg):
            delta, pos = _leer_varint(msg, pos)
            if delta == 0:
                bound_ts = None
            else:
                bound_ts = prev_ts + delta - 1
                if bound_ts > (1 << 63) - 1:
                    raise ValueError("timestamp de bound demasiado grande")
                prev_ts = bound_ts
            largo, pos = _leer_varint(msg, pos)
            if largo > 32:
                raise ValueError("prefijo de id demasiado largo")
            if pos + largo > len(msg):
                raise ValueError("mensaje truncado (prefijo)")
            prefijo = msg[pos:pos + largo]
            pos += largo
            bound = _Bound(bound_ts, prefijo)
            if bound.clave() < prev_bound.clave():
                raise ValueError("bounds fuera de orden")
            modo, pos = _leer_varint(msg, pos)
            if modo == SKIP:
                payload = None
            elif modo == FINGERPRINT:
                if pos + 16 > len(msg):
                    raise ValueError("mensaje truncado (fingerprint)")
                payload = msg[pos:pos + 16]
                pos += 16
            elif modo == IDLIST:
                cantidad, pos = _leer_varint(msg, pos)
                if pos + cantidad * 32 > len(msg):
                    raise ValueError("mensaje truncado (idlist)")
                payload = [msg[pos + i * 32:pos + (i + 1) * 32]
                           for i in range(cantidad)]
                pos += cantidad * 32
            else:
                raise ValueError(f"modo inválido: {modo}")
            rangos_in.append((prev_bound, bound, modo, payload))
            prev_bound = bound
            if bound_ts is None and pos < len(msg):
                raise ValueError("rangos después del bound infinito")
        if rangos_in[-1][1].timestamp is not None:
            # NIP-77: sin bound infinito se agrega un Skip implícito.
            rangos_in.append((prev_bound, _Bound(None), SKIP, None))

        salida = []  # (bound, modo, payload)
        have, need = [], []
        todo_skip = True
        for desde_bound, bound, modo, payload in rangos_in:
            desde = self._lower_bound(desde_bound)
            hasta = self._lower_bound(bound)
            if modo == SKIP:
                salida.append((bound, SKIP, b""))
            elif modo == FINGERPRINT:
                todo_skip = False
                propios = [id_ for _, id_ in self._items[desde:hasta]]
                if huella(propios) == payload:
                    salida.append((bound, SKIP, b""))
                elif hasta - desde <= UMBRAL_IDLIST:
                    salida.append((bound, IDLIST,
                                   self._payload_idlist(desde, hasta)))
                    self._idlist_enviados.add((desde_bound, bound))
                else:
                    self._partir(desde, hasta, bound, salida)
            else:  # IDLIST
                todo_skip = False
                suyos = set(payload)
                propios = [id_ for _, id_ in self._items[desde:hasta]]
                have += [i for i in propios if i not in suyos]
                need += [i for i in dict.fromkeys(payload)
                         if i not in set(propios)]
                if set(propios) == suyos:
                    salida.append((bound, SKIP, b""))
                elif (desde_bound, bound) in self._idlist_enviados:
                    # Ya le mandamos nuestro IdList de este rango: él ya
                    # aprendió; Skip cierra el rango.
                    salida.append((bound, SKIP, b""))
                else:
                    salida.append((bound, IDLIST,
                                   self._payload_idlist(desde, hasta)))
                    self._idlist_enviados.add((desde_bound, bound))
        if todo_skip:
            return None, have, need
        return self._mensaje(salida), have, need

    def _partir(self, desde, hasta, bound_final, salida):
        n = hasta - desde
        por_cubeta = -(-n // CUBETAS)  # ceil
        i = desde
        while i < hasta:
            j = min(i + por_cubeta, hasta)
            bound = bound_final if j == hasta else self._bound_entre(j)
            fp = huella([id_ for _, id_ in self._items[i:j]])
            salida.append((bound, FINGERPRINT, fp))
            i = j


# ---------------------------------------------------------------------
# Auto-test de vectores (mismos vectores que test/negentropy_test.dart)
# ---------------------------------------------------------------------

def _id(byte):
    return bytes([byte]) * 32


def _conversar(a, b, max_rondas=100):
    """Devuelve (have_a, need_a, have_b, need_b, rondas)."""
    have_a, need_a, have_b, need_b = [], [], [], []
    msg = a.initiate()
    for ronda in range(1, max_rondas + 1):
        msg, hb, nb = b.reconcile(msg)
        have_b += hb
        need_b += nb
        if msg is None:
            return have_a, need_a, have_b, need_b, ronda
        msg, ha, na = a.reconcile(msg)
        have_a += ha
        need_a += na
        if msg is None:
            return have_a, need_a, have_b, need_b, ronda
    raise AssertionError("no convergió")


def _autotest():
    # Varint base128 MSB primero.
    assert codificar_varint(0).hex() == "00"
    assert codificar_varint(127).hex() == "7f"
    assert codificar_varint(128).hex() == "8100"
    assert codificar_varint(300).hex() == "822c"
    assert codificar_varint(16384).hex() == "818000"

    # Fingerprint de conjunto vacío y de un id.
    assert huella([]).hex() == "7f9c9e31ac8256ca2f258583df262dbc"
    assert huella([_id(0)]).hex() == "1fd4247443c9440cb3c48c2885193719"
    assert huella([b"\x01" + b"\x00" * 31]).hex() == \
        "2e255099d6d6bee307c8e7075acc78f9"

    # Mensaje inicial: vacío y conjunto fijo.
    assert Negentropy([]).initiate().hex() == \
        "610000017f9c9e31ac8256ca2f258583df262dbc"
    fijo = [(1000, _id(0x11)), (1000, _id(0x22)), (2000, _id(0x33))]
    assert Negentropy(fijo).initiate().hex() == \
        "61000001269c730e8b5034c65f0d6f4ce45e4287"

    # Versión distinta -> [0x61]; truncados/modo inválido -> ValueError.
    assert Negentropy([]).reconcile(b"\x62\x00") == (b"\x61", [], [])
    for malo in (b"", b"\x61\x00\x00\x01\x00", b"\x61\x00\x00\x07",
                 b"\x61\x81"):
        try:
            Negentropy([]).reconcile(malo)
            raise AssertionError(f"debió fallar: {malo.hex()}")
        except ValueError:
            pass

    # Sin bound infinito: Skip implícito (NIP-77), no error.
    assert Negentropy([]).reconcile(b"\x61\x02\x00\x00") == (None, [], [])

    # Conjuntos iguales: Skip y termina, sin have/need.
    ha, na, hb, nb, _ = _conversar(Negentropy(fijo), Negentropy(fijo))
    assert ha == na == hb == nb == []

    # Difieren poco: ambos aprenden have/need exactos.
    a = Negentropy([(100, _id(1)), (200, _id(2)), (300, _id(3))])
    b = Negentropy([(100, _id(1)), (200, _id(9)), (400, _id(4))])
    ha, na, hb, nb, rondas = _conversar(a, b)
    assert sorted(ha) == [_id(2), _id(3)] and sorted(na) == [_id(4), _id(9)]
    assert sorted(hb) == [_id(4), _id(9)] and sorted(nb) == [_id(2), _id(3)]
    print(f"difieren poco: {rondas} rondas, ambos aprenden OK")

    # Aleatorio grande con solape parcial, timestamps repetidos.
    rng = random.Random(42)
    universo = [(rng.choice([1000, 1000, 2000, 3000, 5000]),
                 rng.randbytes(32)) for _ in range(600)]
    set_a = [r for r in universo if rng.random() < 0.7]
    set_b = [r for r in universo if rng.random() < 0.7]
    ids_a = {i for _, i in set_a}
    ids_b = {i for _, i in set_b}
    ha, na, hb, nb, rondas = _conversar(Negentropy(set_a),
                                        Negentropy(set_b))
    assert set(ha) == ids_a - ids_b and set(na) == ids_b - ids_a
    assert set(hb) == ids_b - ids_a and set(nb) == ids_a - ids_b
    assert len(ha) == len(set(ha)) and len(na) == len(set(na))
    print(f"aleatorio 600: |A|={len(ids_a)} |B|={len(ids_b)} "
          f"rondas={rondas} OK")

    # Uno vacío, otro con muchos.
    ha, na, hb, nb, rondas = _conversar(Negentropy([]),
                                        Negentropy(set_b))
    assert set(na) == ids_b and set(hb) == ids_b and ha == nb == []
    print(f"vacío vs {len(ids_b)}: rondas={rondas} OK")
    print("AUTO-TEST OK")


if __name__ == "__main__":
    _autotest()
