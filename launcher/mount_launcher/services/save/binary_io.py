"""Warband .sav binary okuyucu."""

from __future__ import annotations

import struct
from io import BytesIO


class SavReader:
    __slots__ = ("_buf", "_pos")

    def __init__(self, data: bytes):
        self._buf = data
        self._pos = 0

    @property
    def pos(self) -> int:
        return self._pos

    def read(self, n: int) -> bytes:
        chunk = self._buf[self._pos : self._pos + n]
        if len(chunk) < n:
            raise EOFError(f"Beklenenden kısa save ({self._pos}+{n} > {len(self._buf)})")
        self._pos += n
        return chunk

    def i32(self) -> int:
        v, = struct.unpack_from("<i", self._buf, self._pos)
        self._pos += 4
        return v

    def u32(self) -> int:
        v, = struct.unpack_from("<I", self._buf, self._pos)
        self._pos += 4
        return v

    def i64(self) -> int:
        v, = struct.unpack_from("<q", self._buf, self._pos)
        self._pos += 8
        return v

    def u64(self) -> int:
        v, = struct.unpack_from("<Q", self._buf, self._pos)
        self._pos += 8
        return v

    def f32(self) -> float:
        v, = struct.unpack_from("<f", self._buf, self._pos)
        self._pos += 4
        return float(v)

    def string(self) -> str:
        n = self.i32()
        if n < 0 or n > 1_000_000:
            raise ValueError(f"Geçersiz string uzunluğu: {n}")
        if n == 0:
            return ""
        raw = self.read(n)
        return raw.decode("utf-8", errors="replace")

    def bool32(self) -> bool:
        return self.i32() != 0

    def bool8(self) -> bool:
        return self.read(1)[0] != 0

    def skip(self, n: int) -> None:
        self._pos += n

    def bytes_view(self) -> bytes:
        return self._buf
