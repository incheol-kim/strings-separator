"""The public files say what they mean themselves: none points at the owner's material (plan/, reports/,
research_notes/, resources/, human-review/), which stays out of the public repository, so a pointer there would
lead nowhere; none names a stage of the work, a task or a decision by its number or code, which a reader has no list
to look up; and a public document says what the program does, not who decided it, or whose a file was. No public file
has a name with a letter outside ASCII either: some programs cannot unpack such a name from a zip (macOS's unzip
stopped at one). The owner's folders, which the public copy leaves out, are not held to that.

The checks are functions of the files' names and texts (HELD_TO, kinds_holding, found_in, names_outside_ascii), so
that the tool that makes the public copy, which loads this file by its path, holds the copy's own files to them too
(the same files, with the same exemptions, and the names of them all), and what is said beside the copy to the same
patterns."""

import re
import subprocess
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]

# The owner's folders, which the public copy leaves out (the tool that makes it leaves out its own folder and the
# working guide besides): the five that PRIVATE has always named, and one that is not there yet.
_NAMED = ("plan", "reports", "research_notes", "resources", "human-review")
OWNERS_FOLDERS = (*_NAMED, "samples-private")

# A stage of the work is named by what it did, not by a number: a reader has no list of stages to look it up in.
STAGE = re.compile(r"\b(?i:stages?) \d|\d단계|\d段階|ステージ ?\d")

# How the owner's documents name a decision or a task, where a public file says what it is: a code (a capital letter
# and a number) in brackets, after a comma, or before a colon at the start of a comment; or the word for a task, a
# ruling or a decision, in English, Korean or Japanese, with a number or a code after it. In brackets and after a comma
# a code is K, P or R with one or two digits, or a pitch's letter (A to G) with two: a pitch's name has one digit, its
# octave ("(A4)", "the range (C4, F4)"). Other letters are no codes there: a track's name (T1, S1), a processor's
# ("(M5, macOS 26 Tahoe)"). Before a colon at the start of a comment, where a comment may begin with a pitch's name
# ("# G5: no seat"), a code is B, E, K, P, R or S with one or two digits. After the word, a number that goes on with a
# point or a comma and more digits is a measure, not a number; a number or a code ends where no Latin letter or digit
# follows, so that a Korean or Japanese sentence's particle written on to it does not hide it.
CODED = r"(?:[A-G]\d{2}|[KPR]\d{1,2})"  # a code in brackets or after a comma
CODE = re.compile(rf"\({CODED}\)|, {CODED}[):]|# [BEKPRS]\d{{1,2}}:"
                  r"|\b(?i:tasks?|rulings?|decisions?) (?:[A-Z]\d{1,3}|\d+)(?![\d.,]\d)(?![A-Za-z\d])"
                  r"|(?:과제|판정|결정|タスク|課題|判定|決定) ?[A-Z]?\d+")

# A public document says what the program does and why, not who decided it, or whose a file was.
OWNER = re.compile(r"주인|\bthe owner\b|\bowner['’]s\b", re.IGNORECASE)

# The owner's material, which the public repository does not hold: a folder of it named as a folder, and the two
# folders whose names mean nothing else (they are no plain words), however their letters are written. It is made of
# the five of the owner's folders it has always named (their names hold nothing a pattern reads but as letters).
PRIVATE = re.compile(rf"(?<![\w.-])({'|'.join(_NAMED)})/"
                     rf"|(?i:{'|'.join(name for name in _NAMED if not name.isalpha())})")

# What the public files are held to, by kind (the name a line found is shown with, here and by the publishing tool).
HELD_TO: dict[str, re.Pattern] = {"a stage": STAGE, "a task or a decision": CODE,
                                  "who decided, or whose a file was": OWNER, "the owner's material": PRIVATE}

