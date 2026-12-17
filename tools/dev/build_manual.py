"""Makes the manual, one file for each language whose words are written: docs/manual.html (Korean),
docs/manual.en.html, docs/manual.ja.html, from docs/manual-source/ and the pictures.

    uv run python tools/dev/build_manual.py [--only ko|en|ja] [--shots FOLDER]

The whole way, from the top of the repository (the pictures are taken from the page itself, by a server
the picture tool starts with a user's folder of its own and copies of the sample pieces, so that nothing
of one's own is touched or shown):

    node tools/dev/manual_shots.mjs --lang=ko        (or --lang=all: the three languages)
    uv run python tools/dev/build_manual.py

docs/manual-source/ holds shell.html (what all languages share: the frame, the looks, the script) and
the words in ko.html, en.html and ja.html, each beginning with a comment that names the title, the
description, the name of the contents, the four words the script says under the pictures that
follow each other, and the two of the overlay a picture shown smaller than it is opens in (its name,
which is also what such a picture says it does when pressed, and its close button's). An
<img data-shot="name"> becomes the picture <shots>/<language>/name.webp, inside
the file, with its width and height from <shots>/<language>/index.json, so that a manual is one file
that can be passed on or put on a web server as it is. A name that is no picture's name, or a picture or
size that is not there, stops it (status 1, saying which), and nothing is written: every language asked
for is put together before any manual is written, so that the manuals never fall out of step.
{{version}} in the words becomes the version pyproject.toml says. The manuals are made, not written:
change the source.
"""

import argparse
import base64
import html
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "docs" / "manual-source"
SHOTS = ROOT / "temp" / "manual-shots"
# The version the manual is of: the words say {{version}} where it is named (what it describes, the zip
# of that release), so that a manual never leads to another version than its own.
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

# The languages: what each calls itself, and the file its manual is.
LANGUAGES = {"ko": ("한국어", "manual.html"), "en": ("English", "manual.en.html"), "ja": ("日本語", "manual.ja.html")}
_SAID = ("title", "description", "contents", "back", "next", "auto", "stop", "larger", "close")  # what a language's words name at their head
_NAME = re.compile(r"[\w-]+")  # a picture's name, as tools/dev/manual_shots.mjs gives them


class ManualError(Exception):
    """Why a manual cannot be made: the words or the pictures are not what the tool needs. `main` says it and
    ends with status 1; nothing is written."""


def written() -> list[str]:
    """The languages whose words are there, in the order of LANGUAGES."""
    return [code for code in LANGUAGES if (SOURCE / f"{code}.html").exists()]


def words_of(language: str) -> tuple[dict[str, str], str, str]:
    """A language's words: (what its head names, the list of contents, the main part)."""
    text = (SOURCE / f"{language}.html").read_text(encoding="utf-8")
    head, rest = text.split("-->", 1)
    said = dict(line.split(": ", 1) for line in head.splitlines() if line.split(": ", 1)[0] in _SAID)
    missing = [name for name in _SAID if name not in said]
    if missing:
        raise ManualError(f"{language}.html does not name: {', '.join(missing)}")
    nav, main = rest.split("<!-- main -->\n", 1)
    return said, nav.split("<!-- nav -->\n", 1)[1], main


def assembled(language: str) -> str:
    """A language's manual without its pictures: the shell with that language's words in it."""
    said, nav, main = words_of(language)
    # (the other languages: only those whose manual is made; none while this is the only one)
    others = written()
    switch = "".join(f'<a href="{LANGUAGES[code][1]}" lang="{code}" hreflang="{code}"'
                     + (' aria-current="true"' if code == language else "") + f">{LANGUAGES[code][0]}</a>" for code in others)
    made = (SOURCE / "shell.html").read_text(encoding="utf-8")
    # (what the shell says of itself is said otherwise in what is made from it)
    made = re.sub(r"<!--\s*What the manuals in all languages share:.*?-->",
                  "<!-- Made by tools/dev/build_manual.py from docs/manual-source/: change those files, not this one. -->",
                  made, count=1, flags=re.DOTALL)
    for name, value in (("lang", language), ("title", html.escape(said["title"])),
                        ("description", html.escape(said["description"], quote=True)),
                        ("contents", html.escape(said["contents"], quote=True)),
                        ("larger", html.escape(said["larger"], quote=True)),
                        ("close", html.escape(said["close"], quote=True)),
                        ("languages", f'  <div class="languages">{switch}</div>' if len(others) > 1 else ""),
                        ("nav", nav), ("main", main),
                        ("words", json.dumps({name: said[name] for name in ("back", "next", "auto", "stop")}, ensure_ascii=False)),
                        ("version", VERSION)):
        made = made.replace("{{" + name + "}}", value)
    return made


