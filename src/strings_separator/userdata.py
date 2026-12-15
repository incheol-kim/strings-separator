"""What the program keeps for the user: the work on a file, one JSON file a piece.

The folder is `STRINGS_SEPARATOR_HOME` when that is set, else `user` beside the program. A piece is
found again by a key made from its content, not from its name or place, so that a copy, a renamed
file, and the result saved from it all find the same work.

A stored file is {"version", "count", "name", "state", "page"}. `count` is one more at every save,
and a save names the count it builds on (keep_session): two pages open on one piece cannot replace
each other's work unseen. `version` is the shape of what is stored: a file of a newer version is
neither taken up nor written over by this one. Kept work that does not fit its piece is set aside
beside it (unfit_file) as new work takes its place.
"""

import hashlib
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from .midi_io import own_chunks

# The version of the stored shape this program writes, and the newest it reads. It is raised whenever
# that shape changes (a field of the state or of the page's part added, renamed or given another
# meaning). 3: the page's part holds the clefs of the targets (`clefs`); what 2 kept, without it,
# is read as it is. 2: the page's part holds the engine chosen for the piece (`engine`); what 1
# kept, without it, is read as it is.
SESSION_VERSION = 3

_KEY = re.compile(r"[0-9a-f]{32}")
# On Windows a file another process or thread has open cannot be read or replaced for a moment:
# a read or a replace is tried again this many times, this many seconds apart, before it is given up.
_TRIES = 20
_WAIT = 0.05
# Held from the moment a save reads what is kept until it has written: two saves of this process
# cannot both find the count they build on. (Two server processes on one folder can still meet in the
# instant between one's reading and its writing; that is accepted.)
_KEEPING = threading.Lock()


def home() -> Path:
    """The user's folder (read at each call, so that a change of the environment is seen)."""
    set_to = os.environ.get("STRINGS_SEPARATOR_HOME")
    return Path(set_to) if set_to else Path(__file__).resolve().parents[2] / "user"


def session_key(data: bytes) -> str:
    """The key of a piece: 32 hex digits over how its time is counted and its own track chunks, so
    that the result tracks of this program, which a save adds, change nothing."""
    division, chunks = own_chunks(data)
    digest = hashlib.sha256(division)
    for chunk in chunks:
        digest.update(chunk)
    return digest.hexdigest()[:32]


def is_key(value: object) -> bool:
    return isinstance(value, str) and _KEY.fullmatch(value) is not None


def session_file(key: object) -> Path:
    """The file the work for a key is kept in (whether it is there or not)."""
    # (the key's shape is checked before a path is made of it: nothing can lead out of the folder)
    if not is_key(key):
        raise ValueError("not a session key")
    return home() / "sessions" / f"{key}.json"


def load_session(key: str) -> dict | None:
    """The kept work for a key, or None when there is none or what is there is not a JSON object.
    A file that is there but cannot be opened (another thread is replacing it) is tried again a
    few times; when it still cannot be, the OSError is raised: it is not a file that is no session."""
    file = session_file(key)
    for attempt in range(_TRIES):
        try:
            text = file.read_text(encoding="utf-8")
            break
        except (FileNotFoundError, NotADirectoryError):
            return None
        except UnicodeDecodeError:
            return None
        except OSError:
            if attempt == _TRIES - 1:
                raise
            time.sleep(_WAIT)
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def unfit_file(key: object) -> Path:
    """Where kept work that did not fit its piece is set aside, beside the kept file. The program never
    reads it: it is there for a person to look at."""
    return session_file(key).with_name(f"{key}.unfit.json")


def _replaced(source: Path, target: Path) -> None:
    """`source` put in the place of `target`, tried again while Windows refuses it for a moment."""
    for attempt in range(_TRIES):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == _TRIES - 1:
                raise
            time.sleep(_WAIT)


def save_session(key: str, session: dict, *, set_aside: bool = False) -> None:
    """Keep the work for a key. It is written to a file of its own beside its place and put there
    whole: a write that fails, or two that meet, leave what was kept before or one of the two, never
    a mixture. `set_aside`: what is kept is first moved to unfit_file (in the place of an older one),
    once the new work is written and only then. Raises OSError when it cannot be written."""
    file = session_file(key)
    text = json.dumps(session, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    file.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=f"{key}.", suffix=".part", dir=file.parent)
    part = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as out:
            out.write(text)
        if set_aside and file.is_file():
            _replaced(file, unfit_file(key))
        _replaced(part, file)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def has_session(key: str) -> bool:
    """Whether something is kept for the key, whatever it is."""
    return session_file(key).is_file()


def whole_number(value: object) -> int | None:
    """A whole number as JSON gives it (2, or 2.0), else None: true and false are none."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def is_newer(stored: dict) -> bool:
    """Whether a stored file was written by a newer version of the program (a version that is a whole
    number above SESSION_VERSION). Without a version, or with one that is no whole number, it is read
    as this version's."""
    version = whole_number(stored.get("version"))
    return version is not None and version > SESSION_VERSION


def count_of(stored: dict) -> int:
    """The count of a stored file: its own when it is a whole number of 1 or more, else 1 (a file kept
    before counts were kept)."""
    count = whole_number(stored.get("count"))
    return count if count is not None and count >= 1 else 1


class Refused(Exception):
    """A save that is not done, and has changed nothing. kind: 'newer' (what is kept was written by a
    newer version of the program) or 'elsewhere' (what is kept is not what the save builds on: it was
    changed since the page opened the piece)."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def keep_session(key: str, work: dict, count: int, fits: Callable[[dict], bool] | None = None) -> int:
    """Keep the work on a piece ({name, state, page}) on what is kept for it: only when `count`, the
    count the page last had (from the open, or from its last save), is still the count of what is
    kept (0: nothing is kept). It is kept as {version, count + 1, ...work}, and count + 1 is given
    back. Else nothing is written and Refused is raised: 'newer' when what is kept is of a newer
    version, 'elsewhere' when it is not what the page built on.

    `fits` is given for the save that follows an open which found what was kept unfit for the piece:
    whether a stored file fits the piece now. What is kept then counts as 0 while it does not fit (or
    is no JSON object), and it is set aside (unfit_file) as the new work takes its place; what fits was
    kept since, by another page, and counts as its count. Without `fits` a file that is no JSON object
    is built on by no save.

    The reading, the comparison and the writing are done under one lock of this process. Raises
    OSError when what is kept cannot be read or the work cannot be written."""
    with _KEEPING:
        stored = load_session(key)
        there = has_session(key)
        if stored is not None and is_newer(stored):
            raise Refused("newer")
        if fits is not None:
            builds_on = count_of(stored) if stored is not None and fits(stored) else 0
        elif stored is not None:
            builds_on = count_of(stored)
        else:
            builds_on = None if there else 0
        if builds_on != count:
            raise Refused("elsewhere")
        save_session(key, {"version": SESSION_VERSION, "count": count + 1, **work}, set_aside=fits is not None and there)
        return count + 1
