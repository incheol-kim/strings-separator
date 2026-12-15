"""Whatever the program fetches is accounted for in docs/licenses.md, with its licence."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def squeezed(text: str) -> str:
    """Lower case, letters and digits only: `ONNX Runtime` and `onnxruntime` come out the same."""
    return "".join(c for c in text.lower() if c.isalnum())


def test_every_package_that_is_fetched_is_in_the_licence_notes():
    notes = squeezed((ROOT / "docs" / "licenses.md").read_text("utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text("utf-8"))
    names = [package["name"] for package in lock["package"] if package["name"] != "strings-separator"]
    assert names
    assert [name for name in names if squeezed(name) not in notes] == []


def test_every_soundfont_is_in_the_licence_notes_with_its_licence_beside_it():
    notes = (ROOT / "docs" / "licenses.md").read_text("utf-8")
    fonts = sorted((ROOT / "soundfonts").glob("*.sf3"))
    assert fonts
    for font in fonts:
        assert font.name in notes
        assert (font.parent / f"{font.stem}_License.md").is_file()


def test_every_font_of_the_page_is_among_what_the_repository_holds_with_its_licence_beside_it():
    notes = (ROOT / "docs" / "licenses.md").read_text("utf-8")
    held = notes.split("### 저장소에 들어 있는 것")[1].split("\n### ")[0]
    fonts = sorted((ROOT / "web" / "fonts").glob("*.woff2"))
    assert fonts
    for font in fonts:
        assert f"`web/fonts/{font.name}`" in held, font.name
        licence = font.parent / f"{font.stem}-OFL.txt"
        assert licence.is_file(), licence.name
        assert "SIL OPEN FONT LICENSE Version 1.1" in licence.read_text("utf-8")
        assert f"`web/fonts/{licence.name}`" in held, licence.name


def test_the_model_and_its_description_are_among_what_the_repository_holds_in_the_licence_notes():
    notes = (ROOT / "docs" / "licenses.md").read_text("utf-8")
    held = notes.split("### 저장소에 들어 있는 것")[1].split("\n### ")[0]
    for name in ("models/separator.onnx", "models/separator.json"):
        assert (ROOT / name).is_file(), name
        assert f"`{name}`" in held, name


def test_every_package_the_research_environment_asks_for_is_in_the_licence_notes():
    notes = squeezed((ROOT / "docs" / "licenses.md").read_text("utf-8"))
    project = tomllib.loads((ROOT / "research" / "pyproject.toml").read_text("utf-8"))
    requirements = list(project["project"]["dependencies"])
    for group in project["dependency-groups"].values():
        requirements += group
    names = [re.match(r"[A-Za-z0-9._-]+", requirement).group(0) for requirement in requirements]
    names = [name for name in names if name != "strings-separator"]
    assert len(names) >= 8
    assert [name for name in names if squeezed(name) not in notes] == []
