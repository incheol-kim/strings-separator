"""The name a file is saved under: the source's name with "_sep", and the numbers of
incremental saving ("_001", "_002", ...), which keep every earlier version."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

_EXTENSION = re.compile(r"\.midi?$", re.IGNORECASE)
_NUMBER = re.compile(r"_(\d{3,})$")  # at the end of a name, before its extension
_FORBIDDEN = set(r'/\<>:"|?*')  # what a file name cannot hold on Windows, or what would name a folder


class BadSaveName(ValueError):
    """A name a file cannot be saved under; the message says why, and `kind` which of the reasons
    it is ("empty", "characters", "extension", "source"), for a caller that says it in its own words."""

    def __init__(self, message: str, kind: str, characters: tuple[str, ...] = ()):
        super().__init__(message)
        self.kind = kind
        self.characters = characters


@dataclass(frozen=True)
class SaveName:
    final: str  # the name the file is written under
    next: str  # what the name box shows after the save


def _split(name: str) -> tuple[str, str]:
    """A name as (what is before its MIDI extension, the extension or "")."""
    found = _EXTENSION.search(name)
    return (name[:found.start()], found.group()) if found else (name, "")


# A name the program itself gave: "..._sep", and the number of an incremental save.
_OWN = re.compile(r".+_sep(?:_\d{3,})?", re.IGNORECASE)


def default_name(source_name: str) -> str:
    """The name offered for a save: "song.mid" -> "song_sep.mid".

    A source that is itself one of the program's saves goes on in its row instead of getting a
    second "_sep": "song_sep.mid" -> "song_sep_001.mid", "song_sep_001.mid" -> "song_sep_002.mid"
    (an incremental save then counts on past the numbers that are there).
    """
    stem = _split(source_name)[0]
    if _OWN.fullmatch(stem):
        return bump(stem + ".mid")
    return stem + "_sep.mid"


def on_incremental(name: str) -> str:
    """The name when incremental saving is switched on: "_001" is added unless a number is there."""
    stem, extension = _split(name)
    return name if _NUMBER.search(stem) else f"{stem}_001{extension}"


def bump(name: str) -> str:
    """The name with the next number ("_009" -> "_010"); a name without one begins at "_001"."""
    stem, extension = _split(name)
    found = _NUMBER.search(stem)
    if not found:
        return on_incremental(name)
    digits = found.group(1)
    return f"{stem[:found.start()]}_{int(digits) + 1:0{len(digits)}d}{extension}"


def same_file(a: Path, b: Path) -> bool:
    """Whether two paths name one file (also one that is not there yet)."""
    if str(a.resolve()).casefold() == str(b.resolve()).casefold():  # also where capitals make no difference
        return True
    return a.exists() and b.exists() and os.path.samefile(a, b)


def resolve(folder: Path, name: str, incremental: bool, source: Path | None) -> SaveName:
    """The name to save under in `folder`, and the name to show afterwards.

    Without incremental saving the name is taken as it is, and a file of that name is written
    over. With it, the name gets its number and counts up past every file that is there, so that
    nothing is written over, and the next save has the next number. The source file is never
    the target.
    """
    name = name.strip()
    if not name or name in (".", ".."):
        raise BadSaveName("the file name is empty", "empty")
    bad = sorted(_FORBIDDEN & set(name)) or sorted(c for c in name if ord(c) < 32)
    if bad:
        shown = tuple(repr(c)[1:-1] for c in bad)
        raise BadSaveName(f"a file name cannot hold {' '.join(shown)} (give the folder apart)", "characters", shown)
    if not _split(name)[1]:
        name += ".mid"
    if not _split(name)[0]:
        raise BadSaveName("the file name is only an extension", "extension")

    def is_source(candidate: str) -> bool:
        return source is not None and same_file(folder / candidate, source)

    if not incremental:
        if is_source(name):
            raise BadSaveName("that is the source file: the source is never written over, choose another name", "source")
        return SaveName(name, name)
    name = on_incremental(name)
    while (folder / name).exists() or is_source(name):
        name = bump(name)
    return SaveName(name, bump(name))
