"""Zip a desktop build preserving Mac symlinks, or make a Linux tarball."""

from __future__ import annotations

import os
import stat
import sys
import tarfile
import zipfile
from pathlib import Path


def archive(src: Path, dest: Path) -> None:
    src = src.resolve(strict=True)
    name = src.name
    if not name.startswith("Astra-"):
        raise ValueError(f"Unexpected build directory: {src}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if "-linux-" in name:

        def normalize(info: tarfile.TarInfo) -> tarfile.TarInfo:
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            return info

        with tarfile.open(dest, "w:gz", compresslevel=6, dereference=False) as bundle:
            bundle.add(src, arcname="Astra", filter=normalize)
        with tarfile.open(dest, "r:gz") as check:
            assert check.getmember("Astra/Astra").mode & 0o100
            assert check.getmember("Astra/resources/app.asar").size > 10_000_000
            for member in check:
                if member.isfile():
                    stream = check.extractfile(member)
                    if stream is None:
                        raise ValueError(member.name)
                    while stream.read(1024 * 1024):
                        pass
    else:
        mac = "-darwin-" in name
        if mac and os.name == "nt":
            raise ValueError("Create Mac ZIP archives on a POSIX filesystem")
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for path in sorted(src.rglob("*")):
                relative = path.relative_to(src).as_posix()
                path_in_zip = relative if mac else "Astra/" + relative
                if path.is_symlink():
                    link = os.readlink(path)
                    assert not os.path.isabs(link) and path.resolve().is_relative_to(src)
                    info = zipfile.ZipInfo(path_in_zip)
                    info.create_system = 3
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    zf.writestr(info, link.encode("utf-8"))
                else:
                    zf.write(path, path_in_zip)
        with zipfile.ZipFile(dest) as check_zip:
            assert check_zip.testzip() is None
            if mac:
                exe = check_zip.getinfo("Astra.app/Contents/MacOS/Astra")
                assert (exe.external_attr >> 16) & 0o100
                links = [f for f in check_zip.infolist() if stat.S_ISLNK(f.external_attr >> 16)]
                assert len(links) >= 4
            else:
                assert check_zip.getinfo("Astra/Astra.exe").file_size > 1_000_000
    print(dest.name, dest.stat().st_size, "bytes, archive checked")


if __name__ == "__main__":
    archive(Path(sys.argv[1]), Path(sys.argv[2]))
