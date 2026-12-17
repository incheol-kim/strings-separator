"""What the tests make up to work on: small MIDI files, and ways to look into one; copies of the tiny untrained model
of tests/fixtures/ as the program would have its own; the mark of a test that needs ONNX Runtime; the measure of
time of a test that a job is done in time (`in_time`); and the page's words (web/i18n.js), which the documents name
the page's controls by."""

import functools
import heapq
import io
import json
import os
import re
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import mido
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
TINY = Path(__file__).resolve().parent / "fixtures" / "tiny.onnx"

# Why a test that needs the network to run is skipped where ONNX Runtime cannot be imported (pyproject.toml asks for it
# only where it has a wheel; STRINGS_SEPARATOR_TEST_NO_ONNX=1 makes the tests see such a computer, tests/conftest.py).
NO_RUNTIME = ("ONNX Runtime has no wheel for this computer, so the program cannot run its model here and renders with "
              "the rules")


def runtime_here() -> bool:
    """Whether ONNX Runtime can be imported here (what the program's model.load asks first)."""
    try:
        import onnxruntime  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


# A test that runs a network (the program's model or the tiny one): skipped, saying why, where ONNX Runtime cannot be
# imported. A test of what the program does without it runs there too.
needs_runtime = pytest.mark.skipif(not runtime_here(), reason=NO_RUNTIME)


def runtime_marked(values, *needing) -> list:
    """A test's parameters, those in `needing` marked needs_runtime (their ids as they were)."""
    return [pytest.param(value, marks=needs_runtime) if value in needing else value for value in values]


# The rules engine's weights and centres (rules.json), which a copy of the tiny model is given as those of its search.
RULES_FILE = {key: value for key, value in json.loads(
    (ROOT / "src" / "strings_separator" / "separate" / "rules.json").read_text("utf-8")).items()
    if key in ("weights", "centres")}


