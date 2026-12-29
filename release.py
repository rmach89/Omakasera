#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Makes the files of a release in dist/. GitHub runs this when app/version.txt changes on main."""
import gzip
import io
import shutil
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def build():
    out, raw = HERE / "dist", io.BytesIO()
    out.mkdir(exist_ok=True)
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for path in [HERE / "install.sh", HERE / "LICENSE"] + sorted((HERE / "app").iterdir()):
            if path.is_file():
                item = tarfile.TarInfo(f"omakasera/{path.relative_to(HERE)}")
                item.size, item.mode = path.stat().st_size, 0o755 if path.suffix == ".sh" else 0o644
                with path.open("rb") as f:
                    tar.addfile(item, f)
    (out / "omakasera.tar.gz").write_bytes(gzip.compress(raw.getvalue(), 9, mtime=0))
    shutil.copy(HERE / "app/version.txt", out / "version.txt")


if __name__ == "__main__":
    build()
