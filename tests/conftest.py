import pytest


@pytest.fixture(autouse=True)
def _user_folder(tmp_path, monkeypatch):
    """No test reads or writes the real user folder: it is a folder of the test's own. And no test takes another file
    for the program's model than the one it names itself (STRINGS_SEPARATOR_MODEL, for tests only)."""
    monkeypatch.setenv("STRINGS_SEPARATOR_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("STRINGS_SEPARATOR_MODEL", raising=False)
