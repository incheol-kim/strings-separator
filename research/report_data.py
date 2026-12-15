"""What the training data holds: the numbers the engine stages design from, counted on the parts files.

    uv run python report_data.py

Every file of the index (data/parts/index.json) is read with the instruments of its parts, and counted: the works
and notes of each formation; how many notes sound together in the one-track sketch; the notes that begin over
another note of their own part or instrument (what divisi 1 cannot place); unisons, and the cello and the bass an
octave apart; the pitches of each instrument against its ranges; the steps within a part (intervals and rests);
and how often neighbouring instruments cross. The counts are given for each set of the split (splits.json) and for
MusicNet, a set for each of its corpora and for both together.

No sketch is made: the one-track sketch's notes are worked out here as the program's `sketch.merge` makes them
(`keyboard`), from the parts files. The report goes to runs/report/data.md (UTF-8, `\n`) and the progress to
stderr; the report holds no clock time, so the same data gives the same bytes.
"""

import argparse
import itertools
import sys
import time
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field, fields
from fractions import Fraction
from pathlib import Path
from typing import Callable, Iterable, Iterator, Mapping, Sequence

from lab.corpus import CORPORA, MUSICNET, Incomplete, Work, formation_of, load, read_index
from lab.splits import check_fit, read_split
from strings_separator.instruments import DEFAULT_RANGES, STRINGS, pitch_name
from strings_separator.midi_io import Document
from strings_separator.tempo import TempoMap

HERE = Path(__file__).resolve().parent
PARTS = HERE / "data" / "parts"
SPLITS = HERE / "splits.json"
OUT = HERE / "runs" / "report" / "data.md"

SETS = ("all", "train", "val", "test", "held", MUSICNET)  # all: every work of the quartets and the orchestra
PERCENTILES = (1, 5, 25, 50, 75, 95, 99)
# The ranges the engine will score as comfortable (MuseScore's amateur ranges; the default ranges are its
# professional ones), sounding MIDI numbers, both ends included.
COMFORTABLE = {"vn1": (55, 88), "vn2": (55, 88), "va": (48, 79), "vc": (36, 67), "cb": (28, 62)}
NEIGHBOURS = (("vn1", "vn2"), ("vn2", "va"), ("va", "vc"), ("vc", "cb"))  # (upper, lower)
# The ranges of an interval in semitones: (the highest it holds, its name); anything above is "13+".
INTERVALS = ((0, "0"), (1, "1"), (2, "2"), (4, "3-4"), (7, "5-7"), (12, "8-12"))
INTERVAL_NAMES = (*(name for _, name in INTERVALS), "13+")
REST_NAMES = ("0", "<=0.1", "0.1-0.4", "0.4-0.8", "0.8-2", ">=2")
MOST_SOUNDING = 6  # table 2's last column: six notes or more

Played = tuple[int, int, int]  # a note as (tick it begins, tick it ends, pitch)


# --- what one keyboard plays --------------------------------------------------------------------------------------


def keyboard(notes: Iterable[Played]) -> list[Played]:
    """The notes as one keyboard plays them, which is how `sketch.merge` makes the one-track sketch: of one pitch
    begun at one tick one note (the later end), and a key struck again ends the note it was sounding then. In
    the order of their starts, then pitches."""
    ends: dict[tuple[int, int], int] = {}
    for tick, end, pitch in notes:
        ends[(tick, pitch)] = max(end, ends.get((tick, pitch), end))
    played: list[Played] = []
    last: dict[int, int] = {}  # pitch -> where its latest note is in `played`
    for tick, pitch in sorted(ends):
        before = last.get(pitch)
        if before is not None and played[before][1] > tick:
            played[before] = (played[before][0], tick, pitch)
        last[pitch] = len(played)
        played.append((tick, ends[(tick, pitch)], pitch))
    return played