# Which files are held to which kinds, by their names from the root (as git, and the public copy, name them):
# - a document, to every kind: the READMEs at the root and the site's first page, the Markdown of docs/, the sources of
#   the manual, research/'s README, where the test pieces come from, and the guide, CLAUDE.md (the public copy's is the
#   guide written for the public; the one at the root of this folder is the working guide, which public_tree() leaves
#   alone);
# - the program's other text files, to all but who decided (their comments, the tests' names and the record in
#   models/separator.json may say "the owner"): research/'s code, tests and pyproject.toml, the descriptions of
#   models/, and the text files of docs/, src/ and web/ at any depth, but not the built manuals (their text is their
#   sources', and they hold pictures as long lines);
# - the public tests and tools, to a stage, a task or a decision only: they may write the owner's folders as patterns
#   (this file does).
DOCUMENT = re.compile(r"README[^/]*\.md|index\.html|CLAUDE\.md|docs/[^/]+\.md|docs/manual-source/[^/]+\.html"
                      r"|research/README\.md|samples/SOURCES\.md")
PROGRAM = re.compile(r"research/(?:pyproject\.toml|[^/]+\.py|lab/.+\.py|tests/.+\.py)|models/[^/]+\.json")
PROGRAMS_FOLDERS = ("docs", "src", "web")  # every text file in them, at any depth (not through __pycache__)
TEXT = (".py", ".md", ".js", ".mjs", ".html", ".css", ".json", ".toml", ".txt")
BUILT_MANUAL = re.compile(r"manual(\.[a-z]{2})?\.html")  # (in docs/)
TEST_OR_TOOL = re.compile(r"tests/[^/]+\.py|web-tests/[^/]+\.js|tools/dev/[^/]+\.py|tools/dev/.+\.mjs|tools/dev/.+\.html")


def kinds_holding(name: str) -> tuple[str, ...]:
    """The kinds of HELD_TO that hold a file, by its name from the root (with /), in HELD_TO's order; () for none."""
    if DOCUMENT.fullmatch(name):
        held = (STAGE, CODE, OWNER, PRIVATE)
    elif PROGRAM.fullmatch(name) or _a_text_file_of_the_programs_folders(name):
        held = (STAGE, CODE, PRIVATE)
    elif TEST_OR_TOOL.fullmatch(name):
        held = (STAGE, CODE)
    else:
        held = ()
    return tuple(kind for kind, pattern in HELD_TO.items() if pattern in held)


def _a_text_file_of_the_programs_folders(name: str) -> bool:
    path = PurePosixPath(name)
    return (len(path.parts) > 1 and path.parts[0] in PROGRAMS_FOLDERS and path.suffix in TEXT
            and "__pycache__" not in path.parts and not (path.parts[0] == "docs" and BUILT_MANUAL.fullmatch(path.name)))


def found_in(files: dict[str, str], kinds: tuple[str, ...] | None = None) -> list[str]:
    """Every line of these files (their texts, by their names from the root) that a kind holding its file finds, only
    of `kinds` when they are given: "name:line: (its kinds) the line", the line stripped, in the order of the names."""
    found = []
    for name in sorted(files):
        holding = [kind for kind in kinds_holding(name) if kinds is None or kind in kinds]
        if not holding:
            continue
        for number, line in enumerate(files[name].splitlines(), 1):
            if named := [kind for kind in holding if HELD_TO[kind].search(line)]:
                found.append(f"{name}:{number}: ({', '.join(named)}) {line.strip()}")
    return found


def public_tree() -> dict[str, str]:
    """This folder's files that a kind holds, by their names from the root, as their texts. Only the places that can
    hold one are looked at (not research/'s data and runs, nor an environment); the guide at the root is the working
    guide, which the public copy leaves out, and is not read."""
    places = [*ROOT.glob("*"), *(ROOT / "samples").glob("*"), *(ROOT / "models").glob("*"), *(ROOT / "tests").glob("*"),
              *(ROOT / "web-tests").glob("*"), *(ROOT / "research").glob("*"),
              *(file for folder in ("research/lab", "research/tests", "tools/dev", "docs", "src", "web")
                for file in (ROOT / folder).rglob("*"))]
    names = sorted({place.relative_to(ROOT).as_posix() for place in places if place.is_file()})
    return {name: (ROOT / name).read_text(encoding="utf-8") for name in names
            if name != "CLAUDE.md" and kinds_holding(name)}


