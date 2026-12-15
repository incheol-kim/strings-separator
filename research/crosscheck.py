"""Compares what our MusicXML reader gives with what partitura reads from the same scores: for each string part
that the conversion takes, the notes as (onset, sounding pitch, length). A check, not a test: it writes what it
finds to runs/crosscheck.txt.

    uv run python crosscheck.py              the twelve works chosen below (CHOSEN)
    uv run python crosscheck.py sq7313978    the works named
    uv run python crosscheck.py --all-notes Beethoven_Op.67_1
                                             partitura reads every note (see below)

Both sides are brought to one footing first. Our reader's rules are the reference: partitura is read with
`ignore_invisible_objects` (so that it too leaves out cue notes and notes not printed), its grace notes are
dropped, and the part's <transpose> (chromatic and octave-change, which partitura does not apply) is added to
its pitches. What differs after that is listed note by note, with the measure, for a person to explain.

With `ignore_invisible_objects` partitura does not count a rest it skips into the length of its measure, so a
measure that ends in invisible rests comes out short and everything after it early. `--all-notes` reads
partitura without it: the timing is then partitura's own, and cue and invisible notes show as partitura's only.
"""

import argparse
import io
import sys
import warnings
import zipfile
import xml.etree.ElementTree as ET
from bisect import bisect_right
from collections import Counter
from fractions import Fraction
from pathlib import Path

import partitura
from partitura.score import GraceNote

from lab.corpus import Incomplete, choose, sources
from lab.musicxml import read_musicxml

HERE = Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
MANIFESTS = HERE / "manifests"
OUT = HERE / "runs" / "crosscheck.txt"

# Quartets: the program's four test pieces that are in the quartets (samples/), and the first and the last by id.
# Orchestra: a contrabass of its own (Beethoven 5/i), a violone and a continuo (Brandenburg 4/i; no score of the
# corpus has a staff the cellos and basses share), parts in several voices (Beethoven 5/iv), divided violas and
# cellos (Brahms, Requiem), a solo violin beside the section and two cello parts (Beach 3), and the parts read by
# hand, divisi and a viola on two staves (Boulanger).
CHOSEN = ["sq20428156", "sq10675759", "sq8885439", "sq11738245", "sq10307350", "sq9961690",
          "Beethoven_Op.67_1", "Bach_BWV.1049_1", "Beethoven_Op.67_4", "Brahms_Op.45_1", "Beach_Op.32_3",
          "D'un_matin_de_printemps"]
SHOWN = 8  # differences listed for each part


def ours(score, chosen) -> dict[str, list[tuple[Fraction, int, Fraction]]]:
    return {part.id: sorted((n.onset, n.pitch, n.length) for n in part.notes) for part, _ in chosen}


def theirs(path: Path, *, all_notes: bool = False) -> dict[str, list[tuple[Fraction, int, Fraction]]]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        score = partitura.load_musicxml(str(path), ignore_invisible_objects=not all_notes, quiet=True)
    shift = _transpositions(path)
    found = {}
    for part in score.parts:
        quarters = _quarters(part.quarter_durations())
        found[part.id] = sorted(
            (quarters(note.start.t), note.midi_pitch + shift.get(part.id, 0),
             quarters(note.start.t + note.duration_tied) - quarters(note.start.t))
            for note in part.notes_tied if not isinstance(note, GraceNote))
    return found


def _quarters(divisions):
    """Partitura's time (in the file's divisions, which may change) as exact quarter notes."""
    changes = [(int(t), int(q)) for t, q in divisions]
    starts, at = [], Fraction(0)
    for place, (t, q) in enumerate(changes):
        starts.append(at)
        if place + 1 < len(changes):
            at += Fraction(changes[place + 1][0] - t, q)

    def quarters(t: int) -> Fraction:
        place = max(0, bisect_right([c[0] for c in changes], t) - 1)
        return starts[place] + Fraction(t - changes[place][0], changes[place][1])
    return quarters


def _transpositions(path: Path) -> dict[str, int]:
    """The semitones from written to sounding pitch of each part, from its first <transpose>."""
    with zipfile.ZipFile(path) as archive:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        name = next(e for e in container.iter() if e.tag.rpartition("}")[2] == "rootfile").get("full-path")
        root = ET.parse(io.BytesIO(archive.read(name))).getroot()
    shift = {}
    for part in root.findall("part"):
        transpose = part.find("measure/attributes/transpose")
        if transpose is not None:
            shift[part.get("id")] = (int(transpose.findtext("chromatic") or 0)
                                     + 12 * int(transpose.findtext("octave-change") or 0))
    return shift


def compare(id: str, path: Path, *, all_notes: bool = False) -> list[str]:
    score = read_musicxml(path.read_bytes())
    chosen, why = choose(score, id)
    if why is not None:
        return [f"{id}: left out of the corpus ({why})"]
    try:
        other = theirs(path, all_notes=all_notes)
    except Exception as error:  # partitura raises errors of many kinds on files it cannot read
        return [f"{id}: partitura cannot read it ({type(error).__name__}: {error})"]
    mine = ours(score, chosen)

    def bar(onset: Fraction) -> int:
        return bisect_right(score.measures, onset)

    lines, same_all, all_ours = [], 0, 0
    for part, instrument in chosen:
        a, b = Counter(mine[part.id]), Counter(other.get(part.id, []))
        only_ours, only_theirs = sorted((a - b).elements()), sorted((b - a).elements())
        same = sum((a & b).values())
        same_all, all_ours = same_all + same, all_ours + len(mine[part.id])
        lines.append(f"  {part.id:4} {part.name!r:28} {instrument:8} ours {len(mine[part.id]):6}  partitura "
                     f"{len(other.get(part.id, [])):6}  same {same:6}  only ours {len(only_ours):4}  "
                     f"only partitura {len(only_theirs):4}")
        for label, notes in (("ours", only_ours), ("partitura", only_theirs)):
            for onset, pitch, length in notes[:SHOWN]:
                lines.append(f"       only {label:9} bar {bar(onset):4}  onset {str(onset):>10}  pitch {pitch:3}  "
                             f"length {length}")
            if len(notes) > SHOWN:
                lines.append(f"       ... and {len(notes) - SHOWN} more only in {label}")
    mode = " (partitura reading every note)" if all_notes else ""
    head = f"{id}: {same_all:,} of our {all_ours:,} notes of the string parts are partitura's too{mode}"
    return [head, *lines]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ids", nargs="*", help="the works to compare (the twelve chosen when none)")
    parser.add_argument("--all-notes", action="store_true", help="partitura reads cue and invisible notes too")
    args = parser.parse_args(argv)
    try:
        by_id = {source.id: source for source in sources(RAW, MANIFESTS)}
    except Incomplete as error:  # the fetched data is not what the manifests name
        print(error)
        return 1
    lines = []
    for id in args.ids or CHOSEN:
        if id not in by_id:
            lines.append(f"{id}: no such score")
            continue
        found = compare(id, by_id[id].path, all_notes=args.all_notes)
        print("\n".join(found), flush=True)
        lines += found
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    print(f"written to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
