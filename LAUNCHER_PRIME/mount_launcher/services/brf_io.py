"""Warband BRF binary I/O — OpenBRF saveLoad.cpp uyumlu."""

from __future__ import annotations

import struct
from typing import BinaryIO


class BrfReader:
    def __init__(self, data: bytes):
        self._data = data
        self._pos = 0
        self.glob_version = 0

    @property
    def pos(self) -> int:
        return self._pos

    def seek(self, pos: int) -> None:
        self._pos = pos

    def read(self, n: int) -> bytes:
        chunk = self._data[self._pos : self._pos + n]
        if len(chunk) != n:
            raise EOFError(f"expected {n} bytes at {self._pos}")
        self._pos += n
        return chunk

    def load_string(self) -> str:
        (length,) = struct.unpack_from("<I", self._data, self._pos)
        self._pos += 4
        raw = self.read(length)
        return raw.decode("ascii", "replace")

    def load_int(self) -> int:
        (value,) = struct.unpack_from("<i", self._data, self._pos)
        self._pos += 4
        return value

    def load_uint(self) -> int:
        (value,) = struct.unpack_from("<I", self._data, self._pos)
        self._pos += 4
        return value

    def load_float(self) -> float:
        (value,) = struct.unpack_from("<f", self._data, self._pos)
        self._pos += 4
        return value

    def load_byte(self) -> int:
        (value,) = struct.unpack_from("<B", self._data, self._pos)
        self._pos += 1
        return value

    def load_point3(self) -> tuple[float, float, float]:
        x = self.load_float()
        z = self.load_float()
        y = self.load_float()
        return x, y, z

    def load_point2(self) -> tuple[float, float]:
        return self.load_float(), self.load_float()

    def load_vector(self, loader) -> list:
        count = self.load_uint()
        return [loader() for _ in range(count)]

    def skip_vector_points(self) -> None:
        count = self.load_uint()
        self._pos += count * 12

    def skip_frame(self) -> None:
        self._pos += 4  # time
        self.skip_vector_points()  # pos
        self.skip_vector_points()  # norm


def load_string_file(f: BinaryIO) -> str:
    raw_len = f.read(4)
    if len(raw_len) != 4:
        raise EOFError("string length")
    (length,) = struct.unpack("<I", raw_len)
    return f.read(length).decode("ascii", "replace")
