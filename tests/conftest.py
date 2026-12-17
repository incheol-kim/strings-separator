import os
import sys
from pathlib import Path

import pytest

# STRINGS_SEPARATOR_TEST_NO_ONNX=1: the tests run as on a computer ONNX Runtime has no wheel for. A folder whose
# `onnxruntime` fails to import stands first on the path of this process and, through PYTHONPATH, of every process a
# test starts (the command line, the server, the launchers). Only the tests read the variable, never the program.
NO_ONNX = Path(__file__).resolve().parent / "fixtures" / "no_onnx"
if os.environ.get("STRINGS_SEPARATOR_TEST_NO_ONNX") == "1":
    sys.path.insert(0, str(NO_ONNX))
    os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, (str(NO_ONNX), os.environ.get("PYTHONPATH"))))


@pytest.fixture(autouse=True)
def _user_folder(tmp_path, monkeypatch):
    """No test reads or writes the real user folder: it is a folder of the test's own. And no test takes another file
    for the program's model than the one it names itself (STRINGS_SEPARATOR_MODEL, for tests only)."""
    monkeypatch.setenv("STRINGS_SEPARATOR_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("STRINGS_SEPARATOR_MODEL", raising=False)