def copy_of_tiny(folder: Path, *, fitted: bool = True) -> Path:
    """The tiny model in a folder of its own (separator.onnx, with separator.json beside it); `fitted`: its description
    given weights for its search (the rules' with the network's terms at 0), as the fit of the weights gives a model the
    program renders with."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TINY, folder / "separator.onnx")
    shutil.copyfile(TINY.with_suffix(".json"), folder / "separator.json")
    if fitted:
        changed_description(folder / "separator.onnx", **RULES_FILE)
    return folder / "separator.onnx"


def changed_description(path: Path, **fields):
    """The description beside the model `path` with these fields set."""
    description = json.loads(path.with_suffix(".json").read_text("utf-8"))
    path.with_suffix(".json").write_text(json.dumps({**description, **fields}), encoding="utf-8")


def a_model_that(problem: str, folder: Path, monkeypatch) -> None:
    """The program's model (STRINGS_SEPARATOR_MODEL) made one it cannot use, for that reason (a ModelProblem's value):
    its file is not there, it is no model, it was made for another input, or ONNX Runtime cannot be imported (as on a
    computer it has no build for). The test reads the model afresh (`model.forget`)."""
    from strings_separator.separate.features import FEATURES_VERSION
    from strings_separator.separate.model import MODEL_ENV

    if problem == "missing":
        monkeypatch.setenv(MODEL_ENV, str(folder / "none" / "separator.onnx"))
    elif problem == "broken":
        broken = copy_of_tiny(folder / "broken")
        broken.write_bytes(b"not a model at all")
        monkeypatch.setenv(MODEL_ENV, str(broken))
    elif problem == "version":
        other = copy_of_tiny(folder / "other")
        changed_description(other, features_version=FEATURES_VERSION + 1)
        monkeypatch.setenv(MODEL_ENV, str(other))
    elif problem == "runtime":
        monkeypatch.setenv(MODEL_ENV, str(copy_of_tiny(folder / "good")))
        monkeypatch.setitem(sys.modules, "onnxruntime", None)
    else:
        raise ValueError(problem)


class Failing:
    """An ONNX Runtime session that fails while it runs (as one may: out of memory, say)."""

    def run(self, names, feeds):
        raise RuntimeError("the session failed while it ran")


def without_notes(doc, ids):
    """The document without the notes `ids` (their tracks keep every other note, in order), and the new id of each
    note that stays (a note's id is its place in its track, so the notes after one taken out move up)."""
    from dataclasses import replace

    from strings_separator.project import note_id

    tracks, names = [], {}
    for track in doc.tracks:
        kept = [i for i in range(len(track.notes)) if note_id(track.id, i) not in ids]
        names.update((note_id(track.id, i), note_id(track.id, k)) for k, i in enumerate(kept))
        tracks.append(replace(track, notes=tuple(track.notes[i] for i in kept)))
    return replace(doc, tracks=tuple(tracks)), names


def make_midi(tracks, *, ppq=480, tempos=((0, 120),), time_sigs=((0, 4, 4),), format=1, extra_meta=()):
    """A MIDI file as bytes.

    tracks: a list of dicts, each a track with notes:
      text      [text, ...]: text meta events at the start (left out: none)
      name      the track's name (left out: no name event); name_encoding says how it is written
      channel   0..15 (default: the track's place in the list)
      program   a program change at the start (left out: none)
      notes     [(start beat, length in beats, pitch, velocity), ...]; a length of None leaves the note on
      cc        {controller number: [(beat, value), ...]}
      bends     [(beat, pitch wheel value), ...]
      more      [(channel, [(start beat, length, pitch, velocity), ...])]: notes on other channels of the same track
    tempos: [(beat, bpm)], time_sigs: [(beat, numerator, denominator)], both in a conductor track
    (format 1) or in the one track (format 0). extra_meta: [(beat, mido.MetaMessage)] for the same place.
    """
    def ticks(beat):
        return round(beat * ppq)

    conductor = []
    for beat, bpm in tempos:
        conductor.append((ticks(beat), 0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm))))
    for beat, numerator, denominator in time_sigs:
        conductor.append((ticks(beat), 0, mido.MetaMessage("time_signature", numerator=numerator, denominator=denominator)))
    for beat, message in extra_meta:
        conductor.append((ticks(beat), 0, message))

    made = []
    for place, spec in enumerate(tracks):
        channel = spec.get("channel", place)
        events = []
        if "name" in spec:
            text = spec["name"].encode(spec.get("name_encoding", "utf-8")).decode("latin-1")
            events.append((0, 0, mido.MetaMessage("track_name", name=text)))
        for text in spec.get("text", ()):
            events.append((0, 0, mido.MetaMessage("text", text=text)))
        if spec.get("program") is not None:
            events.append((0, 1, mido.Message("program_change", channel=channel, program=spec["program"])))
        for number, points in spec.get("cc", {}).items():
            for beat, value in points:
                events.append((ticks(beat), 2, mido.Message("control_change", channel=channel, control=number, value=value)))
        for beat, value in spec.get("bends", ()):
            events.append((ticks(beat), 2, mido.Message("pitchwheel", channel=channel, pitch=value)))
        for ch, notes in [(channel, spec.get("notes", ())), *spec.get("more", ())]:
            for start, length, pitch, velocity in notes:
                events.append((ticks(start), 3, mido.Message("note_on", channel=ch, note=pitch, velocity=velocity)))
                if length is not None:
                    events.append((ticks(start + length), 1, mido.Message("note_off", channel=ch, note=pitch, velocity=0)))
        made.append(events)

    file = mido.MidiFile(type=format, ticks_per_beat=ppq)
    if format == 0:
        groups = [conductor + [event for events in made for event in events]]
    else:
        groups = [conductor] + made
    for events in groups:
        track = mido.MidiTrack()
        now = 0
        for tick, _, message in sorted(events, key=lambda e: (e[0], e[1])):
            track.append(message.copy(time=tick - now))
            now = tick
        track.append(mido.MetaMessage("end_of_track", time=0))
        file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


def messages(data):
    """Every message of a MIDI file as (track, tick, bytes): two files that give the same list say the same."""
    file = mido.MidiFile(file=io.BytesIO(data))
    found = []
    for place, track in enumerate(file.tracks):
        now = 0
        for message in track:
            now += message.time
            found.append((place, now, tuple(message.bytes())))
    return found


