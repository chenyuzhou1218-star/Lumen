"""bin\\codedoctor.cmd, Lumen in a terminal. A real run of the portable download, 2026-12-04: it looked only for
..\\.venv\\Scripts\\codedoctor.exe, which the portable build does not have, so the command did nothing. It now takes the
portable build's own python\\python.exe first, as Lumen.cmd does, and the .venv of a setup.ps1 install after it."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CMD = REPO / "bin" / "codedoctor.cmd"

pytestmark = pytest.mark.skipif(os.name != "nt", reason="a Windows batch file")


def test_it_is_crlf_and_looks_for_the_portable_python_first():
    data = CMD.read_bytes()
    assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")  # cmd.exe wants CRLF (make_portable makes it so)
    text = data.decode("ascii")
    assert text.index(r"..\python\python.exe") < text.index(r"..\.venv\Scripts\codedoctor.exe")


def _run(bin_dir: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["cmd", "/c", str(bin_dir / "codedoctor.cmd"), *args], capture_output=True, timeout=120,
                          env=env, cwd=str(bin_dir.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def test_the_portable_layout_runs_lumen_with_its_own_python(tmp_path):
    """The portable layout: Lumen\\bin\\codedoctor.cmd beside Lumen\\python\\python.exe and no .venv. The stand-in python.exe
    is this checkout's venv launcher with its pyvenv.cfg, the code on PYTHONPATH."""
    venv = Path(sys.prefix)
    if not (venv / "pyvenv.cfg").is_file():
        pytest.skip("needs the tests to run from a venv (its python.exe stands in for the portable one)")
    lumen = tmp_path / "Lumen"
    (lumen / "bin").mkdir(parents=True)
    (lumen / "python").mkdir()
    shutil.copyfile(CMD, lumen / "bin" / "codedoctor.cmd")
    shutil.copyfile(venv / "Scripts" / "python.exe", lumen / "python" / "python.exe")
    shutil.copyfile(venv / "pyvenv.cfg", lumen / "python" / "pyvenv.cfg")
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "CODEDOCTOR_HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
           "PYTHONPATH": os.pathsep.join([str(REPO / "daemon"), str(venv / "Lib" / "site-packages")])}
    out = _run(lumen / "bin", "projects", env=env)
    text = (out.stdout + out.stderr).decode("utf-8", "replace")
    assert out.returncode == 0, text
    assert "还没有项目" in text, text  # Lumen's own answer, from the stand-in python.exe beside bin\
    bad = _run(lumen / "bin", "show", "--no-such-option", env=env)
    assert bad.returncode != 0  # its exit code comes back through the batch file


def test_without_either_python_it_says_so(tmp_path):
    (tmp_path / "bin").mkdir()
    shutil.copyfile(CMD, tmp_path / "bin" / "codedoctor.cmd")
    out = _run(tmp_path / "bin", "projects")
    assert out.returncode == 1 and b"setup.ps1" in out.stderr
