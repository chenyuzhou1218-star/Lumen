"""Build the portable Lumen for Windows: Lumen with its own Python inside the folder, nothing to install.

    py -3.12 tools\\make_portable.py --embed python-3.12.10-embed-amd64.zip --out D:\\build

Steps:
  1. the committed files of this repository (git archive HEAD: nothing local or private comes along) into <out>\\Lumen
  2. the official embeddable Python (python.org, "Windows embeddable package (64-bit)") into <out>\\Lumen\\python
  3. Lumen's libraries and the tools' libraries into that Python; CodePDF's into tools\\codepdf\\libs
  4. <out>\\Lumen-windows.zip

Run it with the same Python version as the embeddable package: the libraries pip picks are built for the Python
that runs pip. Lumen.cmd and the launchers in shortcuts\\ use python\\pythonw.exe when it is there.
"""

from __future__ import annotations

import argparse
import io
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# requirements-dev.txt lines a user of Lumen does not need: pytest's plugins for Lumen's own tests. pytest itself stays - Lumen
# runs the user's project tests with it, and its members are told to use it rather than install one (agents/testrun.py)
TEST_ONLY = ("pytest-",)


def say(text: str) -> None:
    print(text, flush=True)


def requirements(target: Path) -> Path:
    """Lumen's own libraries (requirements-dev.txt without pytest's plugins and the editable install of daemon\\,
    which python\\Lib\\site-packages\\lumen.pth stands in for) and the tools' (tools\\codecut\\requirements.txt)."""
    lines = []
    for name in ("requirements-dev.txt", "tools/codecut/requirements.txt"):
        for line in (REPO / name).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("-e") or line.split("=")[0].split(">")[0].strip().startswith(TEST_ONLY):
                continue
            lines.append(line)
    out = target / "requirements-portable.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def pip(*args: str) -> None:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", *args]
    say("  " + " ".join(cmd[3:]))
    subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--embed", required=True, type=Path, help="python-3.x.y-embed-amd64.zip from python.org")
    ap.add_argument("--out", required=True, type=Path, help="folder the build goes in (Lumen\\ and Lumen-windows.zip)")
    ap.add_argument("--no-zip", action="store_true", help="leave the folder, make no zip")
    a = ap.parse_args()

    found = re.search(r"python-(\d+)\.(\d+)\.(\d+)-embed-amd64\.zip$", a.embed.name)
    mine = tuple(sys.version_info[:3])
    if not found or tuple(int(x) for x in found.groups()) != mine:
        say(f"The embeddable package must be Python {'.'.join(map(str, mine))} (the Python running this), "
            f"64-bit: python-{'.'.join(map(str, mine))}-embed-amd64.zip")
        return 1

    out = a.out.resolve()
    lumen = out / "Lumen"
    if lumen.exists():
        say(f"{lumen} already exists: remove it first, or give another --out.")
        return 1
    out.mkdir(parents=True, exist_ok=True)

    say("1/4 Lumen's committed files")
    # the download website (site/, its film and pictures) and the CI settings are not part of the program
    tar = subprocess.run(["git", "-C", str(REPO), "archive", "--format=tar", "HEAD", "--", ".", ":(exclude)site", ":(exclude).github"],
                         check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(lumen, filter="data")
    for cmd in lumen.rglob("*.cmd"):  # cmd.exe wants CRLF; git archive leaves what the repository stores
        text = cmd.read_bytes().replace(b"\r\n", b"\n")
        cmd.write_bytes(text.replace(b"\n", b"\r\n"))

    say("2/4 Python " + ".".join(map(str, mine)))
    py = lumen / "python"
    with zipfile.ZipFile(a.embed) as z:
        z.extractall(py)
    # python3XX._pth stays: it keeps the Python installed on the computer (registry entries, folders) out. It lists
    # the search path; portable_start.py puts back what its isolation drops (the script's folder, PYTHONPATH,
    # PYTHONIOENCODING)
    pth = next(py.glob("python3*._pth"))
    pth.write_text(f"python{mine[0]}{mine[1]}.zip\n.\nLib\\site-packages\nimport site\n", encoding="utf-8")
    site = py / "Lib" / "site-packages"
    site.mkdir(parents=True)
    shutil.copyfile(REPO / "tools" / "portable_start.py", site / "_lumen_portable.py")
    (site / "_lumen_portable.pth").write_text("import _lumen_portable\n", encoding="utf-8")
    (site / "lumen.pth").write_text("../../../daemon\n", encoding="utf-8")  # codedoctor, from Lumen\daemon

    say("3/4 Libraries")
    pip("--target", str(site), "-r", str(requirements(out)))
    pip("--target", str(lumen / "tools" / "codepdf" / "libs"), "-r", str(REPO / "tools" / "codepdf" / "requirements.txt"))
    shutil.rmtree(site / "bin", ignore_errors=True)  # console scripts pointing at the Python that ran pip

    if a.no_zip:
        say(f"Done: {lumen}")
        return 0
    say("4/4 Lumen-windows.zip")
    archive = out / "Lumen-windows.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(lumen.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(out))
    say(f"Done: {archive} ({archive.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
