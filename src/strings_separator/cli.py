"""The command line of the Strings Separator.

    strings-separator serve [piece.mid] [--port N] [--no-open] [--engine model|rules|deal]
                                                           the page: open it in the browser and work there
    strings-separator piece.mid 5960                       the same as serve piece.mid --port 5960
    strings-separator piece.mid 5961 --engine model        the same as serve piece.mid --port 5961 --engine model
                                                           (the options of serve pass on as they are)
    strings-separator list piece.mid                       the tracks of a file, with their numbers
    strings-separator render piece.mid --targets vn1,vn2,va,vc
                                                           separate the notes, write piece_sep.mid beside it

A wrong usage ends with 2 before any file is touched (argparse says what is wrong); a file that
cannot be done is said on stderr and the exit code is 1 at the end, the other files done all the
same. A result of this program that a pattern finds is left out, with a line on stderr (named
alone it is rendered). No file the run renders is written over: a file whose result would go where
one of them is fails (a result a pattern left out is written over, as a render again replaces it).
A result is written beside its place and put there whole. The numbers of tracks are those `list` shows.

`--engine` of `render` names the engine that renders and auto-arranges; without it the program's own
(separate.DEFAULT_ENGINE). When it names "model" and the program cannot use its model, the rules render
instead, and one line on stderr says so and why, once a run: as the run begins, or when a file is
rendered with the rules because the model failed while it scored it, or refused by --safe after such a
render (before the refusal). Nothing else changes: the exit code, --safe and what is written are as with
the rules. (What was found is said on stderr too, by the model itself: separate.model.log.)

`--engine` of `serve` names the engine a piece opens with on the page when none is kept for it (the
engine is a setting of the piece there, chosen beside Render); without it the program's own. When it
names "model" and the program cannot use its model, the same line on stderr says so as the server
starts, and pieces open with the rules.
"""

import argparse
import glob
import json
import os
import re
import sys
import unicodedata
import webbrowser
from dataclasses import dataclass, replace
from pathlib import Path

from . import __version__
from .instruments import INSTRUMENTS, STRINGS, TRACK_NAMES, pitch_name, pitch_number
from .midi_io import Document, Track, UnsupportedMidi, parse_midi, read_midi_file, write_midi
from .naming import BadSaveName, default_name, resolve, same_file
from .project import ProjectState, SourceState, TargetState, aside, default_state, opens_in_use, playing
from .separate import DEFAULT_ENGINE, ENGINES, Overflow, auto_targets, model, model_problem, separate
from .separate.auto import MOST_DIVISI, NoSafeEnsemble
from .separate.model import ModelProblem
from .separate.report import overflow_to_json
from .server import DEFAULT_PORT, make_server

_PEDAL = 64  # the controller number of the sustain pedal
_DRUM_CHANNEL = 9
_PITCH = r"(?:[A-Ga-g][#b]?-?\d+|\d+)"


_COMMANDS = ("serve", "list", "render")
# The options of serve that the words without a command may hold, passed on as they are: those that take a value
# (the word after them, or after "="), and the switch.
_SERVE_VALUED = ("--port", "--engine")
_SERVE_SWITCHES = ("--no-open",)


def shorthand(words: list[str]) -> list[str]:
    """The words as the program takes them. Without a command they are for the page, which is what
    run.bat is mostly started for: a MIDI file to open, as a bare number the port, and the options of
    serve with their values (run.bat piece.mid 5960 --engine model). Words of which one is none of
    these are left as they are, for argparse to say."""
    if not words:
        return ["serve"]
    if words[0] in _COMMANDS:
        return list(words)
    page, rest = ["serve"], list(words)
    while rest:
        word = rest.pop(0)
        if word in _SERVE_VALUED:
            page += [word, *rest[:1]]  # the value as it is (argparse says what is wrong with it, or that it is missing)
            del rest[:1]
        elif word in _SERVE_SWITCHES or word.startswith(tuple(f"{option}=" for option in _SERVE_VALUED)):
            page.append(word)
        elif word.isascii() and word.isdecimal():
            page += ["--port", word]
        elif word.lower().endswith((".mid", ".midi")) and not word.startswith("-"):
            page.append(word)
        else:
            return list(words)
    return page