def _sweep(onsets: Sequence[int], notes: Sequence[Played]) -> Iterator[tuple[list[Played], int]]:
    """At each of `onsets` (in order): the notes that sound then, those still held and then those that begin
    (a note of no length too), and how many begin."""
    waiting = sorted(notes)
    at, held = 0, []
    for tick in onsets:
        held = [note for note in held if note[1] > tick]
        beginning = []
        while at < len(waiting) and waiting[at][0] <= tick:
            note = waiting[at]
            at += 1
            if note[0] == tick:
                beginning.append(note)
            elif note[1] > tick:  # begun between two onsets: only when `onsets` does not hold every start
                held.append(note)
        yield held + beginning, len(beginning)
        held += beginning


def _onsets(notes: Iterable[Played]) -> list[int]:
    return sorted({tick for tick, _, _ in notes})


def sounding(notes: Sequence[Played]) -> Counter:
    """At every tick at which a note begins: how many notes sound then, those that begin and those still held.
    {number of notes: onsets}."""
    return Counter(len(now) for now, _ in _sweep(_onsets(notes), notes))


def overlapping(notes: Sequence[Played]) -> int:
    """The notes that begin while another note sounds or begins with them: both notes of a double stop, the
    note under a held one."""
    return sum(beginning for now, beginning in _sweep(_onsets(notes), notes) if len(now) > 1)


def unisons(parts: Mapping[str, tuple[str, Sequence[Played]]]) -> tuple[Counter, int]:
    """The notes of the one-track sketch of `parts` ({track: (instrument, notes)}; a pitch begun at one tick by
    several parts is one note), and of those that two parts or more play: how many ("any"), how many two
    instruments or more play ("instruments": a note is right on either of them), and how many each pair of
    instruments plays, in the standard order, a pair of one instrument (("vc", "vc")) when two of its parts play
    the note. A note counts once for each pair."""
    players: dict[tuple[int, int], list[str]] = defaultdict(list)
    for track in sorted(parts):
        instrument, notes = parts[track]
        for tick, _, pitch in keyboard(notes):
            players[(tick, pitch)].append(instrument)
    pairs: Counter = Counter()
    for instruments in players.values():
        if len(instruments) < 2:
            continue
        pairs["any"] += 1
        present = Counter(instruments)
        if len(present) > 1:
            pairs["instruments"] += 1
        for one, other in itertools.combinations_with_replacement([name for name in STRINGS if name in present], 2):
            if one != other or present[one] > 1:
                pairs[(one, other)] += 1
    return pairs, len(players)


def octaves(cello: Iterable[Played], bass: Iterable[Played]) -> int:
    """The notes of the bass (one at each pitch and tick) that begin with a cello note exactly an octave above."""
    above = {(tick, pitch) for tick, _, pitch in cello}
    return sum(1 for tick, _, pitch in keyboard(bass) if (tick, pitch + 12) in above)


# --- pitches ------------------------------------------------------------------------------------------------------


def percentile(pitches: Mapping[int, int], q: int) -> int:
    """The lowest pitch that `q` percent of the notes ({pitch: notes}) reach or stay under: numpy's
    "inverted_cdf", as convert_scores.py --check takes it."""
    total, reached = sum(pitches.values()), 0
    for pitch in sorted(pitches):
        reached += pitches[pitch]
        if reached * 100 >= q * total:
            return pitch
    raise ValueError("no notes")


def outside(pitches: Mapping[int, int], bounds: tuple[int, int]) -> int:
    """The notes below the lowest or above the highest of `bounds`."""
    low, high = bounds
    return sum(notes for pitch, notes in pitches.items() if pitch < low or pitch > high)


# --- the steps of a part ------------------------------------------------------------------------------------------


def exact_seconds(tempo: TempoMap) -> Callable[[int], Fraction]:
    """Seconds from the start at a tick, exactly (a tempo is whole microseconds a quarter note), so that a rest
    on the edge of two ranges always goes to the same one."""
    ticks = [tick for tick, _ in tempo.changes]
    speeds = [microseconds for _, microseconds in tempo.changes]
    starts = [0]  # microseconds times ticks a quarter, at each change
    for (tick, microseconds), (following, _) in zip(tempo.changes, tempo.changes[1:]):
        starts.append(starts[-1] + (following - tick) * microseconds)
    unit = 10 ** 6 * tempo.ppq

    def seconds(tick: int) -> Fraction:
        at = bisect_right(ticks, tick) - 1
        return Fraction(starts[at] + (tick - ticks[at]) * speeds[at], unit)

    return seconds


