"""The public files say what they mean themselves: none points at the owner's material (plan/, reports/,
research_notes/, resources/, human-review/), which stays out of the public repository, so a pointer there would
lead nowhere."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = re.compile(r"(?<![\w.-])(plan|reports|research_notes|resources|human-review)/|research_notes|human-review")
TEXT = (".py", ".md", ".js", ".mjs", ".html", ".css", ".json", ".toml", ".txt")


def public_files() -> list[Path]:
    """research/'s code, tests and README; the text files of docs/, src/ and web/; the descriptions of models/."""
    research = ROOT / "research"
    found = [research / "README.md", research / "pyproject.toml", *research.glob("*.py"),
             *(research / "lab").rglob("*.py"), *(research / "tests").rglob("*.py"), *(ROOT / "models").glob("*.json")]
    for folder in ("docs", "src", "web"):
        found += [file for file in (ROOT / folder).rglob("*")
                  if file.suffix in TEXT and "__pycache__" not in file.parts]
    return sorted(found)


def all_public_files() -> list[Path]:
    """public_files() and the tests and tools that are public too."""
    return sorted([*public_files(), *(ROOT / "tests").glob("*.py"), *(ROOT / "web-tests").glob("*.js"),
                   *(ROOT / "tools" / "dev").glob("*.py"), *(ROOT / "tools" / "dev").rglob("*.mjs")])


# How the owner's documents name a decision (a capital letter and a number, in brackets, after a comma, or before a
# colon at the start of a comment) or a task (the word and a number). The last form of a decision takes fewer letters:
# a comment may begin with a pitch's name ("# G5: no seat"), so the letters of the pitches that no decision of the
# owner's documents is written with there (A, C, D, G) are left out.
CODE = re.compile(r"\([ABCDEGPRS]\d{1,2}\)|, [ABCDEGPRS]\d{1,2}[):]|# [BERPS]\d{1,2}:|\b(?i:task) \d+\b")


def test_no_public_file_names_a_decision_by_its_code():
    # A public file says what was decided, not where it was decided.
    files = all_public_files()
    assert ROOT / "web" / "app.js" in files and ROOT / "web-tests" / "mix.test.js" in files
    assert ROOT / "tools" / "dev" / "smoke" / "machinery.mjs" in files
    naming = [f"{file.relative_to(ROOT).as_posix()}:{number}: {line.strip()}"
              for file in files
              for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1)
              if CODE.search(line)]
    assert naming == []


def test_no_public_file_points_at_the_owners_material():
    files = public_files()
    assert len(files) > 40 and ROOT / "docs" / "separation-research.md" in files
    assert ROOT / "models" / "separator.json" in files
    pointing = [f"{file.relative_to(ROOT).as_posix()}:{number}: {line.strip()}"
                for file in files
                for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1)
                if PRIVATE.search(line)]
    assert pointing == []
