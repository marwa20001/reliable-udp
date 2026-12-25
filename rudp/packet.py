"""Packet format.

    0      1        5        7        11
    +------+--------+--------+--------+-------------+
    | type | seq    | length | crc32  | payload ... |
    +------+--------+--------+--------+-------------+
     1 B    4 B      2 B      4 B      up to 1400 B

CRC32 covers the header (with the CRC field zeroed) and the payload, so any
corrupted packet is dropped by the receiver, as UDP's own checksum would.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

DATA, ACK, FIN, FIN_ACK = 1, 2, 3, 4
HEADER = struct.Struct("!BIHI")
MAX_PAYLOAD = 1400


class CorruptPacket(ValueError):
    pass


@dataclass(frozen=True)
class Packet:
    kind: int
    seq: int
    payload: bytes = b""

    def encode(self) -> bytes:
        if len(self.payload) > MAX_PAYLOAD:
            raise ValueError("payload too large")
        body = HEADER.pack(self.kind, self.seq, len(self.payload), 0) + self.payload
        crc = zlib.crc32(body) & 0xFFFFFFFF
        return HEADER.pack(self.kind, self.seq, len(self.payload), crc) + self.payload

    @classmethod
    def decode(cls, raw: bytes) -> "Packet":
        if len(raw) < HEADER.size:
            raise CorruptPacket("short packet")
        kind, seq, length, crc = HEADER.unpack_from(raw)
        payload = raw[HEADER.size :]
        if length != len(payload) or kind not in (DATA, ACK, FIN, FIN_ACK):
            raise CorruptPacket("bad header")
        check = zlib.crc32(HEADER.pack(kind, seq, length, 0) + payload) & 0xFFFFFFFF
        if check != crc:
            raise CorruptPacket("checksum mismatch")
        return cls(kind, seq, payload)


def segment(data: bytes, size: int = MAX_PAYLOAD) -> list[bytes]:
    return [data[i : i + size] for i in range(0, len(data), size)] or [b""]