def names_outside_ascii(names: Iterable[str]) -> list[str]:
    """The names that hold a character outside ASCII (a letter of another script, a full-width or accented one, an
    emoji), sorted: some programs cannot unpack such a name from a zip."""
    return sorted(name for name in names if not name.isascii())


def tracked_public_names() -> list[str] | None:
    """This folder's tracked files (git ls-files, from ROOT), by their names from the root, but those of the owner's
    folders (OWNERS_FOLDERS, by the first folder of a name); None where this folder is no git repository of its own
    (unzipped from a zip, or lying inside another repository), or git cannot be run or will not read it. A name that
    is not UTF-8 is kept with its bytes as they are, outside ASCII."""
    def asked(*words: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *words], cwd=ROOT, capture_output=True, stdin=subprocess.DEVNULL)

    try:
        top = asked("rev-parse", "--show-toplevel")
        if top.returncode != 0 or Path(top.stdout.decode("utf-8", errors="replace").strip()).resolve() != ROOT:
            return None
        listed = asked("ls-files", "-z")
    except OSError:  # (no git on this computer, or none that can be started)
        return None
    if listed.returncode != 0:
        return None
    names = [name for name in listed.stdout.decode("utf-8", errors="surrogateescape").split("\0") if name]
    return [name for name in names if name.split("/")[0] not in OWNERS_FOLDERS]


def test_no_public_file_names_a_decision_by_its_code():
    # A public file says what was decided, not where it was decided.
    tree = public_tree()
    assert {"web/app.js", "web-tests/mix.test.js", "tools/dev/smoke/machinery.mjs"} <= set(tree)
    assert found_in(tree, ("a task or a decision",)) == []


def test_no_public_file_points_at_the_owners_material():
    tree = public_tree()
    assert len(tree) > 40 and "CLAUDE.md" not in tree
    assert {"docs/separation-research.md", "models/separator.json", "index.html", "samples/SOURCES.md"} <= set(tree)
    assert found_in(tree, ("the owner's material",)) == []


def test_no_public_document_says_who_decided_or_whose_a_file_was():
    tree = public_tree()
    assert {"docs/separation-research.md", "research/README.md", "docs/manual-source/ja.html",
            "README.en.md"} <= set(tree)
    assert found_in(tree, ("who decided, or whose a file was",)) == []
    # (the words as the documents would write them, and none that only looks like them)
    for line in ("주인이 친 파일", "주인이 정한 대로", "as the owner decided", "The Owner's word", "the owner’s files"):
        assert OWNER.search(line), line
    for line in ("the ownership of a track", "a file's owner field", "owners"):
        assert not OWNER.search(line), line


def test_no_public_file_names_a_stage_by_its_number():
    tree = public_tree()
    assert {"README.md", "docs/licenses.md"} <= set(tree)
    assert found_in(tree, ("a stage",)) == []


def test_the_stage_pattern_sees_a_stage_in_any_of_the_three_languages():
    # (the samples are put together here, so that this file's own lines do not name a stage)
    for line in ("Stage" + " 6 trains it", "the work of stages" + " 2 and 3", "다음은 3" + "단계", "第6" + "段階", "ステージ" + "6", "ステージ" + " 6"):
        assert STAGE.search(line), line
    for line in ("the stage is set", "6 steps", "단계별로", "段階的に", "ステージ"):
        assert not STAGE.search(line), line


def test_the_patterns_refuse_the_forms_the_owners_documents_use():
    # (put together, as above, so that this file's own lines name no task or decision)
    for line in ("ruling" + " P3", "as decision" + " G15 says", "과제" + " 11에서", "판정" + " T11", "결정" + " 294번",
                 "直したのは タスク" + "11", "see the Human" + "-Review notes", "(G" + "15)", "Task" + " 11",
                 "tasks" + " 3 and 4", "주인이 정한 대로", "as the owner decided", "8" + "단계", "plan" + "/x.md",
                 # (the English word in a Korean or Japanese sentence: a particle written on to the number or code)
                 "Task" + " 11에서", "Task" + " 11に", "decision" + " G15의",
                 "(K" + "3)", ", K" + "5)", "(K" + "17)", "(F" + "12)", ", F" + "11)",
                 # (a comment that begins with a code, as one begins with a pitch's name)
                 "# K" + "3: the menu's words", "# R" + "2: kept"):
        assert any(pattern.search(line) for pattern in HELD_TO.values()), line