def interval_range(semitones: int) -> str:
    for highest, name in INTERVALS:
        if semitones <= highest:
            return name
    return INTERVAL_NAMES[-1]


def rest_range(seconds: Fraction) -> str:
    """0; over 0 up to 0.1; over 0.1 up to 0.4; over 0.4 up to 0.8; over 0.8 and under 2; 2 or more."""
    for name, highest in (("0", 0), ("<=0.1", Fraction(1, 10)), ("0.1-0.4", Fraction(2, 5)),
                          ("0.4-0.8", Fraction(4, 5))):
        if seconds <= highest:
            return name
    return "0.8-2" if seconds < 2 else ">=2"


def steps(notes: Sequence[Played], seconds: Callable[[int], Fraction]) -> tuple[Counter, Counter]:
    """A part walked from onset to onset, the highest note of each: the intervals to the next onset's note
    ({range: steps}) and the rests between a note's end and the next onset in seconds, 0 when they touch or
    overlap ({range: steps})."""
    highest: dict[int, Played] = {}
    for note in notes:
        if note[0] not in highest or note[2] > highest[note[0]][2]:
            highest[note[0]] = note
    line = [highest[tick] for tick in sorted(highest)]
    intervals, rests = Counter(), Counter()
    for (_, end, pitch), (tick, _, following) in zip(line, line[1:]):
        intervals[interval_range(abs(following - pitch))] += 1
        rests[rest_range(seconds(tick) - seconds(end) if tick > end else Fraction(0))] += 1
    return intervals, rests


# --- neighbours that cross ----------------------------------------------------------------------------------------


def crossings(onsets: Sequence[int], upper: Sequence[Played], lower: Sequence[Played]) -> tuple[int, int]:
    """Of `onsets`, how many have both instruments sounding, and at how many of those the upper instrument's
    lowest sounding note is below the lower one's highest (a unison is no crossing)."""
    together = crossed = 0
    for (high, _), (low, _) in zip(_sweep(onsets, upper), _sweep(onsets, lower)):
        if high and low:
            together += 1
            crossed += min(pitch for _, _, pitch in high) < max(pitch for _, _, pitch in low)
    return together, crossed


# --- a work, and the sums of a set --------------------------------------------------------------------------------


@dataclass
class Tally:
    """What is counted of a work; tallies add up (`+=`) into a set's."""

    notes: Counter = field(default_factory=Counter)  # instrument -> notes of its parts, as written
    sketch: int = 0  # notes of the one-track sketch
    sounding: Counter = field(default_factory=Counter)  # notes sounding -> onsets of the sketch
    in_part: Counter = field(default_factory=Counter)  # instrument -> its notes taken part by part (`keyboard`)
    over_in_part: Counter = field(default_factory=Counter)  # ...of those, begun over another of their part
    in_instrument: Counter = field(default_factory=Counter)  # instrument -> its notes, its parts as one keyboard
    over_in_instrument: Counter = field(default_factory=Counter)  # ...of those, begun over another of them
    unisons: Counter = field(default_factory=Counter)  # "any" and pairs of instruments -> notes of the sketch
    octaves: int = 0  # notes of the bass begun with a cello note an octave above
    pitches: defaultdict = field(default_factory=lambda: defaultdict(Counter))  # instrument -> {pitch: notes}
    intervals: Counter = field(default_factory=Counter)  # range -> steps within a part
    rests: Counter = field(default_factory=Counter)  # range -> steps within a part
    together: Counter = field(default_factory=Counter)  # (upper, lower) -> onsets of the sketch both sound at
    crossed: Counter = field(default_factory=Counter)  # ...of those, the onsets at which they cross

    def __iadd__(self, other: "Tally") -> "Tally":
        for each in fields(self):
            mine, theirs = getattr(self, each.name), getattr(other, each.name)
            if isinstance(mine, int):
                setattr(self, each.name, mine + theirs)
            elif isinstance(mine, defaultdict):
                for key, counted in theirs.items():
                    mine[key].update(counted)
            else:
                mine.update(theirs)
        return self


