"""What the AI does with each of Lumen's tools, done once by the program folder's own programs: a part of tools/linux_smoke.py.
Looking at the windows is not enough: the Linux packages of 2026-12-25 opened every tool, and CodeCut could not export a film."""

from __future__ import annotations

import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WORK = {
    "codetools": ("list",),  # and then every action on its own sample, see plugins()
    "codesound": ("init song", "render song --quality check", "midi song"),
    "codedeck": ("init deck", "build deck"),
    "codedata": ("init sales", "auto sales"),
    "codegame": ("init game", "build game", "play game", "pack game"),
    "codepage": ("init page", "build page --pictures"),
    "codelab": ("watch train.csv", "report train.csv -o report"),
    "codepdf": ("run images --args-file photo.json --out pdf", "run lock --args-file lock.json --out pdf"),
    "codecut": ("demo cut", "render cut/project.json -o cut.mp4"),
    "codefilm": ("init film", "check film", "build quiet", "build short"),
    "codecad": ("init part", "build part"),
    "code3d": ("init scene", "render scene --quality check"),
}


def prepare(bench: Path) -> None:
    from PIL import Image

    bench.mkdir(parents=True, exist_ok=True)
    (bench / "train.csv").write_text("step,loss\n" + "".join(f"{i},{2 / (1 + i / 50):.4f}\n" for i in range(300)), encoding="utf-8")
    (bench / "sales").mkdir()
    (bench / "sales" / "sales.csv").write_text("日期,地区,金额\n" + "".join(f"2026-{i % 12 + 1:02d}-03,{'东西'[i % 2]}区,{100 + i * 7 % 90}\n" for i in range(60)), encoding="utf-8")
    Image.new("RGB", (600, 400), "teal").save(bench / "photo.jpg")
    for name, spoken in (("quiet", False), ("short", True)):  # a film of one photo with music and a subtitle, without and with a voice
        (bench / name).mkdir()
        (bench / name / "film.json").write_text(json.dumps({"title": "短片", "style": "古风", "music": {"style": "古风", "seed": 3}, "voice": {"on": spoken, "name": "", "rate": 0},
                                                           "shots": [{"picture": "../photo.jpg", "seconds": 2, "move": "推近", "say": "你好，这是朗读。"}], "end": ""}, ensure_ascii=False), encoding="utf-8")
    (bench / "photo.json").write_text(json.dumps({"files": [str(bench / "photo.jpg")]}), encoding="utf-8")
    (bench / "lock.json").write_text(json.dumps({"file": str(bench / "pdf" / "photo.pdf"), "password": "abc123"}), encoding="utf-8")


def work(tool: str, bench: Path, patience: float = 120) -> tuple[bool, str]:
    """(all went well, what to say). What this computer lacks and the tool asks for in plain words is said, not held against it."""
    from codedoctor import makers, model3d, video

    began, answer, without = time.time(), {}, ""
    for line in WORK[tool]:
        args = line.split(" ")
        try:
            answer = (model3d.run(args, bench, patience) if tool == "code3d" else video.run(args, bench, patience) if tool == "codecut"
                      else makers.run(tool, args, bench, patience))
        except Exception as e:  # noqa: BLE001 (named below)
            answer = {"error": repr(e)}
        error = str(answer.get("error") or "")
        if answer.get("ok"):
            continue
        if "Blender" in error and not shutil.which("blender") and tool in ("code3d", "codecad"):
            without = ", without Blender"
        elif "espeak-ng" in error and not (shutil.which("espeak-ng") or shutil.which("espeak")) and line == "build short":
            without = ", without a voice (no espeak-ng)"
        else:
            return False, f"{line}: {error[-300:] or answer}"
    if tool == "codetools":
        return plugins([p["id"] for p in answer["plugins"]], bench, patience)
    return True, f"{len(WORK[tool])} commands, {time.time() - began:.0f} s{without}"


def plugins(ids: list, bench: Path, patience: float = 120) -> tuple[bool, str]:
    """Every action of every small plugin, on the sample it brings."""
    from codedoctor import makers

    with ThreadPoolExecutor(4) as four:
        done = [x for part in four.map(lambda i: makers.run("codetools", ["check", i], bench, patience), ids)
                for x in part.get("results") or [{"plugin": "?", "action": part.get("error"), "ok": False}]]
    wrong = ", ".join(f"{x['plugin']}.{x['action']}: {str(x.get('said', ''))[:160]}" for x in done if not x["ok"])
    return not wrong, wrong or f"{len(ids)} plugins, {len(done)} actions"
