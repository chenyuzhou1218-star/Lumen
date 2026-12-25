"""Copied by make_linux.py into the packaged Lumen's python/lib/python3.12/site-packages as _lumen_portable.py (with a
.pth line that imports it at every start of that Python: Lumen itself, its tools, the user's scripts it runs).

  - libraries the user installed for their own Python 3.12 (pip install --user) stay out: another PySide6 there would be
    taken before Lumen's
  - the certificates https needs, on systems that keep them where this Python does not look (Fedora, openSUSE)
  - PYTHONIOENCODING is honoured, as in any Python; Lumen reads the tools' output as UTF-8
"""

import os
import site
import sys


def _start() -> None:
    mine = os.path.realpath(sys.prefix)
    for base in {site.USER_BASE or "", os.path.expanduser("~/.local")}:
        if base and not mine.startswith(os.path.realpath(base) + os.sep):
            own = os.path.join(base, "lib", "python")
            sys.path[:] = [p for p in sys.path if not p.startswith(own)]
    site.ENABLE_USER_SITE = False
    if not os.environ.get("SSL_CERT_FILE") and not os.environ.get("SSL_CERT_DIR") and not _has_hashed("/etc/ssl/certs"):
        for path in ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem"):
            if os.path.isfile(path):
                os.environ["SSL_CERT_FILE"] = path
                break


def _has_hashed(folder: str) -> bool:
    """The folder names certificates by their hash (5ed36f99.0), as OpenSSL looks for them."""
    try:
        with os.scandir(folder) as it:
            return any(len(e.name) == 10 and e.name.endswith(".0") for e in it)
    except OSError:
        return False


_start()
