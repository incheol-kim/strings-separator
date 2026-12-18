"""The READMEs at the root: README.md in Korean, README.en.md in English, README.ja.md in Japanese.

Each is written as a writer of its language would write it, not translated sentence by sentence; what the three hold
the same is their skeleton: the headings and their depths, the code blocks and their lines, the rows of the tables and
their cells, the items of the lists. Each leads to the manual in its own language and to the zip of the version in
pyproject.toml, its table of what changes a result names every option of `render`, and it names the page's controls in
square brackets as the page names them in its language."""

import argparse
import functools
import importlib.util
import re
import tomllib
from pathlib import Path

import pytest

from helpers import names_in_brackets, not_the_pages, page_words
from strings_separator import cli

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/incheol-kim/strings-separator"
MANUALS = "https://incheol-kim.github.io/strings-separator/docs/"

# Each README: its file, its first line (its own language in bold, the other two linked) and its manual.
READMES = {
    "ko": ("README.md", "**한국어** · [English](README.en.md) · [日本語](README.ja.md)", "manual.html"),
    "en": ("README.en.md", "[한국어](README.md) · **English** · [日本語](README.ja.md)", "manual.en.html"),
    "ja": ("README.ja.md", "[한국어](README.md) · [English](README.en.md) · **日本語**", "manual.ja.html"),
}

# The headings of the Korean README, in order: the outline the three follow.
OUTLINE = [
    "# Strings Separator",
    "## 시작하기",
    "## 화면",
    "## 명령으로 쓰기",
    "### 1. 트랙을 본다",
    "### 2. 나눈다",
    "### 결과를 바꾸는 것들",
    "## 어떻게 나누나",
    "## 내 작업이 있는 곳",
    "## 개발",
    "## 필요한 것",
    "## 아직 확인되지 않은 것",
    "## 시험 곡",
    "## 라이선스",
]
OPTIONS_HEADING = OUTLINE.index("### 결과를 바꾸는 것들")

# The controls a README names in square brackets, by their keys in web/i18n.js (and a line of the menu's fix family,
# such as [T2 (viola)에 고정], besides).
README_CONTROLS = ["open", "start-over", "manage", "ranges", "auto", "add-target", "render", "cancel", "reset-fixed",
                   "reset-deleted", "save", "menu.release", "menu.delete", "menu.restore"]

HEADING = re.compile(r"(#+) ")
ITEM = re.compile(r"( *)(-|\d+\.) ")
CELL_BORDER = re.compile(r"(?<!\\)\|")  # a | that is not written as \| (one inside a cell)


def readme(language: str) -> str:
    return (ROOT / READMES[language][0]).read_text(encoding="utf-8")


def skeleton(text: str) -> list[tuple]:
    """What a README is built of, without its words: ("heading", depth); ("code", lines) for a code block;
    ("row", cells) for a row of a table, the line under its head too; ("item", indent, marker) for an item of a list,
    its marker "-" or its number."""
    found = []
    lines = iter(text.splitlines())
    for line in lines:
        if line.startswith("```"):
            found.append(("code", _code_lines(lines)))
        elif heading := HEADING.match(line):
            found.append(("heading", len(heading.group(1))))
        elif line.startswith("|"):
            found.append(("row", len(CELL_BORDER.split(line.strip())) - 2))
        elif item := ITEM.match(line):
            found.append(("item", len(item.group(1)), item.group(2)))
    return found


def _code_lines(lines) -> int:
    """The lines of a code block whose opening fence was just read, up to its closing fence (taken too)."""
    count = 0
    for line in lines:
        if line.startswith("```"):
            return count
        count += 1
    raise AssertionError("a code block is not closed")


def heading_lines(lines: list[str]) -> list[int]:
    """The numbers of the lines that are headings: not a line in a code block (a console's "# name" is none)."""
    found, in_code = [], False
    for number, line in enumerate(lines):
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code and HEADING.match(line):
            found.append(number)
    return found


def headings(text: str) -> list[str]:
    lines = text.splitlines()
    return [lines[number] for number in heading_lines(lines)]


def section(text: str, place: int) -> str:
    """The lines under the heading at this place among the headings, up to the next heading ("" when there is
    none)."""
    lines = text.splitlines()
    starts = heading_lines(lines)
    if place >= len(starts):
        return ""
    end = starts[place + 1] if place + 1 < len(starts) else len(lines)
    return "\n".join(lines[starts[place] + 1:end])


def test_the_readmes_say_the_same_things_in_three_languages():
    for language, (name, first_line, _) in READMES.items():
        assert readme(language).splitlines()[0] == first_line, name
    assert headings(readme("ko")) == OUTLINE
    korean = skeleton(readme("ko"))
    assert ("code", 0) not in korean and sum(1 for part in korean if part[0] == "row") > 10
    for language in ("en", "ja"):
        assert skeleton(readme(language)) == korean, READMES[language][0]