def notes_of(doc: Document, parts: Mapping[str, str]) -> dict[str, tuple[str, list[Played]]]:
    """{track: (instrument, its notes)} of the tracks that are parts; a track that is none is left out."""
    return {track.id: (parts[track.id], [(note.tick, note.tick + note.dur, note.pitch) for note in track.notes])
            for track in doc.tracks if track.id in parts}


def measure(parts: Mapping[str, tuple[str, Sequence[Played]]], seconds: Callable[[int], Fraction]) -> Tally:
    """Everything counted of one work: `parts` is {track: (instrument, notes)}, `seconds` its tempo map's."""
    tally = Tally()
    of_instrument: dict[str, list[Played]] = defaultdict(list)
    for track in sorted(parts):
        instrument, notes = parts[track]
        played = keyboard(notes)
        tally.notes[instrument] += len(notes)
        tally.pitches[instrument].update(pitch for _, _, pitch in notes)
        tally.in_part[instrument] += len(played)
        tally.over_in_part[instrument] += overlapping(played)
        intervals, rests = steps(played, seconds)
        tally.intervals.update(intervals)
        tally.rests.update(rests)
        of_instrument[instrument] += notes
    instruments = {instrument: keyboard(notes) for instrument, notes in sorted(of_instrument.items())}
    for instrument, played in instruments.items():
        tally.in_instrument[instrument] += len(played)
        tally.over_in_instrument[instrument] += overlapping(played)
    sketch = keyboard(note for _, notes in parts.values() for note in notes)
    tally.sketch, tally.sounding = len(sketch), sounding(sketch)
    tally.unisons, _ = unisons(parts)
    if "vc" in instruments and "cb" in instruments:
        tally.octaves = octaves(instruments["vc"], instruments["cb"])
    onsets = _onsets(sketch)
    for upper, lower in NEIGHBOURS:
        if upper in instruments and lower in instruments:
            together, crossed = crossings(onsets, instruments[upper], instruments[lower])
            tally.together[(upper, lower)] += together
            tally.crossed[(upper, lower)] += crossed
    return tally


def _in(of_set: str, work: Work, splits: Mapping[str, str]) -> bool:
    if of_set == "all":
        return work.corpus in CORPORA
    if of_set == MUSICNET:
        return work.corpus == MUSICNET
    return splits.get(work.id) == of_set


def rows_of(works: Sequence[Work], splits: Mapping[str, str]) -> list[tuple[str, str, list[Work]]]:
    """(set, corpus, its files by id) for each set and each of its corpora, and (set, "both", ...) after them when
    the set has two."""
    rows = []
    for of_set in SETS:
        members = sorted((work for work in works if _in(of_set, work, splits)), key=lambda work: work.id)
        corpora = [corpus for corpus in (*CORPORA, MUSICNET) if any(work.corpus == corpus for work in members)]
        rows += [(of_set, corpus, [work for work in members if work.corpus == corpus]) for corpus in corpora]
        if len(corpora) > 1:
            rows.append((of_set, "both", members))
    return rows


def _total(tallies: Iterable[Tally]) -> Tally:
    total = Tally()
    for tally in tallies:
        total += tally
    return total


# --- the report ---------------------------------------------------------------------------------------------------


def _count(number: int) -> str:
    return f"{number:,}"


def _share(part: int, whole: int, places: int = 1) -> str:
    return f"{100 * part / whole:.{places}f}" if whole else "-"


def _table(head: Sequence[str], lines: Iterable[Sequence[str]], text: int = 2) -> list[str]:
    """A markdown table; the first `text` columns are words, the others numbers (set to the right)."""
    rule = "|" + "".join("---|" if place < text else "---:|" for place in range(len(head)))
    return ["| " + " | ".join(head) + " |", rule, *("| " + " | ".join(line) + " |" for line in lines), ""]


