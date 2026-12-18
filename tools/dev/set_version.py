"""Gives the program a new version.

    uv run python tools/dev/set_version.py 0.0.2

The version is written in one place, pyproject.toml: the program reads it from there (the command line's --version,
the name at the top right of the page), and so does the build of the manuals. The three READMEs name it too, in their
link to that version's zip and in the words of that link. This writes the new version into pyproject.toml (the
version line of its [project] table, not another table's nor a dependency's) and into the READMEs wherever the old one
stands as a version: not where the same characters are part of another number, as 0.0.1 is part of 127.0.0.1 (see
as_version). A README that does not name the old version is left as it is, and said on stderr.

When it is done it says which files it changed and what is left to do by hand (LEFT below: the lock files, the
manuals, the notes of the release, the size of the zip, the tests). The manuals' pictures show no version (the
picture tool blanks its label), so a new version alone does not call for them to be taken again.

A release of a version is the tag v<version> of the public repository; the zip GitHub makes of that tag is what the
documents lead to.
"""

import argparse
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
READMES = ("README.md", "README.en.md", "README.ja.md")
_TABLE = re.compile(r"^\[project\][ \t]*(?:#.*)?$", re.MULTILINE)  # the header of pyproject.toml's [project] table
_HEADER = re.compile(r"^[ \t]*\[", re.MULTILINE)  # the header of any table (where [project]'s ends)
_LINE = re.compile(r'^(version[ \t]*=[ \t]*")([^"]*)(")', re.MULTILINE)  # a version line

LEFT = """\
What is left to do by hand:
  uv lock                                       the lock file names the program's version too
  uv lock --project research                    and so does the research environment's
  uv run python tools/dev/build_manual.py       the manuals say the version: build them again (their pictures show none: take them again only when the page they show has changed)
  the notes of the release of {version}, in Korean, English and Japanese
  the size of the zip the READMEs give ("about ... MB"): measure the zip of {version} and write it there
  uv run pytest -q                              the tests hold the documents to the version"""


def as_version(version: str) -> re.Pattern:
    """Where `version` stands as a version: not after a digit or a dot, and not before a digit or before a dot and a
    digit. v0.0.1.zip and a sentence that ends with 0.0.1. hold 0.0.1 as a version; 127.0.0.1 and 0.0.1.2 do not."""
    return re.compile(rf"(?<![0-9.]){re.escape(version)}(?!\.?[0-9])")


def _project_version(text: str) -> re.Match | None:
    """The version line of the [project] table: between its header and the next one."""
    table = _TABLE.search(text)
    if not table:
        return None
    end = _HEADER.search(text, table.end())
    return _LINE.search(text, table.end(), end.start() if end else len(text))


def write(root: Path, version: str) -> list[str]:
    """Writes `version` into pyproject.toml and the READMEs under `root` (the top of the repository), byte for byte as
    they were but for the version: the files that were changed, by their paths from the root. Stops (SystemExit,
    nothing written) when `version` is not three numbers of the digits 0 to 9 with dots between them. A README that
    does not name the old version is left as it is, and said on stderr."""
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        sys.exit(f"'{version}' is not a version: three numbers with dots between them, as 0.0.2")
    project = root / "pyproject.toml"
    text = project.read_bytes().decode("utf-8")
    found = _project_version(text)
    if not found:
        sys.exit(f"{project}: no version is written in its [project] table")
    written = text[:found.start(2)] + version + text[found.end(2):]
    if tomllib.loads(written)["project"]["version"] != version:
        sys.exit(f"{project}: the version line found is not the one the [project] table reads")
    old = found.group(2)
    # every file's new text first, so that a file that cannot be read leaves all of them as they were
    texts, unnamed = [(project, text, written)], []
    for name in READMES:
        said = (root / name).read_bytes().decode("utf-8")
        if not as_version(old).search(said):
            unnamed.append(name)
        texts.append((root / name, said, as_version(old).sub(version, said)))
    changed = []
    for path, was, now in texts:
        if now != was:
            path.write_bytes(now.encode("utf-8"))
            changed.append(path.relative_to(root).as_posix())
    for name in unnamed:
        print(f"{name} does not name {old}: left as it is", file=sys.stderr)
    return changed


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Writes a new version into pyproject.toml and the three READMEs.")
    parser.add_argument("version", help="the new version: three numbers with dots between them, as 0.0.2")
    args = parser.parse_args(argv)
    changed = write(ROOT, args.version)
    print(f"version {args.version}: " + (", ".join(changed) if changed else "nothing had to be changed"))
    print(LEFT.format(version=args.version))


if __name__ == "__main__":
    main()
