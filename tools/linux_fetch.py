"""Download the files of tools/linux_lock.json (or tools/mac_lock.json) into a folder and check each one's SHA256.

    python tools/linux_fetch.py E:/Lumen-linux/downloads            both Linux computers
    python tools/linux_fetch.py E:/Lumen-linux/downloads aarch64    one of them
    python tools/linux_fetch.py ~/Lumen/downloads arm64             a Mac with Apple's own chip
    ... --without imageio-ffmpeg                                    all but these (names with commas)

A file that is already there and right is not fetched again; a wrong one is never kept.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCKS = {"x86_64": HERE / "linux_lock.json", "aarch64": HERE / "linux_lock.json", "arm64": HERE / "mac_lock.json"}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def fetch(item: dict, folder: Path) -> str:
    """"there" or "fetched"; an error is raised, with nothing wrong left in the folder."""
    final = folder / item["file"]
    if final.is_file() and final.stat().st_size == item["size"] and digest(final) == item["sha256"]:
        return "there"
    part = final.with_name(final.name + ".part")
    for attempt in range(3):
        try:
            h = hashlib.sha256()
            req = urllib.request.Request(item["url"], headers={"User-Agent": "python-urllib"})
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:  # noqa: S310 (addresses from the lock)
                while block := r.read(1 << 20):
                    f.write(block)
                    h.update(block)
            if h.hexdigest() != item["sha256"]:
                raise ValueError(f"{item['file']}: the SHA256 is not the one written down")
            part.replace(final)
            return "fetched"
        except (OSError, ValueError):
            part.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    raise AssertionError


def files(arch: str) -> list[dict]:
    part = json.loads(LOCKS[arch].read_text(encoding="utf-8"))[arch]
    return [part["python"], *part["wheels"], *part["debs"]]


def main() -> int:
    args, without = sys.argv[1:], set()
    if "--without" in args:
        at = args.index("--without")
        without = set(args[at + 1].split(","))
        del args[at:at + 2]
    folder = Path(args[0])
    folder.mkdir(parents=True, exist_ok=True)
    wanted = {f["file"]: f for arch in (args[1:] or ["x86_64", "aarch64"]) for f in files(arch) if f.get("name") not in without}
    total, started = sum(f["size"] for f in wanted.values()), time.time()
    print(f"{len(wanted)} files, {total / 1e6:.0f} MB", flush=True)
    with ThreadPoolExecutor(6) as ex:
        done = list(ex.map(lambda f: fetch(f, folder), sorted(wanted.values(), key=lambda f: -f["size"])))
    print(f"ALL RIGHT: {done.count('fetched')} fetched, {done.count('there')} already there, every SHA256 checked, "
          f"{time.time() - started:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