HEAD = """# What the training data holds

Made by `uv run python report_data.py` (in research/) from the parts files (data/parts/: index.json and a MIDI
file for each work) and the split (splits.json). No sketch is made: the notes of the one-track sketch are worked
out as the program's `sketch.merge` makes them, as one keyboard plays all the parts: a pitch begun at one tick by
several parts is one note (a unison), and a key struck again ends the note it was sounding.

The sets: `all` is every file of the quartets and the orchestra (train, val, test and held together); `train`,
`val`, `test` and `held` are the split's; `musicnet` is MusicNet's quartet movements, the four recordings flagged
"duplicate" counted, as the score sheet counts them. Each set is given for each of its corpora and, when it has
two, for both together. A work is the files (movements) that share one work name. Shares are percentages to one
decimal place (the unisons to two); "-" where there is nothing to count.
"""


def _formations(rows, tallies: Mapping[str, Tally]) -> list[str]:
    lines = []
    for of_set, corpus, members, _ in rows:
        by_formation: dict[tuple[str, ...], list[Work]] = defaultdict(list)
        for work in members:
            by_formation[formation_of(work.parts.values())].append(work)
        groups = [(" ".join(formation), by_formation[formation])
                  for formation in sorted(by_formation, key=lambda f: [STRINGS.index(name) for name in f])]
        if len(groups) > 1:
            groups.append(("all", members))
        for name, works in groups:
            total = _total(tallies[work.id] for work in works)
            lines.append([of_set, corpus, name, _count(len({work.composer for work in works})),
                          _count(len({work.work for work in works})), _count(len(works)),
                          _count(sum(total.notes.values())), *(_count(total.notes[each]) for each in STRINGS),
                          _count(total.sketch)])
    return ["## 1. Works and notes by formation", "",
            "The notes of each instrument's parts as written, and the notes of the one-track sketch (a unison "
            "once). A formation is the instruments a file has parts for; \"all\" adds up the formations of a row "
            "that has several.", "",
            *_table(("set", "corpus", "formation", "composers", "works", "files", "notes", *STRINGS, "sketch notes"),
                    lines, 3)]


def _sounding(rows) -> list[str]:
    lines = []
    for of_set, corpus, _, total in rows:
        onsets = sum(total.sounding.values())
        shares = [total.sounding[number] for number in range(1, MOST_SOUNDING)]
        shares.append(sum(onsets for number, onsets in total.sounding.items() if number >= MOST_SOUNDING))
        lines.append([of_set, corpus, _count(onsets), *(_share(share, onsets) for share in shares)])
    return ["## 2. Notes sounding together", "",
            "At every tick at which a note of the one-track sketch begins: how many notes sound then (those that "
            "begin and those still held), as a share of these onsets.", "",
            *_table(("set", "corpus", "onsets", "1", "2", "3", "4", "5", f"{MOST_SOUNDING}+"), lines)]


def _over(rows) -> list[str]:
    def line(of_set: str, corpus: str, notes: Counter, over: Counter) -> list[str]:
        return [of_set, corpus, *(_share(over[each], notes[each]) for each in STRINGS),
                _share(sum(over.values()), sum(notes.values()))]

    return ["## 3. Notes that begin over another note of their own instrument", "",
            "The share of an instrument's notes that begin while another of its notes still sounds or begins with "
            "them: both notes of a double stop, the note under a held one. With one track for each instrument and "
            "divisi 1, an engine can put only one note of each such chord on that instrument's track.", "",
            "3a. The instrument's parts of a work taken together, as one keyboard plays them (two parts in unison "
            "play one note): the orchestra's divided parts on staves of their own, MusicNet's pizzicato tracks.", "",
            *_table(("set", "corpus", *STRINGS, "all"),
                    [line(s, c, t.in_instrument, t.over_in_instrument) for s, c, _, t in rows]),
            "3b. Each part (each track) on its own: double stops and divisi written on one staff.", "",
            *_table(("set", "corpus", *STRINGS, "all"), [line(s, c, t.in_part, t.over_in_part) for s, c, _, t in rows])]