class _Refused(Exception):
    """A file cannot be done; the message says why (it is said on stderr, and the rest go on). `engine`: of a refusal
    of --safe, the engine of the render it rests on (the rules when the model failed while it scored the file)."""

    def __init__(self, message: str, engine: str | None = None):
        super().__init__(message)
        self.engine = engine


class _LeftOut(Exception):
    """A file a pattern found is not one to render; the message says why (on stderr). No failure."""


# ---------------------------------------------------------------------------------------------
# The values of options: a wrong shape is a usage error (argparse ends with 2 before any file)

def _numbers(text: str) -> tuple[int, ...]:
    parts = [part.strip() for part in text.split(",")]
    if not all(part.isascii() and part.isdecimal() for part in parts):
        raise argparse.ArgumentTypeError(f"{text!r} is not track numbers, as 1,3")
    return tuple(int(part) for part in parts)


def _target_list(text: str) -> tuple[str, ...] | None:
    """"auto" -> None; "vn1,vn1,va,other" -> the instruments in the order written."""
    if text.strip().lower() == "auto":
        return None
    names = [part.strip().lower() for part in text.split(",")]
    unknown = [name for name in names if name not in INSTRUMENTS]
    if unknown:
        raise argparse.ArgumentTypeError(f"{unknown[0]!r} is not an instrument ({', '.join(INSTRUMENTS)}) or auto")
    if names.count("other") > 1:
        raise argparse.ArgumentTypeError("only one target may be other")
    return tuple(names)


def _pairs(text: str, what: str) -> list[tuple[str, str]]:
    pairs = [part.partition("=")[::2] for part in text.split(",")]
    if not all(left.strip() and right.strip() for left, right in pairs):
        raise argparse.ArgumentTypeError(f"{text!r} is not {what}")
    return [(left.strip(), right.strip()) for left, right in pairs]


def _pins(text: str) -> dict[int, str]:
    """"1=va,2=other" -> {1: "va", 2: "other"}."""
    pinned = {}
    for number, instrument in _pairs(text, "track=instrument pairs, as 1=va,2=other"):
        if not number.isascii() or not number.isdecimal() or instrument.lower() not in INSTRUMENTS:
            raise argparse.ArgumentTypeError(f"{number}={instrument} is not a track number and an instrument "
                                             f"({', '.join(INSTRUMENTS)})")
        pinned[int(number)] = instrument.lower()
    return pinned


def _from_one(word: str) -> bool:
    """Whether a word is a whole number from 1 up: a target's place in --targets, a divisi."""
    return word.isascii() and word.isdecimal() and int(word) >= 1


def _target_divisi(text: str) -> dict[int, int]:
    """"1=2,3=1" -> {1: 2, 3: 1}: targets' own divisi, by their places in --targets."""
    found = {}
    for number, value in _pairs(text, "target=divisi pairs, as 1=2,3=1"):
        if not _from_one(number) or not _from_one(value):
            raise argparse.ArgumentTypeError(f"{number}={value} is not the place of a target in --targets (from 1) "
                                             f"and a divisi of 1 or more")
        found[int(number)] = int(value)
    return found


def _switches(text: str) -> dict[int, bool]:
    """"1=off,2=on" -> {1: False, 2: True}: targets' own doubling main or sub, by their places in --targets."""
    found = {}
    for number, value in _pairs(text, "target=on|off pairs, as 1=off,2=on"):
        if not _from_one(number) or value.lower() not in ("on", "off"):
            raise argparse.ArgumentTypeError(f"{number}={value} is not the place of a target in --targets (from 1) "
                                             f"and on or off")
        found[int(number)] = value.lower() == "on"
    return found


def _from_zero(text: str) -> int:
    """A whole number from 0 up: --auto-track-extend-to (no upper limit)."""
    if not (text.isascii() and text.isdecimal()):
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number from 0 up")
    return int(text)


def _divisi_to(text: str) -> int:
    """A whole number from 0 to the largest divisi auto-arrange may raise a track to: --auto-divisi-extend-to."""
    if not (text.isascii() and text.isdecimal()) or int(text) > MOST_DIVISI:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number from 0 to {MOST_DIVISI}")
    return int(text)


