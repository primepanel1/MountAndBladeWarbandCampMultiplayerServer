"""Probe Warband BRF mesh binary layout."""
import struct
from pathlib import Path

BRF = Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\MountBlade Warband\CommonRes\item_meshes1.brf"
)


def read_padded_name(data: bytes, off: int) -> tuple[str, int]:
    end = off
    while end < len(data) and data[end] != 0:
        end += 1
    name = data[off:end].decode("ascii", "replace")
    end += 1
    if (end - off) % 2:
        end += 1
    return name, end


def main() -> None:
    data = BRF.read_bytes()
    off = 4  # skip section count
    # rfver
    tag = data[off : off + 4].decode("ascii", "replace")
    off += 4
    ver = struct.unpack_from("<I", data, off)[0]
    off += 4
    sub = struct.unpack_from("<I", data, off)[0]
    off += 4
    print("rfver", tag, ver, sub)

    tag = data[off : off + 4].decode("ascii", "replace")
    off += 4
    mesh_count = struct.unpack_from("<I", data, off)[0]
    off += 4
    mesh_ver = struct.unpack_from("<I", data, off)[0]
    off += 4
    print("mesh", tag, mesh_count, mesh_ver)

    target = {"bread_a", "vaeg_helmet9", "full_plate_armor", "war_bow", "courser"}
    found: dict[str, int] = {}
    for i in range(mesh_count):
        start = off
        name, off = read_padded_name(data, off)
        flags = struct.unpack_from("<H", data, off)[0]
        off += 2
        mat_len = struct.unpack_from("<I", data, off)[0]
        off += 4
        material = data[off : off + mat_len].decode("ascii", "replace")
        off += mat_len
        if name in target:
            found[name] = start
            print(f"FOUND {name} at {start} flags={flags} mat={material} data_off={off}")
            print("  next64", data[off : off + 64].hex(" "))
        if i < 3:
            print(f"  [{i}] {name!r} flags={flags} mat={material!r} off={off}")

    print("found", found)


if __name__ == "__main__":
    main()
