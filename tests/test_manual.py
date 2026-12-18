"""The manuals that are passed on (docs/manual.html in Korean, then docs/manual.en.html and docs/manual.ja.html) are
made from docs/manual-source/ by tools/dev/build_manual.py: each must be what its source says, with its pictures in it
and nothing fetched from elsewhere, and must speak of the program as it is now, naming the page's controls as the page
names them."""

import html
import importlib.util
import json
import re
import tomllib
from html.parser import HTMLParser
from pathlib import Path

import pytest

from helpers import menu_fix_family, page_words
from test_readme import render_options

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SOURCE = DOCS / "manual-source"

_spec = importlib.util.spec_from_file_location("build_manual", ROOT / "tools" / "dev" / "build_manual.py")
build_manual = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_manual)

# The languages whose manual is written: the Korean one first, the others on its skeleton.
WRITTEN = ("ko", "en", "ja")

VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
REPOSITORY = "https://github.com/incheol-kim/strings-separator"

# The chapters, by their ids, in their order.
CHAPTERS = ["quick", "window", "parts", "auto", "render", "tracks", "sources", "ranges", "piece", "roll", "hand", "score",
            "listen", "save", "kept", "settings", "command", "start", "how", "trouble"]

# The controls that have a name on the page (web/i18n.js): a manual calls each what the page calls it in that language.
CONTROLS = [
    "open", "start-over", "manage", "divisi", "doubling", "pedal", "ranges", "auto", "auto.divisiTo", "auto.tracksTo",
    "auto.safe", "render", "engine", "engine.rules", "engine.model", "reset-fixed", "reset-deleted", "volume", "listen",
    "listen.source", "listen.target", "sound", "sound.soundfont", "sound.synth", "incremental", "include-deleted", "save",
    "tips", "theme.to.dark", "theme.to.light", "zoom.fit", "cancel", "tracks", "add-target", "roll.view",
    "roll.kind.normal", "roll.kind.divisi", "roll.kind.doubled", "roll.kind.fixed", "roll.kind.out", "roll.kind.deleted",
    "roll.kind.differs", "row.named", "row.use", "row.mute", "row.solo", "row.view", "row.divisi", "row.doubling-main",
    "row.doubling-sub", "manage.shown", "manage.sift", "manage.madeHere", "ranges.low", "ranges.high", "ranges.default",
    "menu.release", "menu.delete", "menu.restore", "instrument.vn1", "instrument.vn2", "instrument.va", "instrument.vc",
    "instrument.cb", "instrument.other",
]

PICTURE = re.compile(r"<img [^>]*>")
# The one overlay a picture shown smaller than it is opens in: its <img> has no picture of its own (the picture
# pressed lends it its src), so the manual's pictures are those outside it.
OVERLAY = re.compile(r"<dialog\b[^>]*>.*?</dialog>", re.DOTALL)
# What the build puts in for a picture's name, and the name it stands for: taken out of the two sides alone, so
# that everything else of a picture (its alt, its class, its place) is held to the source.
PUT_IN = re.compile(r'src="data:image/webp;base64,[A-Za-z0-9+/]+=*" width="\d+" height="\d+"')
NAMED = re.compile(r'data-shot="[\w-]+"')


def without_pictures(page: str) -> str:
    return PICTURE.sub("<img>", page)


def without_what_the_build_puts_in(page: str) -> str:
    return NAMED.sub("(picture)", PUT_IN.sub("(picture)", page))


def built(language: str) -> str:
    return (DOCS / build_manual.LANGUAGES[language][1]).read_text(encoding="utf-8")


def source_of(language: str) -> str:
    return (SOURCE / f"{language}.html").read_text(encoding="utf-8")


# What makes a manual's outline: its blocks, its pictures and its links, each with what places it (its id, its
# class, where it leads, the picture it names), and the keys each block names (kbd: the same keys in every
# language, in whatever order its sentence puts them). The other words inside (and the marks words carry: strong,
# code, span.key) are each language's own, and so is where a strip of the bar opens (from-end: at its right end):
# the bar wraps otherwise in each language (two rows in Korean, three in English and Japanese), so what a strip is
# about may lie at its right end in one language and at its left in another.
OUTLINE = {"h1", "h2", "h3", "p", "ul", "ol", "li", "div", "figure", "figcaption", "img", "table", "tr", "th", "td",
           "pre", "footer", "a"}
PLACED_BY = ("id", "class", "href", "data-shot", "data-seconds")
OWN_TO_EACH = {"from-end"}


