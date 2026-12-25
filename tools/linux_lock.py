"""The exact files the Linux Lumen is made of: tools/linux_lock.json, read by tools/make_linux.py.

    python tools/linux_lock.py            write the list again (asks PyPI and GitHub; downloads nothing)
    python tools/linux_lock.py --show     what is in it, with sizes

pip on Windows cannot work this out: it reads "only on Linux" from the computer it runs on, so SecretStorage (the
keys' safe on a Linux desktop) would be left out and Windows' own pieces brought in. Here every library's needs are
read as a Linux computer reads them, and each file is written down with its address, size and SHA256.

Two computers:
  x86_64   the usual PC. Qt 6.12, the same as on Windows: glibc 2.34 and later (Ubuntu 22.04, Debian 12, Fedora 35 ...)
  aarch64  ARM boards and laptops. Qt's newer ARM builds want glibc 2.39, which Debian 12 and Raspberry Pi OS on it do
           not have; 6.8.0.2 is the last one that runs there (glibc 2.31).
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

HERE = Path(__file__).resolve().parent
LOCK = HERE / "linux_lock.json"
PYTHON = (3, 12)  # the same Python as the Windows download
PYTHON_REPO = "astral-sh/python-build-standalone"

COMMON = ["jsonschema==4.26.0", "referencing==0.37.0", "rfc3339-validator==0.1.4", "httpx==0.28.1", "fastapi==0.162.0",
          "uvicorn==0.54.0", "tree-sitter==0.26.0", "tree-sitter-javascript==0.25.0", "tree-sitter-typescript==0.23.2",
          "keyring==25.7.0", "pillow==13.0.0", "pytest==9.1.1", "playwright>=1.45,<2", "pypdf>=5,<8",
          "imageio-ffmpeg==0.8.2",  # only its ffmpeg is taken, for CodeCut's tools folder (tools/make_linux.py)
          "python-xlib==0.33"]  # X11: a tool's window inside Lumen's, and working in other windows (Windows has its own for both)
WANTED = {"x86_64": [*COMMON, "PySide6==6.12.0", "PySide6-Essentials==6.12.0", "PySide6-Addons==6.12.0", "shiboken6==6.12.0",
                     "PySide6-WebEngine==6.12.0.140"],
          "aarch64": [*COMMON, "PySide6==6.8.0.2", "PySide6-Essentials==6.8.0.2", "PySide6-Addons==6.8.0.2", "shiboken6==6.8.0.2"]}
GLIBC = {"x86_64": (2, 34), "aarch64": (2, 31)}
# Small libraries Qt asks for that many desktops do not have, in the order they need each other. Debian's builds, their
# SHA256 as Debian's signed lists give them:
#   X11's helpers and the keyboard's pair (Debian 12), for both computers: (path, amd64's sha256 and size, arm64's)
#   the ARM Qt was built on Debian 11 and asks for that release's image libraries, which nothing newer has
DEBS = [
    ("libx/libxcb/libxcb-xkb1_1.15-1", ("1dc2f0de8576b1855b451a7e2a7163ecb5be08f8384f49655414714b48f6fa1b", 128928),
     ("d1a74e9e13377ed60efed78c8dbe010fa0a972d476ca9aa70e11dc51f7313cde", 128092)),
    ("libx/libxkbcommon/libxkbcommon0_1.5.0-1", ("e3fe045b9a33a101de1c5a912a4a10928db055c3f68930f47eccbb44d7c7d54e", 106108),
     ("ec518d8a19796a399ab95e7bc4dfbb6bd2ed8e151f77b222df26208db412d852", 100032)),
    ("libx/libxkbcommon/libxkbcommon-x11-0_1.5.0-1", ("9b34d760f0ca0f125419a6becc6492c489f0371953ef42caad3401199a497ff5", 15576),
     ("2b17d69eb6791b3c185fb63e44ceaccd7a2c82e3893b89fea2b38eced4ca0297", 14576)),
    ("x/xcb-util/libxcb-util1_0.4.0-1+b1", ("4c48af51fb2ac1be0490067e7450aeda27bf6c6c395165de02199eee4835336f", 23248),
     ("1d5d135c2e5965a7f79e0109da184ca1daff7e1475b69a0481208a7fea0be14e", 23184)),
    ("x/xcb-util-renderutil/libxcb-render-util0_0.3.9-1+b1", ("be4b38a63e65c84e2f1322f044d05a9baa677e0f3dc68b742a0a109a3ff40ae9", 18252),
     ("3d2ed6974f414cd5da7abff2f55c6f2e534155ccc53b00719f5d4116b91fe1a6", 17508)),
    ("x/xcb-util-image/libxcb-image0_0.4.0-2", ("a475522faef7672ca065fdcd2594bc755bfcc4d819909f9d944e8c002b4460d1", 22944),
     ("c062a08836c7c831b9d470876fb790470f5a0864de5ed1ffc57bb59ebe97522b", 22436)),
    ("x/xcb-util-keysyms/libxcb-keysyms1_0.4.0-1+b2", ("aed1436db9a3e63b10d00c4ed16248b5c82b5dd2963a83a761f406af65eb4b49", 16416),
     ("7fcd8c1489db59403079e0c495999e68e91210553ed3cf4ee91eb6a3793ca572", 16016)),
    ("x/xcb-util-wm/libxcb-icccm4_0.4.1-1.1", ("f323194cb04cd4e5ae064fafec39db6dcf8a431cbd65a0bc53fa6c359862d8ff", 27436),
     ("fae1ce96d05aa7728ca42a1c3802febdc604781276d067e3c8bfb4898cfd4fe7", 26860)),
    ("x/xcb-util-cursor/libxcb-cursor0_0.1.4-1", ("a4b3c32dc008275ffcacccc1c77c030f01aad38e232e05d5ad116b76656c607c", 16664),
     ("e475afb7dc5927e7fee2cca245e85a77d50849ab2da85eb9da6200740f53ea09", 16568)),
    ("j/jbigkit/libjbig0_2.1-3.1+b2", None, ("b71b3e62e162f64cb24466bf7c6e40b05ce2a67ca7fed26d267d498f2896d549", 27756)),
    ("libd/libdeflate/libdeflate0_1.7-1", None, ("a1adc22600ea5e44e8ea715972ac2af7994cc7ff4d94bba8e8b01abb9ddbdfd0", 47684)),
    ("libj/libjpeg-turbo/libjpeg62-turbo_2.0.6-4", None, ("8903394de23dc6ead5abfc80972c8fd44300c9903ad4589d0df926e71977d881", 133464)),
    ("libw/libwebp/libwebp6_0.6.1-2.1+deb11u2", None, ("edeb260e528fecae77457a63a468e55837a98079fdd7f1e20e9813c358f8c755", 243732)),
    ("libw/libwebp/libwebpdemux2_0.6.1-2.1+deb11u2", None, ("9b5be2be2a22241d748f9d6f32fafa240a3a55cf63cfdfe20af8edd6a914afd3", 87608)),
    ("libw/libwebp/libwebpmux3_0.6.1-2.1+deb11u2", None, ("d51a27de565b736ba5a4a443399beb692d5aaf0c488b7f014c94f5e5c7f5bf31", 96732)),
    ("t/tiff/libtiff5_4.2.0-1+deb11u5", None, ("6896296ef6193ff77434c5d1d09dd9a333633f7a208ab1cc7de3b286d2d45824", 277728)),
]


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "python-urllib", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (PyPI's and GitHub's own APIs)
        return json.loads(r.read().decode("utf-8"))


_seen: dict[str, dict] = {}


def about(name: str, version: str | None = None) -> dict:
    url = f"https://pypi.org/pypi/{name}/{version}/json" if version else f"https://pypi.org/pypi/{name}/json"
    if url not in _seen:
        _seen[url] = fetch(url)
    return _seen[url]


def environment(arch: str) -> dict:
    full = ".".join(map(str, PYTHON))
    return {"os_name": "posix", "sys_platform": "linux", "platform_system": "Linux", "platform_machine": arch, "platform_release": "",
            "platform_version": "", "python_version": full, "python_full_version": full + ".0", "implementation_name": "cpython",
            "implementation_version": full + ".0", "platform_python_implementation": "CPython", "extra": ""}


def fits(filename: str, arch: str) -> int | None:
    """How well a wheel suits this computer (more is better), None when it does not run there."""
    _, _, _, tags = parse_wheel_filename(filename)
    best = None
    for tag in tags:
        python = re.fullmatch(r"(cp|py)3(\d*)", tag.interpreter)
        if not python:
            continue
        minor = int(python.group(2) or 0)
        exact = tag.interpreter == f"cp3{PYTHON[1]}" and tag.abi in (f"cp3{PYTHON[1]}", "abi3", "none")
        stable = python.group(1) == "cp" and tag.abi == "abi3" and minor <= PYTHON[1]
        pure = python.group(1) == "py" and tag.abi == "none" and minor <= PYTHON[1]
        if not (exact or stable or pure):
            continue
        if tag.platform == "any":
            score = 1
        else:
            m = re.fullmatch(r"manylinux_(\d+)_(\d+)_(\w+)", tag.platform)
            old = {"manylinux2014": (2, 17), "manylinux2010": (2, 12), "manylinux1": (2, 5)}
            legacy = re.fullmatch(r"(manylinux2014|manylinux2010|manylinux1)_(\w+)", tag.platform)
            glibc, machine = ((int(m.group(1)), int(m.group(2))), m.group(3)) if m else (old[legacy.group(1)], legacy.group(2)) if legacy else (None, None)
            if machine != arch or glibc > GLIBC[arch]:
                continue
            score = 100 + glibc[1]
        best = max(best or 0, score + (1000 if exact else 500 if stable else 0))
    return best


def wheel(name: str, version: str, arch: str) -> dict | None:
    files = [(fits(f["filename"], arch), f) for f in about(name, version)["urls"] if f["packagetype"] == "bdist_wheel" and not f.get("yanked")]
    files = [(s, f) for s, f in files if s]
    return max(files, key=lambda p: p[0])[1] if files else None


def resolve(arch: str) -> list[dict]:
    env = environment(arch)
    rules: dict[str, SpecifierSet] = {}
    asked: dict[str, set] = {}
    names: dict[str, str] = {}

    def add(text: str, extras: frozenset = frozenset()) -> str | None:
        r = Requirement(text)
        if r.marker and not any(r.marker.evaluate({**env, "extra": e}) for e in (extras or {""})):
            return None
        key = canonicalize_name(r.name)
        names.setdefault(key, r.name)
        rules[key] = rules.get(key, SpecifierSet()) & r.specifier
        asked.setdefault(key, set()).update(r.extras)
        return key

    for line in WANTED[arch]:
        add(line)
    picked: dict[str, dict] = {}
    for _ in range(12):  # until nothing new is asked for
        before = {k: (str(v), frozenset(asked[k])) for k, v in rules.items()}
        with ThreadPoolExecutor(12) as ex:
            list(ex.map(lambda k: about(names[k]), rules))

        def choose(key):
            versions = sorted((Version(v) for v in about(names[key])["releases"] if about(names[key])["releases"][v]), reverse=True)
            for v in versions:
                if v.is_prerelease or v not in rules[key]:
                    continue
                f = wheel(names[key], str(v), arch)
                if f:
                    return key, str(v), f
            raise SystemExit(f"{names[key]}: no version {rules[key]} has a file for {arch}")

        with ThreadPoolExecutor(12) as ex:
            for key, version, f in ex.map(choose, list(rules)):
                picked[key] = {"name": names[key], "version": version, "file": f["filename"], "url": f["url"], "size": f["size"],
                               "sha256": f["digests"]["sha256"]}
        for key in list(picked):
            for need in about(names[key], picked[key]["version"])["info"].get("requires_dist") or []:
                add(need, frozenset(asked[key]) | {""} if asked[key] else frozenset())
        if before == {k: (str(v), frozenset(asked[k])) for k, v in rules.items()}:
            return [picked[k] for k in sorted(picked)]
    raise SystemExit("the libraries' needs did not settle")


def python(arch: str) -> dict:
    release = fetch(f"https://api.github.com/repos/{PYTHON_REPO}/releases/latest")
    want = re.compile(rf"cpython-({PYTHON[0]}\.{PYTHON[1]}\.\d+)\+\d+-{arch}-unknown-linux-gnu-install_only_stripped\.tar\.gz")
    asset = next(a for a in release["assets"] if want.fullmatch(a["name"]))
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:"):
        raise SystemExit("the Python release gives no SHA256")
    return {"version": want.fullmatch(asset["name"]).group(1), "file": asset["name"], "url": asset["browser_download_url"],
            "size": asset["size"], "sha256": digest[7:]}


def debs(arch: str) -> list[dict]:
    out = []
    for path, pc, arm in DEBS:
        got = pc if arch == "x86_64" else arm
        if got is None:
            continue
        folder, name = path.rsplit("/", 1)
        file = f"{name}_{'amd64' if arch == 'x86_64' else 'arm64'}.deb"
        out.append({"file": file, "url": f"https://deb.debian.org/debian/pool/main/{folder}/{file.replace('+', '%2b')}", "size": got[1], "sha256": got[0]})
    return out


def show(lock: dict) -> None:
    for arch, part in lock.items():
        total = part["python"]["size"] + sum(w["size"] for w in part["wheels"])
        print(f"{arch}: Python {part['python']['version']} ({part['python']['size'] / 1e6:.0f} MB) + {len(part['wheels'])} libraries, "
              f"{total / 1e6:.0f} MB together")
        for w in sorted(part["wheels"], key=lambda w: -w["size"]):
            print(f"    {w['name']} {w['version']}  {w['size'] / 1e6:.1f} MB" if w["size"] > 3e6 else f"    {w['name']} {w['version']}")


def main() -> int:
    if "--show" not in sys.argv:
        with ThreadPoolExecutor(4) as ex:
            wheels = dict(zip(WANTED, ex.map(resolve, WANTED)))
            pythons = dict(zip(WANTED, ex.map(python, WANTED)))
        lock = {arch: {"python": pythons[arch], "wheels": wheels[arch], "debs": debs(arch)} for arch in WANTED}
        LOCK.write_text(json.dumps(lock, indent=1) + "\n", encoding="utf-8", newline="\n")
    show(json.loads(LOCK.read_text(encoding="utf-8")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
