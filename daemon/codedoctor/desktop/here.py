"""What things are called on this computer (2026-12-22, the Linux Lumen; 2026-12-24, the Mac's).

Lumen's texts were written on Windows and name things another computer does not have: the Credential Manager that keeps
the API keys, PowerShell in the terminal, a game on drive D, and on a Mac the Ctrl key's shortcuts, which are the Command
key's there. The texts and their translations stay as they are; where a text reaches the screen (locale.t, i18n.tr, the
page's t) those names are put into this computer's words. On Windows nothing is changed.

The keys' place has two names on Linux, because there are two places (codedoctor/secrets.py): the desktop's keyring, or,
on a desktop without one, a file only the user can read. The window says which one it is.
"""

from __future__ import annotations

import sys

LINUX = sys.platform.startswith("linux")
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
GAME = "/Applications/MyGame.app" if MAC else "/usr/games/mygame"

# where the keys are: as it stands inside a sentence, and alone on a button
_PLACE = {
    "keyring": {"zh": ("系统密钥环", "系统密钥环"), "en": ("the system keyring", "System keyring"),
                "fr": ("trousseau du système", "Trousseau du système"), "es": ("llavero del sistema", "Llavero del sistema"),
                "de": ("Systemschlüsselbund", "Systemschlüsselbund"), "it": ("portachiavi di sistema", "Portachiavi di sistema"),
                "pt": ("chaveiro do sistema", "Chaveiro do sistema")},
    "file": {"zh": ("私密文件", "私密文件"), "en": ("the private key file", "Private key file"),
             "fr": ("fichier de clés privé", "Fichier de clés privé"), "es": ("archivo privado de claves", "Archivo privado de claves"),
             "de": ("privaten Schlüsselspeicher", "Privater Schlüsselspeicher"), "it": ("file privato delle chiavi", "File privato delle chiavi"),
             "pt": ("arquivo privado de chaves", "Arquivo privado de chaves")},
    "keychain": {"zh": ("钥匙串", "钥匙串"), "zh-TW": ("鑰匙圈", "鑰匙圈"), "en": ("the Mac's keychain", "Keychain"),
                 "fr": ("trousseau d'accès", "Trousseau d'accès"), "es": ("llavero del Mac", "Llavero del Mac"),
                 "de": ("Schlüsselbund", "Schlüsselbund"), "it": ("portachiavi", "Portachiavi"),
                 "pt": ("chaveiro do Mac", "Chaveiro do Mac")},
}
# Windows' name for it as the texts have it, longest first; {k}: the place above
_NAMES = {
    "zh": [(" Windows 凭据管理器", "{k}"), ("Windows 凭据管理器", "{k}"), ("凭据管理器", "{k}")],
    "en": [("this computer's Windows Credential Manager", "{k}"), ("the Windows Credential Manager", "{k}"),
           ("Windows Credential Manager", "{k}"), ("the Credential Manager", "{k}"), ("Credential Manager", "{k}")],
    "fr": [("Gestionnaire d'identification Windows", "{k}"), ("Gestionnaire d'identification", "{k}"), ("gestionnaire d'identification", "{k}")],
    "es": [("Administrador de credenciales de Windows", "{k}"), ("Administrador de credenciales", "{k}")],
    "de": [("in der Windows-Anmeldeinformationsverwaltung", "im {k}"), ("In der Windows-Anmeldeinformationsverwaltung", "Im {k}"),
           ("aus der Windows-Anmeldeinformationsverwaltung", "aus dem {k}"), ("zur Windows-Anmeldeinformationsverwaltung", "zum {k}"),
           ("in der Anmeldeinformationsverwaltung", "im {k}"), ("Windows-Anmeldeinformations-Manager", "{k}"),
           ("Windows-Anmeldeinformationsspeicher", "{k}"), ("Windows-Anmeldeinformationsverwaltung", "{k}"),
           ("Anmeldeinformations-Manager", "{k}"), ("Anmeldeinformationsverwaltung", "{k}")],
    "it": [("in Gestione credenziali di Windows", "nel {k}"), ("da Gestione credenziali di Windows", "dal {k}"),
           ("a Gestione credenziali di Windows", "al {k}"), ("in Gestione credenziali", "nel {k}"), ("da Gestione credenziali", "dal {k}"),
           ("a Gestione credenziali", "al {k}"), ("Gestione credenziali di Windows", "{k}"), ("Gestione credenziali", "{k}")],
    "pt": [("Gerenciador de Credenciais do Windows", "{k}"), ("Gerenciador de Credenciais", "{k}"), ("Gerenciador de credenciais", "{k}")],
}
# alone on a button or as a choice, in the texts' own spelling
_ALONE = {"zh": "凭据管理器", "en": "Credential Manager", "fr": "Gestionnaire d'identification", "es": "Administrador de credenciales",
          "de": "Anmeldeinformationsverwaltung", "it": "Gestione credenziali", "pt": "Gerenciador de credenciais"}


