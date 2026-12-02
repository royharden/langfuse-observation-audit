"""Run the synthetic suite with no inherited configuration or networking."""

import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request


def blocked(*_args, **_kwargs):
    raise AssertionError("Network access forbidden during tests")


def main():
    root = Path(__file__).resolve().parent
    sys.path.insert(0, str(root))
    with tempfile.TemporaryDirectory(prefix="observation-audit-") as directory:
        user = Path(directory)
        environment = {key: str(user) for key in (
            "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME",
            "XDG_DATA_HOME", "XDG_CACHE_HOME", "TMP", "TEMP", "TMPDIR")}
        with patch.dict(os.environ, environment, clear=True), \
                patch.object(socket, "socket", blocked), \
                patch.object(socket, "create_connection", blocked), \
                patch.object(socket, "getaddrinfo", blocked), \
                patch.object(urllib.request, "urlopen", blocked):
            previous = Path.cwd()
            try:
                os.chdir(user)
                suite = unittest.defaultTestLoader.discover(str(root), "test_audit.py")
                result = unittest.TextTestRunner(verbosity=2).run(suite)
            finally:
                os.chdir(previous)
        return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