def _pair(total: Tally, one: str, other: str) -> str:
    if not total.notes[one] or not total.notes[other]:
        return "-"
    return _share(total.unisons[(one, other)], total.sketch, 2)


def _unisons(rows) -> list[str]:
    quartet = [pair for pair in itertools.combinations(STRINGS[:4], 2)]
    with_bass = [(name, "cb") for name in STRINGS[:4]]
    return ["## 4. Unisons", "",
            "A unison is two parts beginning one pitch at one tick: one note of the sketch. The share of the "
            "sketch's notes that two parts or more play, that two instruments or more play (two parts of one "
            "instrument are one instrument), and that each pair of instruments plays (a note of three instruments "
            "counts for each of its three pairs).", "",
            *_table(("set", "corpus", "sketch notes", "2+ parts", "2+ instruments",
                     *(f"{one}+{other}" for one, other in quartet)),
                    [[s, c, _count(t.sketch), _share(t.unisons["any"], t.sketch, 2),
                      _share(t.unisons["instruments"], t.sketch, 2),
                      *(_pair(t, one, other) for one, other in quartet)] for s, c, _, t in rows]),
            "With the contrabass (the rows that have one). The pairs are shares of the sketch's notes; the last two "
            "columns are shares of the contrabass's notes (one at each pitch and tick): those that begin with a "
            "cello note of the same pitch, and those that begin with a cello note exactly an octave above.", "",
            *_table(("set", "corpus", "cb notes", *(f"{one}+{other}" for one, other in with_bass),
                     "cb with vc, same pitch", "cb with vc, octave below"),
                    [[s, c, _count(t.in_instrument["cb"]), *(_pair(t, one, other) for one, other in with_bass),
                      _share(t.unisons[("vc", "cb")], t.in_instrument["cb"]), _share(t.octaves, t.in_instrument["cb"])]
                     for s, c, _, t in rows if t.notes["cb"]]),
            "Two parts of one instrument in unison (a divided section, a solo beside its section, MusicNet's "
            "second track of a player), as a share of the sketch's notes.", "",
            *_table(("set", "corpus", *(f"{name}+{name}" for name in STRINGS)),
                    [[s, c, *(_pair(t, name, name) for name in STRINGS)] for s, c, _, t in rows])]


def _pitches(rows) -> list[str]:
    lines = []
    for of_set, corpus, _, total in rows:
        for name in STRINGS:
            pitches = total.pitches.get(name)
            if not pitches:
                continue
            notes, (low, high) = sum(pitches.values()), COMFORTABLE[name]
            lines.append([of_set, corpus, name, _count(notes),
                          *(f"{percentile(pitches, q)} {pitch_name(percentile(pitches, q))}" for q in PERCENTILES),
                          _share(outside(pitches, DEFAULT_RANGES[name]), notes),
                          _share(sum(count for pitch, count in pitches.items() if pitch < low), notes),
                          _share(sum(count for pitch, count in pitches.items() if pitch > high), notes)])
    ranges = "; ".join(f"{name} {DEFAULT_RANGES[name][0]}-{DEFAULT_RANGES[name][1]}, comfortable "
                       f"{COMFORTABLE[name][0]}-{COMFORTABLE[name][1]}" for name in STRINGS)
    return ["## 5. Pitches by instrument", "",
            "The notes of each instrument's parts as written, by sounding pitch (MIDI number and name, middle C = "
            "60 = C4). A percentile is the lowest pitch that so many percent of the notes reach or stay under. The "
            f"ranges, both ends included: {ranges}.", "",
            *_table(("set", "corpus", "instrument", "notes", *(f"{q}%" for q in PERCENTILES), "outside default",
                     "below comfortable", "above comfortable"), lines, 3)]


