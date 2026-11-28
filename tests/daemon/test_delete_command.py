"""帮我审查 asks before a command that deletes files. A real run (2026-11-28) deleted a file without asking:
`powershell.exe -NoProfile -Command "Remove-Item ..."` - the verb stood right after a quote."""

from __future__ import annotations

import pytest

from codedoctor.computer.gate import asks_user, is_delete_command

DELETES = [
    "powershell.exe -NoProfile -Command \"Remove-Item -LiteralPath 'D:\\x\\old-draft.txt'\"",  # the real run
    "powershell -NoProfile -Command '$d = \"x\"; Remove-Item $d'",
    "cmd /c \"del /q old.txt\"",
    "cmd /c 'rd /s /q build'",
    "pwsh -c \"& { rm old.txt }\"",
    "rm -rf build",
    "del old.txt",
    "git rm notes.md",
    "git clean -fdx",
    "python -c \"import os; os.remove('a.txt')\"",
    "python -c \"import shutil; shutil.rmtree('build')\"",
    "powershell -Command \"[System.IO.File]::Delete('a.txt')\"",
    "powershell -Command \"[IO.Directory]::Delete('d', $true)\"",
    "find . -name '*.tmp' -delete",
    "node -e \"require('fs').rmSync('d', {recursive: true})\"",
    "ri a.txt",
]
KEEPS = [
    "dir",
    "ls -la",
    "Get-ChildItem -LiteralPath 'D:\\x'",
    "docker run --rm image",
    "python -m pytest -q",
    "echo 'remove items later'",
    "git status",
    "npm run format",
    "type readme.txt",
]


@pytest.mark.parametrize("command", DELETES)
def test_deleting_commands_are_seen(command):
    assert is_delete_command(command)
    assert asks_user("auto", "command", {"command": command})


@pytest.mark.parametrize("command", KEEPS)
def test_other_commands_go_ahead(command):
    assert not is_delete_command(command)
    assert not asks_user("auto", "command", {"command": command})


def test_fully_open_never_asks():
    assert not asks_user("full", "command", {"command": DELETES[0]})