def _ranges(text: str) -> dict[str, tuple[int, int]]:
    """"vn1=G3-E7,va=48-88" -> {"vn1": (55, 100), "va": (48, 88)}."""
    found = {}
    for instrument, span in _pairs(text, "instrument=lowest-highest pairs, as vn1=G3-E7"):
        match = re.fullmatch(f"({_PITCH})-({_PITCH})", span)
        if instrument.lower() not in STRINGS or not match:
            raise argparse.ArgumentTypeError(f"{instrument}={span} is not a range of one of {', '.join(STRINGS)}, "
                                             f"as vn1=G3-E7 or va=48-88")
        low, high = (pitch_number(word) for word in match.groups())
        if low > high:
            raise argparse.ArgumentTypeError(f"{instrument}={span}: the lowest note comes first")
        found[instrument.lower()] = (low, high)
    return found


@dataclass(frozen=True)
class _Options:
    """What `render` was asked, with the values read."""

    targets: tuple[str, ...] | None  # None: auto
    safe: bool | None  # auto-arrange's settings (None: not given; only with automatic targets)
    divisi_to: int | None
    tracks_to: int | None
    divisi: int
    doubling: bool
    target_divisi: dict[int, int]  # a target's own settings, by its place in `targets` (from 1)
    doubling_main: dict[int, bool]
    doubling_sub: dict[int, bool]
    pedal: bool
    use: tuple[int, ...] | None
    skip: tuple[int, ...]
    inst: dict[int, str]
    keep_all: tuple[int, ...]
    ranges: dict[str, tuple[int, int]]
    out: Path | None
    out_dir: Path | None
    incremental: bool
    json: bool
    engine: str  # the engine asked for (a name of ENGINES)

    @classmethod
    def read(cls, args: argparse.Namespace) -> "_Options":
        return cls(args.targets, args.safe, args.auto_divisi_extend_to, args.auto_track_extend_to,
                   max(1, args.divisi), args.doubling, args.target_divisi or {}, args.doubling_main or {},
                   args.doubling_sub or {}, args.pedal, args.use, args.skip or (),
                   args.inst or {}, args.keep_all or (), args.range or {}, args.out, args.out_dir,
                   args.incremental, args.json, args.engine or DEFAULT_ENGINE)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="strings-separator",
        description="Separates the notes of a MIDI sketch, lumped together in a few tracks, into string parts.",
    )
    parser.add_argument("--version", action="version", version=f"strings-separator {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command")

    serving = commands.add_parser("serve", help="the page: open it in the browser and work there")
    serving.add_argument("file", nargs="?", help="a MIDI file the page opens at once")
    serving.add_argument("--port", type=int, default=None,
                         help=f"the port to listen on (the first free one from {DEFAULT_PORT}); a bare number after the file means the same")
    serving.add_argument("--no-open", action="store_true", help="do not open the browser")
    _engine_option(serving, "the engine a piece opens with on the page when none is kept for it (the page offers "
                            "the rules and the model to choose from, and deal too when it is named here)")

    listing = commands.add_parser("list", help="the tracks of a file, with their numbers")
    listing.add_argument("file")
    listing.add_argument("--json", action="store_true", help="one line of JSON")

    rendering = commands.add_parser(
        "render", help="separate the notes of files and write the results",
        description="Separates the notes of the tracks that are in use onto target tracks and writes "
                    "<name>_sep.mid beside the file (the file itself is never written over). Track numbers are "
                    "those `list` shows. The exit code is 0 when every file was done, 1 when some failed, 2 for a "
                    "wrong usage.")
    rendering.add_argument("files", nargs="+", metavar="file",
                           help="MIDI files; * ? [ are expanded here, leaving out the results of this program")
    rendering.add_argument("--targets", type=_target_list, default=None, metavar="auto|vn1,vn2,va,...",
                           help=f"the tracks to make, in order ({', '.join(INSTRUMENTS)}); auto (the default) chooses them")
    rendering.add_argument("--safe", action="store_true", default=None,
                           help="with automatic targets: when the engine would still put notes on Other, after the two "
                                "extends below, the file fails and nothing is written (the reason is said)")
    rendering.add_argument("--auto-divisi-extend-to", type=_divisi_to, default=None, metavar="N",
                           help=f"with automatic targets: while notes go to Other for lack of a seat, the divisi of a "
                                f"track that can take them is raised, up to N (0 to {MOST_DIVISI}; 0, the default: off), "
                                f"written as the track's own")
    rendering.add_argument("--auto-track-extend-to", type=_from_zero, default=None, metavar="N",
                           help="with automatic targets: while notes go to Other, a track of an instrument that can take "
                                "them is added, until there are N tracks (0, the default: off); a track is kept only "
                                "when it takes a note")
    rendering.add_argument("--divisi", type=int, default=1, metavar="N", help="voices a target may play at once (1)")
    rendering.add_argument("--doubling", action="store_true",
                           help="a target that rests may play a whole phrase of another target along with it, at the same pitch "
                                "(the notes go on both)")
    rendering.add_argument("--target-divisi", type=_target_divisi, metavar="1=2,3=1",
                           help="a target's own divisi, by its place in --targets (the others take --divisi)")
    rendering.add_argument("--doubling-main", type=_switches, metavar="1=off,2=on",
                           help="whether a target's notes may be doubled onto other targets, by its place in --targets "
                                "(the others follow --doubling)")
    rendering.add_argument("--doubling-sub", type=_switches, metavar="1=off,2=on",
                           help="whether other targets' notes may be doubled onto a target, by its place in --targets "
                                "(the others follow --doubling)")
    rendering.add_argument("--pedal", action="store_true", help="a note sounds on under the sustain pedal (for the computation only)")
    chosen = rendering.add_mutually_exclusive_group()
    chosen.add_argument("--use", type=_numbers, metavar="1,3", help="use only these source tracks")
    chosen.add_argument("--skip", type=_numbers, metavar="2", help="do not use these source tracks")
    rendering.add_argument("--inst", type=_pins, metavar="1=vn1,2=other", help="pin source tracks to an instrument")
    rendering.add_argument("--keep-all", type=_numbers, metavar="2",
                           help="do not sift out the notes that are no music (key switches) of these tracks")
    rendering.add_argument("--range", type=_ranges, metavar="vn1=G3-E7,va=48-88", help="the range of an instrument")
    where = rendering.add_mutually_exclusive_group()
    where.add_argument("-o", "--out", type=Path, metavar="out.mid", help="the file to write (one source file only)")
    where.add_argument("--out-dir", type=Path, metavar="DIR", help="the folder to write into (made when it is not there)")
    rendering.add_argument("--incremental", action="store_true", help="number the results, keeping every earlier one")
    rendering.add_argument("--json", action="store_true", help="one line of JSON for each file")
    _engine_option(rendering, "the engine that renders and auto-arranges")
    return parser


