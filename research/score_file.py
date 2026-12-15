"""Scores an engine on one MIDI file that holds both a sketch (one or more tracks played lumped together) and its
answer (one track an instrument), the tracks given by the numbers `strings-separator list` shows.

    uv run python score_file.py <file.mid> --sketch 4[,5] --answer vn1=5,vn2=6,va=7,vc=8[,cb=9]
                                [--engine rules|deal|model] [--divisi N] [--within TICKS]

A note of the sketch belongs to the instruments whose answer track holds a note of its pitch that begins within
`--within` ticks of it (0, the default: at the same tick). A note of the sketch that no answer track holds is left
out of the score and counted (unanswered), and so is a note of the answer that no note of the sketch meets (unmet).
The engine gets the sketch tracks only, by no instrument (as the score sheet's sketches, whatever their names say),
with a target for each instrument of the answer in the standard order, the divisi given (1 by default); it is counted
as the score sheet counts a sketch (`evaluate.count`). It prints the engine that ran, as the program names it (the
rules where "model" is asked for and the program cannot use its model: `evaluate.program_engine`), the counts and the
numbers a row of the sheet has, and writes no file.
"""

import argparse
import dataclasses
from bisect import bisect_left, bisect_right
from collections import defaultdict
from pathlib import Path
from typing import Callable, Mapping, Sequence

from evaluate import HEADER, TOGETHER_MS, count, group_of, program_engine, row_line, row_of, times_of
from lab.baselines import ENGINES, RUNS_THE_PROGRAM
from lab.corpus import formation_of
from strings_separator.instruments import STRINGS
from strings_separator.midi_io import UnsupportedMidi, parse_midi
from strings_separator.project import note_id

PROGRAM_ENGINES = ("rules", "deal", "model")


def score_file(data: bytes, sketch: Sequence[int], answer: Mapping[str, int], *, engine: str = "rules",
               divisi: int = 1, within: int = 0, engines: Mapping[str, Callable] = ENGINES) -> dict:
    """The score of the engine of that name on the file `data`: its sketch tracks and answer tracks by number
    ({instrument: number}). A ValueError says what of them does not fit the file."""
    doc = parse_midi(data)
    by_number = {track.number: track for track in doc.tracks}
    missing = sorted({*sketch, *answer.values()} - set(by_number))
    if missing:
        raise ValueError(f"there is no track {missing[0]}: the file's tracks with notes are 1 to {len(doc.tracks)} "
                         "(strings-separator list shows them)")
    both = sorted(set(sketch) & set(answer.values()))
    if both:
        raise ValueError(f"track {both[0]} is both a sketch track and an answer track")
    formation = formation_of(answer)
    answer_tracks = [(instrument, by_number[answer[instrument]]) for instrument in formation]

    # The starts of each answer track's notes by pitch, in order, with their places in the track.
    starts: dict[tuple[str, int], list[tuple[int, int]]] = defaultdict(list)
    for _, track in answer_tracks:
        for index, note in enumerate(track.notes):
            starts[track.id, note.pitch].append((note.tick, index))
    for found in starts.values():
        found.sort()
    truth: dict[str, frozenset[str]] = {}
    tracks: dict[str, tuple[str, ...]] = {}
    met: set[tuple[str, int]] = set()
    sketch_tracks = [by_number[number] for number in sketch]
    for track in sketch_tracks:
        for index, note in enumerate(track.notes):
            instruments, held_by = [], []
            for instrument, answering in answer_tracks:
                found = starts.get((answering.id, note.pitch), [])
                low = bisect_left(found, (note.tick - within, -1))
                high = bisect_right(found, (note.tick + within, len(answering.notes)))
                if low < high:
                    instruments.append(instrument)
                    held_by.append(answering.id)
                    met.update((answering.id, place) for _, place in found[low:high])
            if instruments:
                truth[note_id(track.id, index)] = frozenset(instruments)
                tracks[note_id(track.id, index)] = tuple(held_by)

    # The engine sees the sketch tracks only, named as no instrument, so that no name pins them to one.
    shown = dataclasses.replace(doc, tracks=tuple(dataclasses.replace(track, name="Sketch") for track in sketch_tracks))
    guess, where = engines[engine](shown, formation, divisi, None)
    counts = count(times_of(shown), truth, tracks, guess, where)
    group = group_of(formation)
    sketch_notes = sum(len(track.notes) for track in sketch_tracks)
    answer_notes = sum(len(track.notes) for _, track in answer_tracks)
    # The engine that ran, as the program names it ("model" is "rules" where the program cannot use its model).
    ran = program_engine(engine) if engine in RUNS_THE_PROGRAM else engine
    return {"engine": ran, "asked": engine, "formation": list(formation), "sketch_notes": sketch_notes,
            "answered": len(truth),
            "unanswered": sketch_notes - len(truth), "answer_notes": answer_notes, "unmet": answer_notes - len(met),
            "counts": counts, "row": row_of("file", "played", group, [{"work": "file", "group": group, **counts}])}


