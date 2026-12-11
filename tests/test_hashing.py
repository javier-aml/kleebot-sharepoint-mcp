import base64
import os

from sharepoint_mcp.hashing import QuickXorHash, quickxorhash


def referencia(data: bytes) -> str:
    """Implementación byte a byte, tal como la describe Microsoft."""
    bits = 0
    for i, b in enumerate(data):
        pos = (i * 11) % 160
        v = b << pos
        bits ^= (v & ((1 << 160) - 1)) | (v >> 160)
    out = bytearray(bits.to_bytes(20, "little"))
    for i, b in enumerate(len(data).to_bytes(8, "little")):
        out[12 + i] ^= b
    return base64.b64encode(bytes(out)).decode()


def test_vacio():
    assert quickxorhash(b"") == "AAAAAAAAAAAAAAAAAAAAAAAAAAA="


def test_coincide_con_referencia_en_bloques_irregulares():
    data = os.urandom(5000)
    h = QuickXorHash()
    for start in range(0, len(data), 333):
        h.update(data[start : start + 333])
    assert h.digest_b64() == referencia(data) == quickxorhash(data)