@pytest.mark.parametrize("language", list(READMES))
def test_the_names_a_readme_gives_in_brackets_are_the_pages_own(language):
    # A control is named in square brackets as the page names it in that language: every name in brackets is a word
    # of the page, each control the README tells of is named so, and a line of the menu's fix family is among them.
    words, names = page_words(language), names_in_brackets(readme(language))
    assert not_the_pages(names, language) == []
    assert [key for key in README_CONTROLS if words[key] not in names] == []  # (in prose: not in code, not a link)
    assert any(not_the_pages([name], language) == [] and name not in words.values() for name in names)  # the fix line
    # (and what is wrong is seen: a name the page does not have, an old one)
    assert not_the_pages(["Auto arrange", "fix to T2 (viola)"], "ko") == ["Auto arrange", "fix to T2 (viola)"]


def test_a_name_is_what_stands_in_brackets_outside_code_and_links():
    assert names_in_brackets("press [Render], see [the manual](x.html), `[not]`\n```\n[nor]\n```\n[Save]") == [
        "Render", "Save"]
    # an image's words are a link's words: the controls they name are not names in brackets (the README's GIF)
    assert names_in_brackets("![One press of Auto-arrange, then Render again](docs/demo/demo.en.gif)\n\n[Save]") == [
        "Save"]


def test_a_readme_leads_to_the_manual_in_its_language():
    manuals = {MANUALS + manual for *_, manual in READMES.values()}
    for language, (name, _, manual) in READMES.items():
        text = readme(language)
        assert MANUALS + manual in text, name
        assert [other for other in manuals - {MANUALS + manual} if other in text] == [], name
        # the manual is read where it is published: as a file of the repository it is not linked
        assert not re.search(r"\]\(\.?/?docs/manual", text), name


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