# A Mac's keys. Qt gives Command to a shortcut written "Ctrl+K" there, and the page answers to it as well; stopping computer
# use has keys of its own (computer/macos.py), since a MacBook has no End key.
STOP_KEYS = "⌃⌥Esc"
_KEYS = [*((k, STOP_KEYS) for k in ("Ctrl+Alt+Fine", "Ctrl+Alt+Fin", "Ctrl+Alt+End", "Strg+Alt+Ende")),
         *((f"{ctrl}+{shift}+", "⇧⌘") for ctrl in ("Ctrl", "Strg") for shift in ("Shift", "Umschalt", "Mayús", "Maiusc", "Maj")),
         ("Ctrl+", "⌘"), ("Strg+", "⌘")]


def keys(text: str) -> str:
    """A shortcut as this computer writes it: Ctrl+Shift+B, on a Mac ⇧⌘B."""
    if MAC:
        for a, b in _KEYS:
            text = text.replace(a, b)
        if text[:3] in ("F1", "F1 ", "F1\u3000"):  # the row of F keys is the screen's and the sound's on a MacBook
            text = "⌘?" + text[2:]
    return text


def _hant(text: str) -> str:
    from codedoctor.desktop import zh_hant

    return zh_hant.convert(text)


def _place(lang: str) -> tuple[str, str]:
    from codedoctor import secrets

    names = _PLACE["keychain" if MAC else secrets.place()]
    if lang == "zh-TW" and lang not in names:
        return _hant(names["zh"][0]), _hant(names["zh"][1])
    return names.get(lang, names["en"])


def _names(lang: str) -> list[tuple[str, str]]:
    return [(_hant(a), b) for a, b in _NAMES["zh"]] if lang == "zh-TW" else _NAMES.get(lang, _NAMES["en"])


def _alone(lang: str) -> str:
    return _hant(_ALONE["zh"]) if lang == "zh-TW" else _ALONE.get(lang, _ALONE["en"])


def _pairs(lang: str) -> list[tuple[str, str]]:
    return [(a, b.replace("{k}", _place(lang)[0])) for a, b in _names(lang)]


def words(text, lang: str):
    """The text with this computer's names in it (Python's own texts)."""
    if WINDOWS or not isinstance(text, str) or not text:
        return text
    if text == _alone(lang):
        return _place(lang)[1]
    if "D:/games/" in text:
        text = text.replace("D:/games/mygame.exe", GAME)
    if any(a in text for a, _ in _names(lang)):
        for a, b in _pairs(lang):
            text = text.replace(a, b)
    return keys(text)


def shell_name() -> str:
    """The terminal's shell as its header shows it: PowerShell, bash, zsh ..."""
    if WINDOWS:
        return "PowerShell"
    from pathlib import Path

    from codedoctor.desktop import posixpty

    return Path(posixpty.shell()).name


def page(lang: str) -> dict | None:
    """The same for the page (web/src/i18n.js applies it to its own texts, before any value is filled in); None on Windows."""
    if WINDOWS:
        return None
    pairs = [("PowerShell", shell_name()), ("D:/games/mygame.exe", GAME), *(_KEYS if MAC else [])]
    alone = {_alone(lang): _place(lang)[1], **({"Ctrl N": "⌘N", "Ctrl K": "⌘K", "Ctrl ,": "⌘,", "F1": "⌘?"} if MAC else {})}
    return {"shell": shell_name(), "alone": alone, "pairs": [list(p) for p in [*_pairs(lang), *pairs]]}