def test_honest_words_pass():
    # (the address put together too: the public copy is searched for mail addresses, and this file is in it)
    for line in ("T1", "T11", "S1", "fix to T1 (violin1)", "T1 (violin1)에 고정", "T1（violin1）に固定", "G3", "A4",
                 "(A4)", "C4", "(T11)", "(S1)", "the range (C4, A4)", "divisi 2", "Task", "task", "a design decision",
                 "a decision made 0.5 s later", "결정을 바꿉니다", "タスク", "Update from the working repository (abc1234)",
                 "Co-Authored-By: Claude <noreply" + "@anthropic.com>", "(F4)", "(C4, F4)", "(M5, macOS 26 Tahoe)", "F3"):
        assert not any(pattern.search(line) for pattern in HELD_TO.values()), line


def test_the_kinds_that_hold_a_file_follow_its_place():
    every = tuple(HELD_TO)
    program, code = ("a stage", "a task or a decision", "the owner's material"), ("a stage", "a task or a decision")
    for name, kinds in (("README.md", every), ("README.ja.md", every), ("index.html", every), ("CLAUDE.md", every),
                        ("docs/separation-research.md", every), ("docs/manual-source/ko.html", every),
                        ("research/README.md", every), ("samples/SOURCES.md", every),
                        ("src/strings_separator/cli.py", program), ("web/app.js", program),
                        ("web/fonts/OFL.txt", program), ("models/separator.json", program),
                        ("research/lab/guard.py", program), ("research/pyproject.toml", program),
                        ("tests/test_server.py", code), ("web-tests/mix.test.js", code), ("tools/dev/browser.mjs", code),
                        ("tools/dev/smoke/hand.mjs", code), ("tools/dev/pin_separation.py", code),
                        ("tools/dev/demo_stage.html", code),
                        ("docs/manual.html", ()), ("docs/manual.en.html", ()), ("samples/x.mid", ()), ("uv.lock", ()),
                        ("tests/pinned/rules.json", ()), ("src/strings_separator/__pycache__/cli.cpython-312.py", ()),
                        ("research/data/x.json", ())):
        assert kinds_holding(name) == kinds, name
    # what is found is said as the tool says it, a line's kinds named
    assert found_in({"docs/a.md": "one\nAs the owner said in " + "Stage" + " 8\n"}) == [
        "docs/a.md:2: (a stage, who decided, or whose a file was) As the owner said in " + "Stage" + " 8"]
    assert found_in({"tests/t.py": "# as the owner said\n"}) == []  # a test is not held to who decided
    assert found_in({"docs/a.md": "Task" + " 3\n"}, ("a stage",)) == []


def test_a_name_outside_ascii_is_found():
    assert names_outside_ascii(["docs/a.md", "docs/악보.md", "web/メモ.js", "docs/ｆｕｌｌ.md", "docs/café.md",
                                "docs/🎻.md", "samples/a b-c_d.e.mid"]) == sorted(
        ["docs/악보.md", "web/メモ.js", "docs/ｆｕｌｌ.md", "docs/café.md", "docs/🎻.md"])
    assert names_outside_ascii([]) == []


def test_no_public_file_has_a_name_outside_ascii():
    import pytest  # (here: the publishing tool loads this file by its path, where pytest need not be installed)

    names = tracked_public_names()
    if names is None:
        pytest.skip("this folder's tracked files cannot be listed: it is no git repository of its own (unzipped from "
                    "a zip, say), or git cannot be run here or will not read it")
    assert len(names) > 250 and "README.md" in names and "tests/test_public_files.py" in names
    assert not [name for name in names if name.split("/")[0] in OWNERS_FOLDERS]
    assert names_outside_ascii(names) == []
