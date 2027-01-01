"""Reads Warband's .brf files: meshes with their skinning and vertex
animation, materials, skeletons and skeletal animations.

Coordinates stay as the file has them: right-handed, z up.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

TANGENTS = 1 << 16


@dataclass
class Mesh:
    name: str
    flags: int
    material: str
    points: np.ndarray                  # n x 3
    rig: list                           # (bone, [(point, weight), ...]) as arrays
    frames: list                        # (time, points, normals) after the first one
    vertex: np.ndarray                  # structured: point, colour, normal, uv
    faces: np.ndarray                   # m x 3


@dataclass
class Material:
    name: str
    flags: int
    shader: str
    diffuse: str
    diffuse2: str
    bump: str
    enviro: str
    specular_map: str
    specular: tuple


@dataclass
class Bone:
    name: str
    parent: int
    matrix: np.ndarray                  # 4 x 4, to the parent


@dataclass
class Skeleton:
    name: str
    bones: list


@dataclass
class Animation:
    name: str
    turns: list                         # per bone: TURN, quaternions x y z w
    moves: np.ndarray                   # MOVE, where the root is


@dataclass
class Brf:
    meshes: dict = field(default_factory=dict)
    materials: dict = field(default_factory=dict)
    skeletons: dict = field(default_factory=dict)
    animations: dict = field(default_factory=dict)


VERTEX = {
    0: np.dtype([("point", "<i4"), ("colour", "<u4"), ("normal", "<f4", 3), ("uv", "<f4", 2), ("uv2", "<f4", 2)]),
    1: np.dtype([("point", "<i4"), ("colour", "<u4"), ("normal", "<f4", 3), ("tangent", "<f4", 3),
                 ("side", "u1"), ("uv", "<f4", 2)]),
    2: np.dtype([("point", "<i4"), ("colour", "<u4"), ("normal", "<f4", 3), ("uv", "<f4", 2)]),
}
PAIR = np.dtype([("point", "<i4"), ("weight", "<f4")])
TURN = np.dtype([("frame", "<i4"), ("q", "<f4", 4)])
MOVE = np.dtype([("frame", "<i4"), ("p", "<f4", 3)])


class Reader:
    def __init__(self, data: bytes):
        self.data, self.at, self.version = data, 0, 0

    def int(self) -> int:
        v, = struct.unpack_from("<i", self.data, self.at)
        self.at += 4
        return v

    def floats(self, n: int) -> tuple:
        v = struct.unpack_from("<%df" % n, self.data, self.at)
        self.at += 4 * n
        return v

    def text(self) -> str:
        n = self.int()
        if not 0 <= n <= 4096 or self.at + n > len(self.data):
            raise ValueError("no text at %d" % (self.at - 4))
        v = self.data[self.at:self.at + n]
        self.at += n
        return v.decode("latin-1")

    def many(self, dtype, count: int | None = None) -> np.ndarray:
        dtype = np.dtype(dtype)
        n = self.int() if count is None else count
        if n < 0 or self.at + n * dtype.itemsize > len(self.data):
            raise ValueError("no list of %d at %d" % (n, self.at))
        v = np.frombuffer(self.data, dtype, n, self.at)
        self.at += n * dtype.itemsize
        return v

    def points(self) -> np.ndarray:
        return self.many(("<f4", 3))

    # ---- one of each kind
    def mesh(self) -> Mesh:
        name, flags, material = self.text(), self.int(), self.text()
        kind = 0 if not self.version else 1 if flags & TANGENTS else 2
        points = self.points()
        rig = [(self.int(), self.many(PAIR)) for _ in range(self.int())]
        frames = [(self.int(), self.points(), self.points()) for _ in range(self.int())]
        vertex = self.many(VERTEX[kind])
        return Mesh(name, flags, material, points, rig, frames, vertex, self.many(("<i4", 3)))

    def material(self) -> Material:
        name, flags = self.text(), self.int()
        return Material(name, flags, *(self.text() for _ in range(6)), self.floats(4))

    def texture(self) -> None:
        self.text(), self.int()

    def shader(self) -> None:
        self.text(), self.int(), self.int(), self.text(), self.text(), self.many(("<i4", 4))

    def body_part(self, kind: str) -> None:
        if kind == "manifold":
            self.points()
            for _ in range(self.int()):
                self.int(), self.int(), self.many("<i4")
        elif kind == "capsule":
            self.floats(7), self.int()
        elif kind == "sphere":
            self.floats(4), self.int()
        elif kind == "face":
            self.points(), self.int()
        else:
            raise ValueError("unknown body part %r at %d" % (kind, self.at))

    def body(self) -> None:
        self.text()
        kind = self.text()
        if kind == "composite":
            for _ in range(self.int()):
                self.body_part(self.text())
        else:
            self.body_part(kind)

    def skeleton(self) -> "Skeleton":
        name, bones = self.text(), []
        for _ in range(self.int()):
            parent, bone = self.int(), self.text()
            self.int()
            m = np.eye(4, dtype=np.float32)
            m[:3, :] = np.array(self.floats(12), np.float32).reshape(4, 3).T      # three axes, then the place
            bones.append(Bone(bone, parent, m))
        return Skeleton(name, bones)

    def skeleton_anim(self) -> Animation:
        name = self.text()
        return Animation(name, [self.many(TURN) for _ in range(self.int())], self.many(MOVE))


def read(path: Path) -> Brf:
    r, out = Reader(Path(path).read_bytes()), Brf()
    keep = {"mesh": out.meshes, "material": out.materials, "skeleton": out.skeletons, "skeleton_anim": out.animations}
    while True:
        section = r.text()
        if section == "end":
            return out
        if section == "rfver ":
            r.version = r.int()
            continue
        one = {"mesh": r.mesh, "material": r.material, "texture": r.texture, "shader": r.shader, "body": r.body,
               "skeleton": r.skeleton, "skeleton_anim": r.skeleton_anim}.get(section)
        if one is None:
            raise ValueError("unknown section %r at %d" % (section, r.at))
        for _ in range(r.int()):
            got = one()
            if section in keep:
                keep[section].setdefault(got.name, got)
