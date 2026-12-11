"""QuickXorHash, el hash que SharePoint calcula para cada archivo (file.hashes.quickXorHash).

Cada byte i se XOR-ea en la posición (11 * i) mod 160 de un registro de 160 bits; al final se
XOR-ea la longitud (64 bits, little endian) en los últimos 8 bytes. Como 11 y 160 son primos
entre sí, los bytes con el mismo i mod 160 caen en la misma posición: se acumulan por bloques de
160 bytes y se rotan una sola vez al final.
"""

import base64

_WIDTH = 160
_BLOCK = 160
_MASK = (1 << _WIDTH) - 1


class QuickXorHash:
    def __init__(self) -> None:
        self._acc = 0
        self._pending = b""
        self._length = 0

    def update(self, data: bytes) -> None:
        self._length += len(data)
        data = self._pending + data
        full = len(data) - len(data) % _BLOCK
        acc = self._acc
        for start in range(0, full, _BLOCK):
            acc ^= int.from_bytes(data[start : start + _BLOCK], "little")
        self._acc = acc
        self._pending = data[full:]

    def digest_b64(self) -> str:
        acc = self._acc ^ int.from_bytes(self._pending.ljust(_BLOCK, b"\0"), "little")
        column = acc.to_bytes(_BLOCK, "little")
        result = 0
        for k, value in enumerate(column):
            if value:
                rotated = value << ((11 * k) % _WIDTH)
                result ^= (rotated & _MASK) | (rotated >> _WIDTH)
        out = bytearray(result.to_bytes(_WIDTH // 8, "little"))
        for i, b in enumerate(self._length.to_bytes(8, "little")):
            out[_WIDTH // 8 - 8 + i] ^= b
        return base64.b64encode(bytes(out)).decode()


def quickxorhash(data: bytes) -> str:
    h = QuickXorHash()
    h.update(data)
    return h.digest_b64()