@functools.cache
def set_version():
    """tools/dev/set_version.py, which writes a new version where the old one stands as a version."""
    spec = importlib.util.spec_from_file_location("set_version", ROOT / "tools" / "dev" / "set_version.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


def copied(folder: Path) -> list[str]:
    """What the version tool writes, copied byte for byte into a folder of a test's own (the tool is never run on the
    repository): the names, pyproject.toml first."""
    names = ["pyproject.toml", *(name for name, *_ in READMES.values())]
    for name in names:
        (folder / name).write_bytes((ROOT / name).read_bytes())
    return names


def contents(folder: Path) -> dict[str, bytes]:
    return {file.name: file.read_bytes() for file in sorted(folder.iterdir())}


def test_a_readme_tells_where_the_zip_of_this_version_is():
    zip_file = f"{REPOSITORY}/archive/refs/tags/v{version()}.zip"
    as_version = set_version().as_version(version())  # where the tool writes a new one (not the 0.0.1 of 127.0.0.1)
    for language, (name, *_) in READMES.items():
        text = readme(language)
        assert f"]({zip_file})" in text, name
        assert f"]({REPOSITORY}/releases)" in text, name
        # no other zip: not a branch's (what it happens to hold is no version), not another version's
        assert re.findall(r"/archive/[^)\s>]+", text) == [f"/archive/refs/tags/v{version()}.zip"], name
        # The version stands on the line of the zip alone, so that a new version is written there and nowhere
        # else; the zip's size is said once, so that it is measured again in one place.
        assert [zip_file in line for line in text.splitlines() if as_version.search(line)] == [True], name
        assert len(re.findall(r"\d+ ?MB\b", text)) == 1, name


def test_a_new_version_is_written_where_it_is_named(tmp_path):
    # On a copy of what the tool writes: pyproject.toml's version, and in the READMEs the version wherever it stands as
    # one (the zip's address and the words that name it, a sentence's last word too), not the same characters inside
    # another number (127.0.0.1, which every README names, or a version of four numbers).
    old, new = version(), "9.8.7"
    readmes = copied(tmp_path)[1:]
    with (tmp_path / "pyproject.toml").open("ab") as project:  # a version there that is not the program's
        project.write(f'# as a dependency would name one: "anything=={old}"\n'.encode("utf-8"))
    edges = "A sentence that ends with {}.\nThe same characters in other numbers: 127.0.0.1, 1{old}, {old}.2\n"
    for name in readmes:
        text = (tmp_path / name).read_bytes().decode("utf-8")
        if "127.0.0.1" not in text:
            text += "The server listens on 127.0.0.1.\n"
        (tmp_path / name).write_bytes((text + edges.format(old, old=old)).encode("utf-8"))
    before = {name: (tmp_path / name).read_bytes().decode("utf-8") for name in ["pyproject.toml", *readmes]}
    assert not [name for name, text in before.items() if new in text]

    changed = set_version().write(tmp_path, new)
    assert sorted(changed) == sorted(["pyproject.toml", *readmes])
    after = {name: (tmp_path / name).read_bytes().decode("utf-8") for name in before}
    for name, text in after.items():
        assert text.replace(new, old) == before[name], name  # nothing but the version has changed
    assert tomllib.loads(after["pyproject.toml"])["project"]["version"] == new
    assert after["pyproject.toml"].count(new) == 1  # its line alone, not a dependency's version that looks the same
    for name in readmes:
        text = after[name]
        assert f"]({REPOSITORY}/archive/refs/tags/v{new}.zip)" in text and f"Strings Separator {new}" in text, name
        assert f"v{old}.zip" not in text and f"Strings Separator {old}" not in text, name
        assert text.endswith(edges.format(new, old=old)), name
        lines = zip(before[name].splitlines(), text.splitlines(), strict=True)
        assert [(was, now) for was, now in lines if "127.0.0.1" in was and now != was] == [], name
    with pytest.raises(SystemExit):
        set_version().write(tmp_path, "next")
    assert {name: (tmp_path / name).read_bytes().decode("utf-8") for name in before} == after  # (and wrote nothing)


def test_the_version_written_is_the_project_tables_and_no_other_tables(tmp_path):
    copied(tmp_path)
    project = tmp_path / "pyproject.toml"
    # a table above [project] with a version of its own
    project.write_bytes(b'[tool.other]\nversion = "7"\n\n' + project.read_bytes())
    assert "pyproject.toml" in set_version().write(tmp_path, "9.8.7")
    written = tomllib.loads(project.read_text(encoding="utf-8"))
    assert (written["project"]["version"], written["tool"]["other"]["version"]) == ("9.8.7", "7")


@pytest.mark.parametrize("wrong", ["1.2", "v1.2.3", "1.2.3.4", "1.2.3 ", "١.٢.٣", "１.２.３"])
def test_what_is_not_three_numbers_stops_the_tool_before_it_writes(tmp_path, wrong):
    # (digits of other scripts are digits to Python, not to a version)
    copied(tmp_path)
    before = contents(tmp_path)
    with pytest.raises(SystemExit):
        set_version().write(tmp_path, wrong)
    assert contents(tmp_path) == before


def test_a_readme_that_does_not_name_the_old_version_is_named(tmp_path, capsys):
    # every README leads to the zip of this version, so one that names none is said, not passed over
    old = version()
    copied(tmp_path)
    english = tmp_path / "README.en.md"
    english.write_text("\n".join(line for line in english.read_text(encoding="utf-8").split("\n")
                                 if f"v{old}.zip" not in line), encoding="utf-8", newline="\n")
    before = english.read_bytes()
    changed = set_version().write(tmp_path, "9.8.7")
    assert "README.en.md" not in changed and {"pyproject.toml", "README.md", "README.ja.md"} <= set(changed)
    assert english.read_bytes() == before
    assert f"README.en.md does not name {old}: left as it is" in capsys.readouterr().err


def test_the_tool_says_what_it_changed_and_what_is_left_to_do(tmp_path, monkeypatch, capsys):
    tool = set_version()
    copied(tmp_path)
    monkeypatch.setattr(tool, "ROOT", tmp_path)  # the command, on the copy
    tool.main(["9.8.7"])
    said = capsys.readouterr().out
    assert said.startswith("version 9.8.7: pyproject.toml, README.md, README.en.md, README.ja.md\n")
    assert tomllib.loads((tmp_path / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == "9.8.7"
    left = said.split("\n", 1)[1]
    for step in ("uv lock", "uv lock --project research", "uv run python tools/dev/build_manual.py",
                 "the notes of the release of 9.8.7", "the size of the zip", "uv run pytest -q"):
        assert step in left, step
    assert "manual_shots" not in left  # a version alone calls for no new pictures


def render_options() -> set[str]:
    """Every --option `render` takes (not --help)."""
    commands = next(action for action in cli._parser()._actions if isinstance(action, argparse._SubParsersAction))
    return {option for action in commands.choices["render"]._actions for option in action.option_strings
            if option.startswith("--") and option != "--help"}


def test_every_option_of_render_is_in_each_readme():
    options = render_options()
    assert {"--targets", "--out", "--out-dir", "--json", "--engine"} <= options
    for language, (name, *_) in READMES.items():
        table = "\n".join(line for line in section(readme(language), OPTIONS_HEADING).splitlines()
                          if line.startswith("|"))
        # an option is found as itself: --out is not found in --out-dir, nor --doubling in --doubling-main
        missing = sorted(option for option in options if not re.search(rf"(?<![\w-]){option}(?![\w-])", table))
        assert missing == [], name