def _steps(rows) -> list[str]:
    interval_lines, rest_lines = [], []
    for of_set, corpus, _, total in rows:
        walked = sum(total.intervals.values())
        interval_lines.append([of_set, corpus, _count(walked), *(_share(total.intervals[name], walked)
                                                                 for name in INTERVAL_NAMES),
                               _share(sum(total.intervals[name] for name in INTERVAL_NAMES[:3]), walked)])
        rested = sum(total.rests.values())  # the same steps
        rest_lines.append([of_set, corpus, _count(rested), *(_share(total.rests[name], rested) for name in REST_NAMES),
                           _share(sum(total.rests[name] for name in REST_NAMES[:4]), rested)])
    return ["## 6. Steps within a part", "",
            "Each part (each track) walked from onset to onset; where an onset holds several notes (a double stop, "
            "divisi on one staff) its highest note is taken. A step goes from that note to the next onset's.", "",
            "6a. The interval of a step in semitones, up or down.", "",
            *_table(("set", "corpus", "steps", *INTERVAL_NAMES, "0-2"), interval_lines),
            "6b. The rest of a step: from the note's end to the next onset, in seconds through the file's tempos; 0 "
            "when they touch or overlap. The ranges: over 0 up to 0.1, over 0.1 up to 0.4, over 0.4 up to 0.8, "
            "over 0.8 and under 2, 2 or more; \"0-0.8\" adds up the first four.", "",
            *_table(("set", "corpus", "steps", *REST_NAMES, "0-0.8"), rest_lines)]


def _crossings(rows) -> list[str]:
    def cell(total: Tally, pair: tuple[str, str]) -> str:
        together = total.together[pair]
        return f"{_share(total.crossed[pair], together)} of {_count(together)}" if together else "-"

    return ["## 7. Neighbours that cross", "",
            "For each pair of neighbouring instruments of a work (the instruments' parts taken together, as in 3a): "
            "of the ticks at which a note of the one-track sketch begins and both instruments sound, the share at "
            "which the upper instrument's lowest sounding note is below the lower instrument's highest sounding "
            "note, and the number of such ticks.", "",
            *_table(("set", "corpus", *(f"{upper}/{lower}" for upper, lower in NEIGHBOURS)),
                    [[s, c, *(cell(t, pair) for pair in NEIGHBOURS)] for s, c, _, t in rows])]


def report(works: Sequence[Work], splits: Mapping[str, str], tallies: Mapping[str, Tally]) -> str:
    """The report of the works' tallies ({id: Tally}) as markdown, a table for each of the counts."""
    check_fit(works, splits)
    rows = [(of_set, corpus, members, _total(tallies[work.id] for work in members))
            for of_set, corpus, members in rows_of(works, splits)]
    sections = [HEAD, *_formations(rows, tallies), *_sounding(rows), *_over(rows), *_unisons(rows), *_pitches(rows),
                *_steps(rows), *_crossings(rows)]
    return "\n".join(sections).rstrip("\n") + "\n"


# --- the command --------------------------------------------------------------------------------------------------


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def run(parts_dir: Path, splits: Mapping[str, str], out_file: Path, *, say: Callable[[str], None] = _say) -> str:
    """Counts every file of the index, writes the report to `out_file` and returns it."""
    works = read_index(parts_dir)
    check_fit(works, splits)
    tallies = {}
    for number, work in enumerate(sorted(works, key=lambda work: work.id), 1):
        say(f"[{number}/{len(works)}] {work.corpus} {work.id}")
        doc, parts = load(parts_dir, work)
        tallies[work.id] = measure(notes_of(doc, parts), exact_seconds(doc.tempo))
    text = report(works, splits, tallies)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    passing = out_file.with_name(out_file.name + ".partial")  # an interrupted run leaves the report before
    passing.write_bytes(text.encode("utf-8"))
    passing.replace(out_file)
    return text


def main(argv: Sequence[str] | None = None, *, parts_dir: Path = PARTS, splits_file: Path = SPLITS,
         out_file: Path = OUT) -> int:
    argparse.ArgumentParser(description="Count what the training data holds and write the tables to "
                                        "runs/report/data.md.").parse_args(argv)
    began = time.perf_counter()
    try:
        run(parts_dir, read_split(splits_file), out_file)
    except Incomplete as error:  # the data is not all there: a sentence, not a traceback
        print(error)
        return 1
    print(f"The report is in {out_file} ({time.perf_counter() - began:.0f} s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