def _engine_option(command: argparse.ArgumentParser, what: str) -> None:
    command.add_argument("--engine", choices=ENGINES, default=None,
                         help=f"{what}: model (the trained model's; the rules when it cannot be used, which is said), "
                              f"rules, or deal (to compare with); {DEFAULT_ENGINE} when not given")


def _utf8_output() -> None:
    """A Korean file name through a pipe: without this a Windows Python writes it in the code page."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


# ---------------------------------------------------------------------------------------------
# One file

def _open(file: str) -> tuple[Path, bytes, Document]:
    path = Path(file)
    try:
        data = read_midi_file(path)
    except UnsupportedMidi as error:  # (no file, or one too large)
        raise _Refused(str(error)) from error
    except OSError as error:
        raise _Refused(f"cannot be read ({error.strerror or error})") from error
    try:
        doc = parse_midi(data)
    except UnsupportedMidi as error:
        raise _Refused(str(error)) from error
    if not doc.tracks:
        raise _Refused("no track of this MIDI file has notes")
    return path, data, doc


def _with_options(doc: Document, state: ProjectState, options: _Options) -> ProjectState:
    """The state the file opened with, with the options on it; a track number the file does not have is
    this file's failure. A track --inst or --keep-all names is in use or not as it would open with that
    instrument or sifting; --use and --skip say the last word."""
    tracks = {track.number: track for track in doc.tracks}
    asked = [*(options.use or ()), *options.skip, *options.inst, *options.keep_all]
    missing = sorted(set(asked) - set(tracks))
    if missing:
        raise _Refused(f"there is no track {missing[0]}: the file's tracks with notes are 1 to {len(doc.tracks)} "
                       f"(strings-separator list shows them)")
    sources = dict(state.sources)
    for number, track in tracks.items():
        source = sources[track.id]
        if number in options.inst:  # the instrument is the option's, not read from the name
            source = replace(source, instrument=options.inst[number], named=False)
        if number in options.keep_all:
            source = replace(source, sift=False)
        if number in options.inst or number in options.keep_all:
            source = replace(source, use=opens_in_use(doc, track, source.instrument, source.sift))
        if options.use is not None:
            source = replace(source, use=number in options.use)
        if number in options.skip:
            source = replace(source, use=False)
        sources[track.id] = source
    return replace(state, sources=sources, divisi=options.divisi, doubling=options.doubling, pedal=options.pedal,
                   ranges={**state.ranges, **options.ranges})


def _unsafe(refused: NoSafeEnsemble) -> str:
    """Why --safe refused a file, in the order of the page's sentence: the notes that would still go to
    Other, by reason, each only when there are such notes; how many of them no instrument can take;
    that the steps of the extends stopped at their most, when they did, or else that larger numbers may
    seat more, when they would let a further step be tried; and the divisi that would seat the notes that
    lack a seat, when it is known."""
    overflow = refused.overflow
    reasons = [f"{count} {words}" for count, words in ((overflow.short, "for lack of a seat"),
                                                       (overflow.out_of_range, "out of range for every track chosen"),
                                                       (overflow.pinned, "that cannot go on the instrument they are fixed to"))
               if count]
    said = f"safe: not written, since notes would still go to Other: {', '.join(reasons)}."
    if refused.hopeless:
        said += f" No instrument can take {refused.hopeless} of them, so no setting seats those."
    if refused.stopped:
        said += f" Auto-arrange stopped after {refused.stopped} tries at raising a divisi or adding a track."
    elif refused.more:
        said += " Larger numbers in --auto-divisi-extend-to or --auto-track-extend-to may seat more of them."
    if overflow.divisi_hint is not None:
        said += f" A divisi of {overflow.divisi_hint} would seat every note that lacks a seat."
    return said


def _targets_of(doc: Document, state: ProjectState, options: _Options) -> tuple[TargetState, ...]:
    if options.targets is None:
        try:
            return auto_targets(doc, state, engine=options.engine, safe=bool(options.safe),
                                divisi_to=options.divisi_to or 0, tracks_to=options.tracks_to or 0)
        except NoSafeEnsemble as refused:
            raise _Refused(_unsafe(refused), engine=refused.engine) from refused
    return tuple(TargetState(f"t{place}", instrument, divisi=options.target_divisi.get(place),
                             doubling_main=options.doubling_main.get(place), doubling_sub=options.doubling_sub.get(place))
                 for place, instrument in enumerate(options.targets, 1))


def _destination(source: Path, options: _Options) -> Path:
    """Where the result goes; the source is never it."""
    if options.out:
        folder, name = options.out.parent, options.out.name
    else:
        folder, name = options.out_dir or source.parent, default_name(source.name)
    try:
        return folder / resolve(folder, name, options.incremental, source).final
    except BadSaveName as error:
        raise _Refused(str(error)) from error


def _save(target: Path, data: bytes) -> None:
    """Written beside the target and put in its place whole, as the page saves: a write that fails half-way
    (a disk that fills up) leaves the file that was there, and nothing beside it."""
    def refused(error: OSError) -> _Refused:
        return _Refused(f"{target} cannot be written ({error.strerror or error}); is it open in another program?")

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:  # (a folder that is a file: nothing was written, nothing is to be removed)
        raise refused(error) from error
    part = target.with_name(target.name + ".part")
    try:
        part.write_bytes(data)
        os.replace(part, target)
    except OSError as error:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass  # (what cannot be removed is no reason to say less than why the write failed)
        raise refused(error) from error


@dataclass(frozen=True)
class _Done:
    """What was made of one file."""

    file: str
    out: Path
    targets: tuple[TargetState, ...]
    notes: int
    overflow: Overflow
    engine: str


def _a_result(file: str) -> bool:
    """Whether a file is a result of this program (one a pattern finds is left out, not rendered)."""
    try:
        return any(track.made_here for track in _open(file)[2].tracks)
    except _Refused:
        return False


def _of_this_run(target: Path, run: list[tuple[str, bool]]) -> bool:
    """Whether a file is one this run renders: a file named, or one a pattern found that is no result of
    this program. `run`: every file of the run, with whether a pattern found it."""
    return any(same_file(target, Path(file)) and not (by_pattern and _a_result(file)) for file, by_pattern in run)


def _render_file(file: str, options: _Options, by_pattern: bool, written: list[Path],
                 run: list[tuple[str, bool]]) -> _Done:
    """Renders one file; `by_pattern`: a pattern found it; `written`: the results of this run so far;
    `run`: every file of the run, with whether a pattern found it (none of them is written over)."""
    path, data, doc = _open(file)
    if by_pattern and any(track.made_here for track in doc.tracks):
        raise _LeftOut("left out: it is a result of this program (name it alone to render it again)")
    state = _with_options(doc, default_state(doc), options)
    if not playing(doc, state):
        raise _Refused("nothing to compute: no note of the tracks in use is left to separate "
                       "(strings-separator list shows which tracks are used)")
    target = _destination(path, options)
    if any(same_file(target, earlier) for earlier in written):
        raise _Refused(f"{target} is the result of an earlier file of this run and is not written over "
                       f"(with --incremental each file's result gets a number of its own)")
    if _of_this_run(target, run):
        raise _Refused(f"{target} is a file of this run and is not written over "
                       f"(with --incremental the result gets a number of its own)")
    state = replace(state, targets=_targets_of(doc, state, options))
    found = separate(doc, state, engine=options.engine)
    state = replace(state, targets=found.targets, placement=found.placement)
    _save(target, write_midi(data, doc, state))
    return _Done(path.name, target, found.targets, len(found.placement), found.overflow, found.engine)


# ---------------------------------------------------------------------------------------------
# What is said

def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def _result_line(done: _Done) -> str:
    names = ", ".join(TRACK_NAMES[target.instrument] for target in done.targets)
    line = f"{done.file} -> {done.out}: {_plural(done.notes, 'note')} in {_plural(len(done.targets), 'track')} ({names})"
    lost = done.overflow
    to_other = lost.short + lost.out_of_range + lost.pinned
    if to_other:
        line += (f"; {to_other} to Other ({lost.short} short of {_plural(lost.missing, 'instrument')}, "
                 f"{lost.out_of_range} out of range, {lost.pinned} pinned)")
    if lost.short and lost.divisi_hint is not None:
        line += f"; a divisi of {lost.divisi_hint} would seat every note that lacks a seat"
    return line


def _result_json(done: _Done) -> dict:
    return {"file": done.file, "ok": True, "out": str(done.out),
            "targets": [target.instrument for target in done.targets], "notes": done.notes,
            "overflow": overflow_to_json(done.overflow), "engine": done.engine}


def _model_said(problem: ModelProblem) -> str:
    """The line that says the trained model cannot be used, why, and that the rules render instead."""
    file = model.program_file()
    why = {ModelProblem.MISSING: f"{file} is not there",
           ModelProblem.BROKEN: f"{file} cannot be read as a model the program can use",
           ModelProblem.VERSION: f"{file} was made for another version of the program",
           ModelProblem.RUNTIME: "ONNX Runtime could not run it"}[problem]
    return f"strings-separator: the trained model cannot be used ({why}), so the rules engine renders instead"


def _say_refusal(word: str, refused: _Refused, as_json: bool) -> None:
    print(f"strings-separator: {word}: {refused}", file=sys.stderr)
    if as_json:
        print(json.dumps({"file": Path(word).name, "ok": False, "error": str(refused)}, ensure_ascii=False))


# ---------------------------------------------------------------------------------------------
# The commands

def _expand(words: list[str]) -> list[tuple[str, str | None, bool]]:
    """Each word with the file it names and whether a pattern found it; a pattern gives the files that
    match it, in order, and a pattern that matches nothing gives None (a failure). The folder of a
    pattern is taken as it is written when there is such a folder ("songs [v2]/*.mid")."""
    found = []
    for word in words:
        if Path(word).exists() or not re.search(r"[*?\[]", word):
            found.append((word, word, False))
            continue
        folder, name = os.path.split(word)
        pattern = os.path.join(glob.escape(folder), name) if folder and Path(folder).is_dir() else word
        matches = sorted(glob.glob(pattern))
        found += [(word, match, True) for match in matches] if matches else [(word, None, True)]
    return found


def _check_own_settings(parser: argparse.ArgumentParser, options: _Options) -> None:
    """A target's own setting names a target that --targets writes, and one that is not other; the
    settings of auto-arrange are given only with automatic targets: else a usage error (argparse ends
    with 2)."""
    arranging = {"--safe": options.safe, "--auto-divisi-extend-to": options.divisi_to,
                 "--auto-track-extend-to": options.tracks_to}
    for name, value in arranging.items():
        if value is not None and options.targets is not None:
            parser.error(f"{name} is a setting of auto-arrange: leave --targets out or write --targets auto")
    given = {"--target-divisi": options.target_divisi, "--doubling-main": options.doubling_main,
             "--doubling-sub": options.doubling_sub}
    for name, values in given.items():
        if not values:
            continue
        if options.targets is None:
            parser.error(f"{name} names targets by their places in --targets: write the targets there (not auto)")
        for place in values:
            if place > len(options.targets):
                parser.error(f"{name}: there is no target {place}, --targets writes {len(options.targets)}")
            if options.targets[place - 1] == "other":
                parser.error(f"{name}: target {place} is other, which has no settings of its own")


def _render(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    options = _Options.read(args)
    _check_own_settings(parser, options)
    files = _expand(args.files)
    if options.out and len(files) > 1:
        parser.error("-o names one file: with several files use --out-dir")
    problem = model_problem(options.engine)
    if problem is not None:
        print(_model_said(problem), file=sys.stderr)
    failed = False
    written: list[Path] = []
    run = [(file, by_pattern) for _, file, by_pattern in files if file is not None]
    for word, file, by_pattern in files:
        try:
            if file is None:
                raise _Refused("no file matches this")
            done = _render_file(file, options, by_pattern, written, run)
        except _LeftOut as left_out:
            print(f"strings-separator: {file}: {left_out}", file=sys.stderr)
        except _Refused as refused:
            failed = True
            if problem is None and (problem := model_problem(options.engine, refused.engine)) is not None:
                print(_model_said(problem), file=sys.stderr)  # (--safe refused a file the model failed in)
            _say_refusal(word if file is None else file, refused, options.json)
        else:
            written.append(done.out)
            if problem is None and (problem := model_problem(options.engine, done.engine)) is not None:
                print(_model_said(problem), file=sys.stderr)  # (the model failed while it scored this file)
            print(json.dumps(_result_json(done), ensure_ascii=False) if options.json else _result_line(done))
    return 1 if failed else 0


def _width(text: str) -> int:
    """The columns a text takes in a console: a wide or full-width character (Korean, Chinese,
    Japanese) takes two."""
    return sum(2 if unicodedata.east_asian_width(character) in ("W", "F") else 1 for character in text)


def _padded(text: str, width: int, right: bool) -> str:
    """The text filled with spaces to `width` columns, on the left when it goes to the right."""
    space = " " * (width - _width(text))
    return space + text if right else text + space


def _why_not(track: Track, source: SourceState) -> str:
    if source.removed:
        return "no: result of an earlier save"
    if track.channels == (_DRUM_CHANNEL,):
        return "no: drums"
    return "no: no music"


def _list(args: argparse.Namespace) -> int:
    try:
        path, _, doc = _open(args.file)
    except _Refused as refused:
        _say_refusal(args.file, refused, False)
        return 1
    state = default_state(doc)
    off = aside(doc, state)
    seconds = float(doc.tempo.seconds(doc.length))
    rows = []
    for track in doc.tracks:
        source = state.sources[track.id]
        music = [note.pitch for place, note in enumerate(track.notes) if place not in off[track.id]]
        rows.append({"number": track.number, "id": track.id, "name": track.name, "instrument": source.instrument,
                     "named": source.named, "notes": len(music), "aside": len(off[track.id]),
                     "lowest": min(music, default=None), "highest": max(music, default=None),
                     "use": source.use and not source.removed, "removed": source.removed,
                     "madeHere": track.made_here, "pedal": bool(track.cc.get(_PEDAL)),
                     "why": "yes" if source.use and not source.removed else _why_not(track, source)})
    if args.json:
        print(json.dumps({"file": path.name, "ppq": doc.ppq, "seconds": seconds, "bpm": doc.tempo.bpm,
                          "tracks": [{key: row[key] for key in row if key != "why"} for row in rows]},
                         ensure_ascii=False))
        return 0
    tenths = round(seconds * 10)  # rounded before it is split: 59.96 s is 1:00.0, not 0:60.0
    print(f"{path.name}: {_plural(len(doc.tracks), 'track')} with notes, {tenths // 600}:{tenths % 600 / 10:04.1f}, "
          f"{doc.tempo.bpm:g} bpm")
    table = [("#", "name", "instrument", "notes", "range", "use", "")]
    for row in rows:
        notes = f"{row['notes']} +{row['aside']}" if row["aside"] else str(row["notes"])
        span = f"{pitch_name(row['lowest'])}-{pitch_name(row['highest'])}" if row["notes"] else "-"
        table.append((str(row["number"]), row["name"] or "(no name)", row["instrument"], notes, span, row["why"],
                      "pedal" if row["pedal"] else ""))
    widths = [max(_width(line[column]) for line in table) for column in range(len(table[0]))]
    for line in table:
        print(" ".join(_padded(cell, width, column in (0, 3))
                       for column, (cell, width) in enumerate(zip(line, widths))).rstrip())
    return 0


def _kill_script() -> str:
    """The launcher that ends the running servers on this system, as it is started from the program's folder."""
    return "kill.bat" if sys.platform == "win32" else "./kill.sh"


