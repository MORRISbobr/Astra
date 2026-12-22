"""Static integrity checks on a single-architecture local test build of Astra.app.

Checks Mach-O page digests, the bundle's Info.plist and app.asar hash.
This is not a Gatekeeper assessment or a certificate check. Test on a real Mac too.
"""

from __future__ import annotations

import hashlib
import os
import plistlib
import struct
import sys
from pathlib import Path


def check_binary(path: Path, cpu: int, root: Path) -> int:
    data = path.read_bytes()
    magic, actual_cpu, _, _, ncmds = struct.unpack_from("<5I", data)
    assert magic == 0xFEEDFACF and actual_cpu == cpu, path
    ptr = 32
    for _ in range(ncmds):
        kind, size = struct.unpack_from("<II", data, ptr)
        if kind == 0x1D:
            begin, amount = struct.unpack_from("<II", data, ptr + 8)
            break
        ptr += size
    else:
        raise ValueError(f"No LC_CODE_SIGNATURE in {path}")
    assert begin + amount <= len(data)
    magic, size, entries = struct.unpack_from(">3I", data, begin)
    assert magic == 0xFADE0CC0 and size <= amount
    slots = dict(struct.unpack_from(">II", data, begin + 12 + 8 * i) for i in range(entries))
    directory = begin + slots[0]
    magic, _, _, flags, offset, _, special, blocks, limit = struct.unpack_from(
        ">9I", data, directory
    )
    length, alg, _, bits = struct.unpack_from(">4B", data, directory + 36)
    assert magic == 0xFADE0C02 and limit == begin and length == 32 and alg == 2, path
    assert flags & 2  # This verifier is for the local ad hoc builds only.
    blocksize = 2**bits
    assert blocks == (limit + blocksize - 1) // blocksize
    start = directory + offset
    for i in range(blocks):
        calculated = hashlib.sha256(data[blocksize * i : min(blocksize * (i + 1), limit)]).digest()
        expected = data[start + length * i : start + length * (i + 1)]
        assert expected == calculated, (path, i)
    if path == root / "MacOS/Astra":
        assert special >= 3
        for slot, resource in [(1, "Info.plist"), (3, "_CodeSignature/CodeResources")]:
            before = start - slot * length
            assert (
                hashlib.sha256((root / resource).read_bytes()).digest()
                == data[before : before + length]
            )
    return int(blocks)


def audit(app: Path, arch: str) -> None:
    if not __debug__:
        raise ValueError("Enable assertions for this check")
    cpu = {"arm64": 0x0100000C, "x64": 0x01000007}[arch]
    root = app.resolve() / "Contents"
    meta = plistlib.loads((root / "Info.plist").read_bytes())
    assert meta["CFBundleExecutable"] == "Astra" and meta["CFBundleIdentifier"] == "org.astra.a1"
    assert (root / "Resources" / meta["CFBundleIconFile"]).is_file()
    resources = plistlib.loads((root / "_CodeSignature/CodeResources").read_bytes())["files2"]
    asar = "Resources/app.asar"
    assert hashlib.sha256((root / asar).read_bytes()).digest() == resources[asar]["hash2"]
    links = files = blocks = 0
    for path in root.rglob("*"):
        if path.is_symlink():
            assert path.exists() and path.resolve().is_relative_to(root), path
            links += 1
        elif path.is_file():
            with path.open("rb") as binary:
                if binary.read(4) != b"\xcf\xfa\xed\xfe":
                    continue
            assert os.access(path, os.X_OK) or path.suffix == ".dylib", path
            blocks += check_binary(path, cpu, root)
            files += 1
    assert files >= 10 and links >= 4
    print(
        arch,
        "minimum:",
        meta["LSMinimumSystemVersion"],
        "Mach-O:",
        files,
        "pages:",
        blocks,
        "links:",
        links,
        "OK",
    )


if __name__ == "__main__":
    audit(Path(sys.argv[1]), sys.argv[2])