def build(language: str, shots: Path) -> Path:
    """The manual of a language written, its pictures inside (put_together, then write_all). ManualError,
    and nothing written, when it cannot be put together."""
    return write_all([put_together(language, shots)])[0]


def put_together(language: str, shots: Path) -> tuple[Path, str, str]:
    """The manual of a language with its pictures inside, not yet written: (the file it is written to, its
    text, what is said when it is written: its size, and which pictures were taken but are not used).
    ManualError when a picture's name is no name a picture can have, or a picture it names, or its size,
    is not in `shots`."""
    index = shots / language / "index.json"
    sizes = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {}
    used, missing = [], []
    words = assembled(language)
    wrong = [name for name in re.findall(r'data-shot="([^"]*)"', words) if not _NAME.fullmatch(name)]
    if wrong:
        raise ManualError(f"{language}.html names pictures by what is no picture's name (letters, digits, - and _): "
                          + ", ".join(f'"{name}"' for name in wrong))

    def picture(found: re.Match) -> str:
        name = found.group(1)
        file = shots / language / f"{name}.webp"
        if not file.exists() or name not in sizes:
            missing.append(name)
            return found.group(0)
        used.append(name)
        width, height = sizes[name]
        return f'src="data:image/webp;base64,{base64.b64encode(file.read_bytes()).decode("ascii")}" width="{width}" height="{height}"'

    made = re.sub(r'data-shot="([\w-]+)"', picture, words)
    if missing:
        raise ManualError(f"pictures the manual names are not in {shots / language} (or have no size in its index.json): "
                          f"{', '.join(missing)} (node tools/dev/manual_shots.mjs --lang={language} takes them)")
    target = ROOT / "docs" / LANGUAGES[language][1]
    left = sorted(set(sizes) - set(used))
    said = (f"{target.name}: {len(made.encode('utf-8')) / 1e6:.1f} MB, {len(used)} pictures"
            + (f" (taken but not used: {', '.join(left)})" if left else ""))
    return target, made, said


def write_all(manuals: list[tuple[Path, str, str]]) -> list[Path]:
    """Manuals put together (put_together), written, each saying what it is; their files."""
    for target, text, said in manuals:
        target.write_text(text, encoding="utf-8", newline="\n")
        print(said)
    return [target for target, _, _ in manuals]


def main(argv: list[str] | None = None) -> None:
    """The command; what stops it (ManualError) is said on stderr, with status 1. Every language asked for is
    put together before any is written, so that a stop leaves the manuals as they were, all in step."""
    parser = argparse.ArgumentParser(description="Builds the manuals (docs/manual*.html) from docs/manual-source/ and the pictures.")
    parser.add_argument("--shots", default=str(SHOTS), help="the folder of the pictures: a folder for each language in it, with its index.json")
    parser.add_argument("--only", choices=tuple(LANGUAGES), help="build this language's manual alone")
    args = parser.parse_args(argv)
    try:
        languages = written()
        if args.only and args.only not in languages:
            raise ManualError(f"docs/manual-source/{args.only}.html is not there: there is no manual in that language to build")
        write_all([put_together(language, Path(args.shots)) for language in ([args.only] if args.only else languages)])
    except ManualError as stopped:
        sys.exit(f"build_manual: {stopped}")


if __name__ == "__main__":
    main()