# --- time limits ------------------------------------------------------------------------------------------------------
#
# No test fails on a fixed number of seconds: a computer slower than the one the tests were measured on would fail it
# for no fault of the program. A test's limit is a multiple of a gauge, a small fixed job of the same kind as the job
# it times, run three times just before it on the same computer (its shortest run taken). Two gauges: plain Python of
# the kind the search is, and ONNX Runtime on the tiny model of tests/fixtures/. Neither calls anything of the program
# (test_helpers.py): a gauge that did would grow slower with the job it guards.
#
# How each multiple was found (each test's comment gives its numbers), from the records of runs of its file alone and
# of all the tests: R_max is the job's slowest time in any record over the fastest its gauge was seen in any record (the
# python gauge reads at two levels, below: so the headroom holds when it reads low); H the headroom the test's old limit
# in seconds left over the job's slowest time in the balanced power mode, never more than 4. The multiple is H × R_max,
# rounded up to two digits. And a job that became ten times slower than it was still fails: the multiple is under ten
# times the job's usual time (the middle of three runs of its file alone) over the gauge's slowest reading ("tenfold" in
# the comments: the multiple over that ratio). But no limit is shorter than one gauge: a multiple that came out under 1
# is held at 1, so that a job far smaller than its gauge may grow ten times slower and pass, while a blow-up still fails
# (its test's comment says so).
#
# STRINGS_SEPARATOR_TEST_TIMES (read by the tests only, never by the program) names a file to which every `in_time`
# adds a line of what it measured (the times of the job and the gauge, the multiple and their ratio) and every
# `time_limit` one of its own (the gauge's time, the multiple and the limit): how the multiples of the tests were found.
TIMES_ENV = "STRINGS_SEPARATOR_TEST_TIMES"

T = TypeVar("T")

# The python gauge's search: a line of notes placed one after another on four tracks, the `_GAUGE_WIDTH` cheapest ways
# kept after each. Sizes that make it about 0.1 s in the balanced power mode of the computer the multiples were
# measured on. There (on 2026-12-17) it read at two levels in that one mode: 0.098 to 0.104 s before some tests and
# 0.110 to 0.144 s (mostly 0.12 to 0.134) before others, either level before any test, while the jobs it was measured
# against kept within about 4%. The cause was not confirmed. The runtime gauge, on the same cores, kept within 0.109
# to 0.117 s, which speaks against the processor's two kinds of cores as the cause. The multiples are taken over the
# gauge's fastest reading.
_GAUGE_NOTES = 2800
_GAUGE_WIDTH = 32
_GAUGE_CENTRES = (74, 67, 60, 50)
# The runtime gauge: so many runs of the tiny model over one window of zeros, about 0.1 s in that mode.
_GAUGE_WINDOWS = 100


def python_gauge() -> None:
    """A fixed job of plain Python of the kind the program's search is: a small search of its own, each way a tuple,
    the cost of a note on a track kept in a dict, the ways of each step on a heap and the cheapest of each state kept.
    The same work every time; nothing of the program."""
    heights: dict[tuple[int, int], float] = {}
    paths = [(0.0, (0,) * len(_GAUGE_CENTRES))]
    for k in range(_GAUGE_NOTES):
        pitch = 40 + (k * 37) % 48  # a fixed line of pitches
        ways: list[tuple[float, tuple[int, ...]]] = []
        for cost, last in paths:
            for t, centre in enumerate(_GAUGE_CENTRES):
                height = heights.get((t, pitch))
                if height is None:
                    height = heights[(t, pitch)] = 0.15 * abs(pitch - centre)
                step = 8.0 if last[t] == 0 else 0.5 * abs(pitch - last[t])
                heapq.heappush(ways, (cost + height + step, last[:t] + (pitch,) + last[t + 1:]))
        kept: dict[tuple[int, ...], float] = {}
        while ways and len(kept) < _GAUGE_WIDTH:
            cost, last = heapq.heappop(ways)
            kept.setdefault(last, cost)
        paths = [(cost, last) for last, cost in kept.items()]