class _Outline(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list[list] = []  # each: the element and what places it, then the keys named in it
        self.key: list[str] | None = None  # the words of the kbd being read

    def handle_starttag(self, tag, attrs):
        if tag in OUTLINE:
            attrs = dict(attrs)
            if "class" in attrs:
                attrs["class"] = " ".join(word for word in attrs["class"].split() if word not in OWN_TO_EACH)
            self.found.append([(tag, *((name, attrs[name]) for name in PLACED_BY if name in attrs)), []])
        elif tag == "kbd":
            self.key = []

    def handle_data(self, data):
        if self.key is not None:
            self.key.append(data)

    def handle_endtag(self, tag):
        if tag == "kbd" and self.key is not None:
            self.found[-1][1].append("".join(self.key).strip())
            self.key = None


def outline(language: str) -> list[tuple]:
    """A language's words as their outline, in order (the head comment, which names the frame's words, left out):
    each element with what places it, and the keys (kbd) named in it before the next element begins."""
    reading = _Outline()
    reading.feed(source_of(language).split("-->", 1)[1])
    reading.close()
    return [(*element, ("kbd", *sorted(keys))) if keys else element for element, keys in reading.found]


@pytest.mark.parametrize("language", WRITTEN)
def test_a_manual_is_built_from_its_source(language):
    made = built(language)
    assert without_what_the_build_puts_in(made) == without_what_the_build_puts_in(build_manual.assembled(language)), (
        f"docs/{build_manual.LANGUAGES[language][1]} is not what docs/manual-source/ says: build it again "
        "(uv run python tools/dev/build_manual.py)")
    assert f'<html lang="{language}">' in made and "{{" not in without_pictures(made)


@pytest.mark.parametrize("language", WRITTEN)
def test_every_picture_is_inside_the_manual(language):
    pictures = PICTURE.findall(OVERLAY.sub("", built(language)))
    assert len(pictures) > 30
    assert all(re.search(r' src="data:image/webp;base64,[A-Za-z0-9+/]+=*" width="\d+" height="\d+"', picture) for picture in pictures)
    assert not [picture for picture in pictures if "data-shot" in picture]
    assert all(re.search(r'alt="[^"]{4,}"', picture) for picture in pictures)  # each says what it shows


# A picture shown smaller than it is (a picture of the whole window, in the text's column) opens at its own size in one
# overlay, by the mouse or by the keyboard; which pictures can be pressed is the script's to decide in the reader's
# window, so that without scripts the manual is only read, as it was.
@pytest.mark.parametrize("language", WRITTEN)
def test_a_picture_shown_smaller_opens_at_its_own_size_inside_the_manual(language):
    made, (said, _, _) = built(language), build_manual.words_of(language)
    dialogs = re.findall(r"<dialog\b[^>]*>.*?</dialog>", made, re.DOTALL)
    assert len(dialogs) == 1
    assert dialogs[0].startswith(f'<dialog id="larger" aria-label="{html.escape(said["larger"], quote=True)}">')
    assert f'aria-label="{html.escape(said["close"], quote=True)}"' in dialogs[0]
    assert "<img" in dialogs[0] and "src=" not in dialogs[0]  # (the picture pressed lends its own: nothing twice)
    assert ' title="' not in made and "showModal" in made
    # A picture that opens keeps its alt as its name, so that a reader hears what it shows, and says beside its name
    # what pressing it does: its description is one element, never shown, which the build fills with the language's
    # word. The script names that element as the description and says the picture opens a dialog; it has no word of
    # its own to lay over a picture's name.
    assert re.findall(r'<span id="opens-larger" hidden>([^<]*)</span>', made) == [html.escape(said["larger"], quote=True)]
    assert made.count('id="opens-larger"') == 1
    script = made.split("<script>", 1)[1]
    assert "setAttribute('aria-describedby', 'opens-larger')" in script
    assert "setAttribute('aria-haspopup', 'dialog')" in script
    words = json.loads(re.search(r"^const WORDS = (\{.*\});", script, re.MULTILINE).group(1))
    assert sorted(words) == ["auto", "back", "next", "stop"] and "WORDS.larger" not in script


class _Dialogs(HTMLParser):
    """The attributes of each <dialog> of a page, read as a browser reads them (a script's text is not read)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list[dict] = []

    def handle_starttag(self, tag, attrs):
        if tag == "dialog":
            self.found.append(dict(attrs))


def dialogs_of(page: str) -> list[dict]:
    reading = _Dialogs()
    reading.feed(page)
    reading.close()
    return reading.found


@pytest.mark.parametrize("language", WRITTEN)
def test_without_scripts_a_manuals_pictures_are_as_they_were(language):
    made = built(language)
    pictures = PICTURE.findall(made)
    assert [picture for picture in pictures if re.search(r'tabindex=|role=|aria-|class="[^"]*\bopens\b', picture)] == []
    # a dialog that is not open shows nothing (its attributes read as such: the word "open" in a label opens nothing)
    assert [dialog for dialog in dialogs_of(made) if "open" in dialog] == []
    assert dialogs_of('<dialog aria-label="Pictures open at full size"></dialog><dialog open></dialog>') == [
        {"aria-label": "Pictures open at full size"}, {"open": None}]


@pytest.mark.parametrize("language", WRITTEN)
def test_a_manual_says_a_picture_can_be_opened_larger(language):
    sentence = {"ko": "누르면 제 크기로 볼 수 있습니다", "en": "opens at full size when you click or tap it",
                "ja": "クリック（タップ）すると元の大きさで見られます"}[language]
    assert sentence in source_of(language)


@pytest.mark.parametrize("language", WRITTEN)
def test_a_manual_says_its_pictures_leave_the_version_out(language):
    sentence = {"ko": "그 자리를 비워 두었습니다", "en": "leave its place blank", "ja": "その場所を空けてあります"}[language]
    assert sentence in source_of(language)


def test_every_picture_a_manual_names_is_one_the_tool_takes():
    taken = set(json.loads((SOURCE / "shots.json").read_text(encoding="utf-8")))
    for language in WRITTEN:
        named = re.findall(r'data-shot="([\w-]+)"', source_of(language))
        assert len(named) == len(set(named)), f"{language}: a picture is named twice"
        assert set(named) == taken, (f"{language}: named but not taken {sorted(set(named) - taken)}, "
                                     f"taken but not named {sorted(taken - set(named))}")


@pytest.mark.parametrize("language", WRITTEN)
def test_a_manual_speaks_of_what_the_program_has_now(language):
    source = source_of(language)
    options = render_options()
    assert {"--targets", "--safe", "--engine", "--out-dir"} <= options
    # an option is found as itself: --out is not found in --out-dir, nor --doubling in --doubling-main
    assert sorted(option for option in options if not re.search(rf"(?<![\w-]){option}(?![\w-])", source)) == []
    for words in ("kill.bat 5959", "user/sessions"):
        assert words in source, words
    assert re.findall(r'<h2 id="([\w-]+)"', source) == CHAPTERS
    made = without_pictures(built(language))
    for target in re.findall(r'href="#([\w-]+)"', made):  # every link inside the manual leads somewhere
        assert f'id="{target}"' in made, target


@pytest.mark.parametrize("language", WRITTEN)
def test_the_page_names_in_a_manual_are_the_pages_own(language):
    words, source = page_words(language), source_of(language)
    assert len(words) > 200
    missing = [f"{key}: {words[key]}" for key in CONTROLS if words[key] not in source]
    assert missing == []


@pytest.mark.parametrize("language", WRITTEN)
def test_the_menus_fix_line_in_a_manual_is_the_pages(language):
    words = page_words(language)
    line = words["menu.fix"].replace("{track}", "T2").replace("{instrument}", words["instrument.vn2"])
    assert f'<span class="key">{line}</span>' in source_of(language)


MENU = ("menu.release", "menu.delete", "menu.restore")


@pytest.mark.parametrize("language", [code for code in WRITTEN if code != "en"])
def test_the_menus_entries_in_a_manual_are_in_its_language(language):
    # The menu speaks the page's language, so a manual quotes its entries (a key span each) in its own language's words:
    # looked for as key spans, since the short words are met in other sentences too. And no key span is an entry as the
    # English menu has it.
    words, source = page_words(language), source_of(language)
    assert [key for key in MENU if f'<span class="key">{words[key]}</span>' not in source] == []
    english, english_fix = {page_words("en")[key] for key in MENU}, menu_fix_family("en")
    spans = re.findall(r'<span class="key">([^<]*)</span>', source)
    assert len(spans) > 30
    assert [span for span in spans if span in english or english_fix.fullmatch(span)] == []


@pytest.mark.parametrize("language", [code for code in WRITTEN if code != "ko"])
def test_the_languages_say_the_same_things_in_the_same_order(language):
    # the same chapters and the same blocks in each, in the same order: a picture where the Korean has one, as many
    # items in a list, a note where it has a note, the same links
    korean, own = outline("ko"), outline(language)
    for at, (theirs, ours) in enumerate(zip(korean, own), start=1):
        assert ours == theirs, f"{language}.html parts from ko.html at its element {at}: {ours} where ko.html has {theirs}"
    assert len(own) == len(korean), f"{language}.html has {len(own)} elements of the outline, ko.html {len(korean)}"


@pytest.mark.parametrize("language", WRITTEN)
def test_a_manual_leads_to_the_others_and_to_its_own_parts(language):
    made = without_pictures(built(language))
    # the line of the languages: the three manuals, in the order of the tool, this one marked as the one read
    switch = re.search(r'<div class="languages">(.*?)</div>', made).group(1)
    links = re.findall(r'<a href="([^"]+)" lang="(\w+)" hreflang="\2"( aria-current="true")?>([^<]+)</a>', switch)
    assert [(href, code, name) for href, code, _, name in links] == [
        (file, code, name) for code, (name, file) in build_manual.LANGUAGES.items()]
    assert [code for _, code, current, _ in links if current] == [language]
    assert switch.count("aria-current") == 1
    # the contents: a chapter for each line, in order, and the name of the manual leads to its top
    nav = re.search(r'<nav class="contents"[^>]*>(.*?)</nav>', made, re.DOTALL).group(1)
    main = re.search(r'<main id="top">(.*?)</main>', made, re.DOTALL).group(1)
    assert re.findall(r'<li(?: class="first")?><a href="#([\w-]+)">', nav) == CHAPTERS
    assert re.findall(r'<h2 id="([\w-]+)"', main) == CHAPTERS
    assert re.findall(r'<a class="name" href="#([\w-]+)">', nav) == ["top"]


@pytest.mark.parametrize("language", WRITTEN)
def test_a_manual_says_which_version_it_is_of(language):
    made = built(language)
    assert f"Strings Separator {VERSION}" in made
    assert "--version" in made  # ... and how to ask the program which one it is


def test_no_korean_particle_hangs_on_the_versions_last_digit():
    # 을 or 를, 이 or 가 ... is chosen by the sound the word before it ends with: after 0.0.1 (일) 을, after 0.0.2 (이)
    # 를. A particle right after {{version}} would be right for some versions only; a word between ("버전을") is not.
    assert re.findall(r"\{\{version\}\}[가-힣]+", source_of("ko")) == []


ZIP_ADDRESS = re.compile(r'[\w:/.-]*/archive/[^"\s<]+')  # the address of a zip GitHub makes of the repository


def test_whoever_does_not_use_git_is_told_where_the_zip_of_this_version_is():
    for language in WRITTEN:
        # in the quick start and where starting is told, and no other zip: the words leave the version to the build,
        # so that a manual leads to the zip of its own version
        tag_zip = f"{REPOSITORY}/archive/refs/tags/v{{version}}.zip"
        assert ZIP_ADDRESS.findall(source_of(language)) == [tag_zip.format(version="{{version}}")] * 2, language
        made = without_pictures(built(language))
        assert ZIP_ADDRESS.findall(made) == [tag_zip.format(version=VERSION)] * 2, language
        assert f'href="{REPOSITORY}/releases"' in made, language  # the other versions, and what changed in each


def test_the_program_is_the_version_pyproject_says():
    # (an environment that was not synced after the version was changed still says the old one: uv sync)
    from strings_separator import __version__
    assert __version__ == VERSION


@pytest.mark.parametrize("language", WRITTEN)
def test_a_manual_needs_nothing_but_itself(language):
    made = built(language)
    for fetched in ("<link href", "<link rel", "<script src", 'src="http', "url(http", "@import"):
        assert fetched not in made, fetched
    assert (DOCS / build_manual.LANGUAGES[language][1]).stat().st_size < 6_000_000


def test_the_first_page_sends_a_visitor_to_the_manual_in_their_language():
    # The site is the repository as it is (the empty .nojekyll asks GitHub Pages to serve it unprocessed), and its first
    # page, the root's index.html, sends a visitor on to a manual by the first two letters of the browser's language:
    # Korean and Japanese to theirs, every other language to the English one. Where each language is sent is held by
    # web-tests/first_page.test.js, which runs the page's own script without a browser. Without scripts the three are
    # links, each named by its language as the manuals' own line of languages names it.
    page = (ROOT / "index.html").read_text(encoding="utf-8")
    links = re.findall(r'<a href="docs/([^"]+)" lang="(\w+)" hreflang="\2">([^<]+)</a>', page)
    assert links == [(file, code, name) for code, (name, file) in build_manual.LANGUAGES.items()]
    assert all((DOCS / file).is_file() for file, *_ in links)
    # it says nothing of its own and needs nothing but itself
    assert "title=" not in page and not re.search(r"<link|src=|@import|url\(|https?:", page)
    assert (ROOT / ".nojekyll").read_bytes() == b""


# --- the tool itself, on words and pictures of a test's own -------------------------------------------------------

HEAD = ("<!--\ntitle: T\ndescription: D\ncontents: C\nback: B\nnext: N\nauto: A\nstop: S\nlarger: L\nclose: X\n-->\n"
        "<!-- nav -->\n<ol></ol>\n<!-- main -->\n")


@pytest.fixture
def own_words(tmp_path, monkeypatch):
    """The tool pointed at a folder of the test's own: the shell as it is, the words and the pictures the test
    writes, and the built manual written there (never into docs/)."""
    (tmp_path / "manual-source").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "manual-source" / "shell.html").write_bytes((SOURCE / "shell.html").read_bytes())
    monkeypatch.setattr(build_manual, "SOURCE", tmp_path / "manual-source")
    monkeypatch.setattr(build_manual, "ROOT", tmp_path)
    (tmp_path / "shots" / "ko").mkdir(parents=True)
    (tmp_path / "shots" / "ko" / "one.webp").write_bytes(b"RIFF....WEBP")
    (tmp_path / "shots" / "ko" / "index.json").write_text('{"one": [10, 20]}', encoding="utf-8")

    def words(main: str, head: str = HEAD) -> None:
        (tmp_path / "manual-source" / "ko.html").write_text(head + main, encoding="utf-8")
    return words


def test_the_tool_stops_on_words_whose_head_does_not_name_what_the_page_says(own_words):
    own_words('<p>x</p>\n', HEAD.replace("stop: S\n", ""))
    with pytest.raises(build_manual.ManualError, match="stop"):
        build_manual.words_of("ko")
    # ... and the words of the overlay a picture opens in
    own_words('<p>x</p>\n', HEAD.replace("close: X\n", ""))
    with pytest.raises(build_manual.ManualError, match="close"):
        build_manual.words_of("ko")


def test_the_tool_stops_on_a_picture_it_cannot_put_in_and_names_it(own_words, tmp_path):
    shots = tmp_path / "shots"
    own_words('<img data-shot="one" alt="one picture"><img data-shot="two" alt="no such picture">\n')
    with pytest.raises(build_manual.ManualError, match="two"):
        build_manual.build("ko", shots)
    # a name that is no picture's name is not passed over: it is named
    for name in ("one two", "one.webp", ""):
        own_words(f'<img data-shot="one" alt="one picture"><img data-shot="{name}" alt="a wrong name">\n')
        with pytest.raises(build_manual.ManualError, match=re.escape(f'"{name}"')):
            build_manual.build("ko", shots)
    assert not (tmp_path / "docs" / "manual.html").exists()
    # the right name, the picture there with its size: built
    own_words('<img data-shot="one" alt="one picture">\n')
    made = build_manual.build("ko", shots).read_text(encoding="utf-8")
    assert '<img src="data:image/webp;base64,UklGRi4uLi5XRUJQ" width="10" height="20" alt="one picture">' in made


def test_the_tool_writes_no_manual_while_one_of_the_languages_cannot_be_built(own_words, tmp_path):
    # the Korean picture is there, the English one is not: nothing is written, and a manual made before stays as it was
    own_words('<img data-shot="one" alt="one picture">\n')
    (tmp_path / "manual-source" / "en.html").write_text(HEAD + '<img data-shot="one" alt="one picture">\n',
                                                         encoding="utf-8")
    (tmp_path / "docs" / "manual.html").write_text("a manual made before\n", encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        build_manual.main(["--shots", str(tmp_path / "shots")])
    assert "--lang=en" in stopped.value.code
    assert sorted(file.name for file in (tmp_path / "docs").iterdir()) == ["manual.html"]
    assert (tmp_path / "docs" / "manual.html").read_text(encoding="utf-8") == "a manual made before\n"
    # once the English picture is there too, both are written
    (tmp_path / "shots" / "en").mkdir()
    for name in ("one.webp", "index.json"):
        (tmp_path / "shots" / "en" / name).write_bytes((tmp_path / "shots" / "ko" / name).read_bytes())
    build_manual.main(["--shots", str(tmp_path / "shots")])
    assert sorted(file.name for file in (tmp_path / "docs").iterdir()) == ["manual.en.html", "manual.html"]
    assert "UklGRi4uLi5XRUJQ" in (tmp_path / "docs" / "manual.html").read_text(encoding="utf-8")


def test_the_tool_says_why_it_stopped_and_ends_with_status_1(own_words, tmp_path):
    own_words('<img data-shot="two" alt="no such picture">\n')
    with pytest.raises(SystemExit) as stopped:
        build_manual.main(["--shots", str(tmp_path / "shots")])
    assert isinstance(stopped.value.code, str) and "two" in stopped.value.code  # (a sentence on stderr, and status 1)