# --- the command --------------------------------------------------------------------------------------------------


def _numbers(text: str) -> tuple[int, ...]:
    words = [word.strip() for word in text.split(",")]
    if not all(word.isascii() and word.isdecimal() and int(word) >= 1 for word in words):
        raise argparse.ArgumentTypeError(f"{text!r} is not track numbers, as 4 or 4,5")
    if len(set(words)) < len(words):
        raise argparse.ArgumentTypeError(f"{text!r} names a track twice")
    return tuple(int(word) for word in words)


def _answer(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for pair in text.split(","):
        instrument, _, number = (part.strip() for part in pair.partition("="))
        if instrument not in STRINGS:
            raise argparse.ArgumentTypeError(f"{instrument!r} is no string instrument ({', '.join(STRINGS)})")
        if not (number.isascii() and number.isdecimal() and int(number) >= 1):
            raise argparse.ArgumentTypeError(f"{pair!r} is not an instrument and a track number, as vn1=5")
        if instrument in found:
            raise argparse.ArgumentTypeError(f"{instrument} is given two tracks: the answer is one track an "
                                             "instrument")
        if int(number) in found.values():
            raise argparse.ArgumentTypeError(f"track {number} is given to two instruments")
        found[instrument] = int(number)
    return found


def _whole(least: int) -> Callable[[str], int]:
    def read(text: str) -> int:
        if not (text.isascii() and text.isdecimal() and int(text) >= least):
            raise argparse.ArgumentTypeError(f"a whole number of {least} or more, not {text!r}")
        return int(text)
    return read


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score an engine on one MIDI file that holds a sketch and its "
                                                 "answer (one track an instrument).")
    parser.add_argument("file", help="the MIDI file")
    parser.add_argument("--sketch", required=True, type=_numbers, metavar="4[,5]",
                        help="the sketch tracks, by the numbers strings-separator list shows")
    parser.add_argument("--answer", required=True, type=_answer, metavar="vn1=5,vn2=6,...",
                        help="the answer: each instrument's track")
    parser.add_argument("--engine", choices=PROGRAM_ENGINES, default="rules",
                        help="the program's engine (rules); model: its trained model's, as the program has it")
    parser.add_argument("--divisi", type=_whole(1), default=1, help="given to the engine (1)")
    parser.add_argument("--within", type=_whole(0), default=0, metavar="TICKS",
                        help="how many ticks apart a sketch note and an answer note may begin (0)")
    args = parser.parse_args(argv)
    path = Path(args.file)
    try:
        data = path.read_bytes()
    except OSError as error:
        print(f"{path}: cannot be read ({error.strerror or error})")
        return 1
    try:
        found = score_file(data, args.sketch, args.answer, engine=args.engine, divisi=args.divisi, within=args.within)
    except UnsupportedMidi as error:
        print(f"{path.name}: {error}")
        return 1
    except ValueError as error:
        parser.error(str(error))
    counts = found["counts"]
    if found["engine"] != found["asked"]:
        print(f"--engine {found['asked']}: the program cannot use its model, so the {found['engine']} engine ran")
    print(f"{path.name}: the {found['engine']} engine on sketch track{'s' * (len(args.sketch) > 1)} "
          f"{','.join(map(str, args.sketch))}, the answer "
          + ", ".join(f"{instrument} {args.answer[instrument]}" for instrument in found["formation"])
          + f", divisi {args.divisi}, notes that begin within {args.within} ticks of each other matched")
    print(f"{found['sketch_notes']:,} notes of the sketch: {found['answered']:,} scored, {found['unanswered']:,} notes "
          "of the sketch no answer holds (left out)")
    print(f"{found['answer_notes']:,} notes of the answer: {found['answer_notes'] - found['unmet']:,} met, "
          f"{found['unmet']:,} notes of the answer no note of the sketch meets")
    print("counts: " + ", ".join(f"{key.replace('_', ' ')} {value:,}" for key, value in counts.items()))
    print(f"accuracy, link precision, recall and F1, notes on other in %; jumps per 1,000 notes; notes within "
          f"{TOGETHER_MS} ms count as together")
    print(HEADER)
    print(row_line(found["row"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