@functools.cache
def _tiny_session():
    """The tiny model in an ONNX Runtime session of its own, made as the program makes its sessions (the CPU, one
    thread, the operations in order) but not by the program; made once and kept."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    return onnxruntime.InferenceSession(TINY.read_bytes(), options, providers=["CPUExecutionProvider"])


def runtime_gauge() -> None:
    """A fixed job of ONNX Runtime: the tiny model of tests/fixtures/ run over one window of zeros (2,048 notes of 22
    features) `_GAUGE_WINDOWS` times, by ONNX Runtime directly. Nothing of the program."""
    session = _tiny_session()
    zeros = np.zeros((1, 2048, 22), dtype=np.float32)
    feeds = {session.get_inputs()[0].name: zeros}
    for _ in range(_GAUGE_WINDOWS):
        session.run(None, feeds)


def best_of_three(job: Callable[[], object]) -> float:
    """The shortest of three runs of `job`, in seconds."""
    best = float("inf")
    for _ in range(3):
        since = time.perf_counter()
        job()
        best = min(best, time.perf_counter() - since)
    return best


def _recorded(**measured) -> None:
    """A line of what was measured, with the test it was measured in, added to the file STRINGS_SEPARATOR_TEST_TIMES
    names; nothing when it names none."""
    if record := os.environ.get(TIMES_ENV):
        with open(record, "a", encoding="utf-8") as file:
            file.write(json.dumps({"test": os.environ.get("PYTEST_CURRENT_TEST"), **measured}) + "\n")


def time_limit(gauge: Callable[[], object], times: float) -> float:
    """A time limit in seconds: `times` the gauge's best of three runs, on this computer now. Recorded (the gauge's
    time, the multiple and the limit) when STRINGS_SEPARATOR_TEST_TIMES names a file."""
    measure = best_of_three(gauge)
    limit = times * measure
    _recorded(gauge=measure, times=times, limit=limit)
    return limit


def in_time(job: Callable[[], T], *, gauge: Callable[[], object], times: float, runs: int = 1) -> T:
    """What `job` gives (its last run), when it is done within `times` the gauge's time (its best of three runs, found
    first); else an AssertionError that says both times and the multiple. A small job is run `runs` times and its
    shortest run counts. With STRINGS_SEPARATOR_TEST_TIMES naming a file, a line of what was measured is added to it."""
    measure = best_of_three(gauge)
    limit = times * measure
    spent = float("inf")
    for _ in range(runs):
        since = time.perf_counter()
        given = job()
        spent = min(spent, time.perf_counter() - since)
    _recorded(job=spent, gauge=measure, times=times, ratio=spent / measure)
    assert spent < limit, f"took {spent:.2f} s, more than {times} × the gauge's {measure:.3f} s ({limit:.2f} s)"
    return given


# --- the page's words -------------------------------------------------------------------------------------------------

def page_words(language: str) -> dict[str, str]:
    """The page's words in a language, by their keys, as web/i18n.js writes them (KO, EN, JA)."""
    text = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    block = re.search(rf"^const {language.upper()} = \{{\n(.*?)^\}};", text, re.DOTALL | re.MULTILINE).group(1)
    entry = re.compile(r"""^\s*'([^']+)':\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"),?\s*$""", re.MULTILINE)
    return {key: (single if single is not None else double).replace("\\'", "'").replace('\\"', '"')
            for key, single, double in entry.findall(block)}


def menu_fix_family(language: str) -> re.Pattern:
    """The lines of the menu's fix family in a language, matched whole: menu.fix with its {track} as T and digits and
    its {instrument} as one of the words of instrument.* ("fix to T2 (viola)")."""
    words = page_words(language)
    instruments = "|".join(re.escape(word) for key, word in words.items() if key.startswith("instrument."))
    stands_for = {"{track}": r"T\d+", "{instrument}": f"(?:{instruments})"}
    return re.compile("".join(stands_for.get(part, re.escape(part))
                              for part in re.split(r"(\{track\}|\{instrument\})", words["menu.fix"])))


INLINE_CODE = re.compile(r"(`+).*?\1")  # `code`, or ``code with a ` in it``
BRACKETED = re.compile(r"\[([^\[\]\n]+)\](?!\()")  # [name], not the words of a link: [words](address)


def names_in_brackets(text: str) -> list[str]:
    """Every name a Markdown text gives in square brackets, in order: what stands in [ ] outside code (``` blocks and
    `…`) and is not a link's words ([words](address))."""
    prose, in_code = [], False
    for line in text.split("\n"):
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code:
            prose.append(INLINE_CODE.sub("", line))
    return BRACKETED.findall("\n".join(prose))


def not_the_pages(names: list[str], language: str) -> list[str]:
    """The names that are no word of the page in a language: neither the value of a key of web/i18n.js nor a line of
    the menu's fix family."""
    words, fix = set(page_words(language).values()), menu_fix_family(language)
    return [name for name in names if name not in words and not fix.fullmatch(name)]