def _serve(args: argparse.Namespace) -> int:
    if args.port is not None and not 1 <= args.port <= 65535:
        print(f"strings-separator: --port {args.port}: a port is a number between 1 and 65535 (the usual one is {DEFAULT_PORT})",
              file=sys.stderr)
        return 2
    opened = None
    if args.file:
        try:
            opened = _open(args.file)[0]  # read once here, so that a file that is none is said now
        except _Refused as refused:
            _say_refusal(args.file, refused, False)
            return 2
    engine = args.engine or DEFAULT_ENGINE
    try:
        server = make_server(args.port, opened, engine=engine)
    except OSError as error:
        why = f"port {args.port} cannot be used ({error.strerror or error}); is another strings-separator running? --port takes another" \
            if args.port is not None else f"{error}; close one of the running servers ({_kill_script()} ends them)"
        print(f"strings-separator: {why}", file=sys.stderr)
        return 2
    port = server.server_address[1]
    print(f"Strings Separator: http://127.0.0.1:{port}/   (Ctrl+C ends it)", flush=True)
    if args.port is None and port != DEFAULT_PORT:
        print(f"Port {DEFAULT_PORT} was taken, so port {port} is used.", flush=True)
    problem = model_problem(engine)
    if problem is not None:
        print(_model_said(problem), file=sys.stderr, flush=True)
    if args.engine is not None or problem is not None:  # (what --engine changed: a piece's first engine on the page)
        print(f"A piece opens on the page with the {'rules' if problem else engine} engine when no engine is kept for it.",
              flush=True)
    if not args.no_open:
        webbrowser.open(f"http://127.0.0.1:{port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    """Runs the command line; returns the exit code (a wrong usage ends with 2, as argparse does)."""
    _utf8_output()
    parser = _parser()
    args = parser.parse_args(shorthand(sys.argv[1:] if argv is None else argv))
    if args.command == "serve":
        return _serve(args)
    if args.command == "list":
        return _list(args)
    if args.command == "render":
        return _render(parser, args)
    # Nothing was asked for: say what can be asked.
    parser.print_help()
    return 0
