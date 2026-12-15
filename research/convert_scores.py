"""Turns the fetched data into the stage's corpus: for every work of the scores one MIDI file with a track for
each string part (data/parts/<corpus>/<id>.mid), MusicNet's string quartets as their reference MIDI files are
(data/parts/musicnet/), and the table of the works of all three (data/parts/index.json). The works of the scores
left out and why go to tables/left_out.json, which is kept in git as the record; MusicNet's are in
tables/musicnet.json, the table checked by eye of whose each track is and which scores are the same works (made
by the rules when there is none, to be checked).

    uv run python convert_scores.py            convert everything (reading the 292 scores takes about six minutes)
    uv run python convert_scores.py musicnet   convert MusicNet only; the rows of the other corpora stay
    uv run python convert_scores.py --check    print the check table of what was converted

The files read are exactly those the manifests name: nothing is converted while a file of the corpora to convert
is missing or wrong, or a file is there that no manifest names (what `fetch_data.py --check` says).
"""

import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from lab.corpus import (CORPORA, MUSICNET, convert, convert_musicnet, load, musicnet_differences, musicnet_reading,
                        musicnet_recordings, musicnet_table, read_index)
from lab.fetch import check_fetched
from lab.strings import instrument_of, maybe_strings
from strings_separator.instruments import DEFAULT_RANGES, STRINGS

HERE = Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
PARTS = HERE / "data" / "parts"
LEFT_OUT = HERE / "tables" / "left_out.json"
MUSICNET_TABLE = HERE / "tables" / "musicnet.json"
MANIFESTS = HERE / "manifests"

# What a rougher count of the same files gave before the conversion was written, to see that nothing is lost on
# the way: all notes of the quartets, the string notes of the orchestra by a rougher name match, the contrabasses
# and violones apart, and every note of MusicNet's 57 quartet movements.
RESEARCH = {"quartets": 1_899_611, "orchestra": 420_119, "orchestra cb": 50_831, "musicnet": 226_459}


def run(which: str | None, *, raw_dir: Path = RAW, parts_dir: Path = PARTS, manifests_dir: Path = MANIFESTS,
        left_out_file: Path = LEFT_OUT, table_file: Path = MUSICNET_TABLE) -> int:
    def say(line: str) -> None:
        print(line, flush=True)

    # Every corpus to convert is checked before the first is converted, so that a wrong one leaves all as it was.
    _, said = check_fetched(raw_dir, manifests_dir, (MUSICNET,) if which == MUSICNET else (*CORPORA, MUSICNET))
    if said:
        print("\n".join(said))
        return 1
    try:
        if which is None:
            began = time.perf_counter()
            works, left_out = convert(raw_dir, parts_dir, left_out_file, manifests_dir, say=say)
            print(f"{len(works)} works of the scores written to {parts_dir}, {len(left_out)} left out (see "
                  f"{left_out_file.name}); {time.perf_counter() - began:.0f} s")
        began = time.perf_counter()
        works, left_out = convert_musicnet(raw_dir, parts_dir, table_file, manifests_dir, say=say)
    except ValueError as error:  # the data, or a table that does not fit it: a sentence, not a traceback
        print(error)
        return 1
    print(f"{len(works)} movements of MusicNet written to {parts_dir / MUSICNET}, {len(left_out)} left out (see "
          f"{table_file.name}); {time.perf_counter() - began:.1f} s")
    return 0


def check(*, raw_dir: Path = RAW, parts_dir: Path = PARTS, left_out_file: Path = LEFT_OUT,
          table_file: Path = MUSICNET_TABLE) -> int:
    works = read_index(parts_dir)
    left_out = json.loads(left_out_file.read_text(encoding="utf-8"))
    names = json.loads((parts_dir / "names.json").read_text(encoding="utf-8"))
    corpus_of = {work.id: work.corpus for work in works}
    for corpus in (*CORPORA, MUSICNET):
        of = [work for work in works if work.corpus == corpus]
        print(f"\n== {corpus}: {len(of)} works, {len({work.work for work in of})} of them distinct works "
              f"(movements together), {sum(1 for work in of if 'cb' in work.notes)} with a contrabass")
        notes = Counter()
        for work in of:
            notes.update(work.notes)
        total = sum(notes.values())
        print("notes: " + ", ".join(f"{instrument} {notes[instrument]:,}" for instrument in STRINGS)
              + f"; all {total:,}")
        if corpus == "orchestra":
            _compare("string notes", total, RESEARCH["orchestra"])
            _compare("contrabass notes", notes["cb"], RESEARCH["orchestra cb"])
        else:
            _compare("all notes", total, RESEARCH[corpus])

        pitches = defaultdict(list)
        for work in of:
            doc, parts = load(parts_dir, work)
            for track in doc.tracks:
                if track.id in parts:  # a track of MusicNet may be no part
                    pitches[parts[track.id]] += [note.pitch for note in track.notes]
        print("pitch      1%  50%  99%   lowest highest   outside the default range")
        for instrument in STRINGS:
            found = np.array(pitches[instrument])
            if not len(found):
                continue
            low, middle, high = np.percentile(found, [1, 50, 99], method="inverted_cdf")
            bottom, top = DEFAULT_RANGES[instrument]
            below, above = int((found < bottom).sum()), int((found > top).sum())
            print(f"  {instrument:5} {low:5.0f} {middle:4.0f} {high:4.0f}   {found.min():6} {found.max():7}   "
                  f"{below:,} below {bottom}, {above:,} above {top}")
        if pitches["cb"] and pitches["vc"] and np.median(pitches["cb"]) > np.median(pitches["vc"]):
            print("  !! the contrabass's median is above the cello's: a transposition is read wrong")

        flags = Counter(flag for work in of for flag in work.flags)
        print("flags: " + (", ".join(f"{flag} {count}" for flag, count in sorted(flags.items())) or "none")
              + f"; no tempo stated: {sum(1 for work in of if not work.tempo_stated)}")
        if corpus == MUSICNET:
            _check_musicnet(of, works, raw_dir=raw_dir, parts_dir=parts_dir, table_file=table_file)
            continue
        kinds = Counter()
        for work in of:
            kinds.update(work.left_out)
        print("notes of the string parts not written: "
              + (", ".join(f"{kind} {count:,}" for kind, count in kinds.items()) or "none"))

        unread, doubtful = [], []
        for name, count in names.get(corpus, {}).items():
            if instrument_of(name) is None:
                (doubtful if maybe_strings(name) else unread).append(f"{name} ({count})")
        print(f"names read as no string ({len(unread)}): " + ", ".join(unread))
        print(f"names that may be strings ({len(doubtful)}): " + (", ".join(doubtful) or "none"))
        gone = {id: why for id, why in left_out.items() if _corpus(id, corpus_of) == corpus}
        print(f"works left out ({len(gone)}):")
        for id, why in gone.items():
            print(f"  {id}: {why}")
    return 0


# A movement read the plain way: four tracks, of the programs of two violins, a viola and a cello, in this order.
_PLAIN = (("vn1", 40), ("vn2", 40), ("va", 41), ("vc", 42))


def _check_musicnet(of, works, *, raw_dir: Path, parts_dir: Path, table_file: Path) -> None:
    """What is to be looked at in MusicNet: the tracks not read the plain way, the table against the rules, the
    works matched to the scores of the quartets, and the movements left out."""
    table = json.loads(table_file.read_text(encoding="utf-8"))
    plain, unplain, no_part = 0, [], Counter()
    for work in of:
        doc, parts = load(parts_dir, work)
        reading, _ = musicnet_reading(doc, work.id)
        no_part.update({f"{work.id} track {track.id} {track.name!r}": len(track.notes)
                        for track in doc.tracks if track.notes and track.id not in parts})
        if [(parts.get(track.id), track.program) for track, _, _ in reading] == list(_PLAIN) and all(
                how in ("name", "program", "program, in order") for _, _, how in reading):
            plain += 1
        else:
            unplain += [f"  {work.id} {work.title}"] + [
                f"    track {track.id} {track.name!r}: program {track.program}, "
                f"channel {'/'.join(map(str, track.channels))}, "
                f"{len(track.notes)} notes, middle {statistics.median(note.pitch for note in track.notes):g}"
                f" -> {parts.get(track.id, 'no part')} ({how})" for track, _, how in reading]
    print("notes in no part: " + (", ".join(f"{where} {count}" for where, count in no_part.items()) or "none"))
    print(f"read the plain way (four tracks, programs 40 40 41 42 for vn1 vn2 va vc, in this order): {plain}; "
          f"the others ({len(of) - plain}):")
    print("\n".join(unplain))
    # The whole table against what the rules make of the fetched files and the quartets in the index: parts, works
    # and movements left out, so that no hand edit hides.
    quartets = [work for work in works if work.corpus == "quartets"]
    differences = musicnet_differences(table, musicnet_table(musicnet_recordings(raw_dir), quartets))
    print("the table against the rules (parts, works, movements left out): "
          + (f"it differs in {len(differences)}:" if differences else "the same"))
    for line in differences:
        print(f"  !! {line}")

    titles = {work.id: work.title for work in quartets}
    print(f"works ({len(table['works'])}; {sum(1 for ids in table['works'].values() if ids)} with scores in the "
          f"quartets, {sum(len(ids) for ids in table['works'].values())} files of them held out of training):")
    for name, ids in table["works"].items():
        movements = sum(1 for work in of if work.work == name)
        print(f"  {name} ({movements} movement{'s' * (movements != 1)}): "
              + (f"{len(ids)} score file{'s' * (len(ids) != 1)}" if ids else "no score"))
        for id in ids:
            print(f"    {id} {titles.get(id, '!! no such work in the quartets')}")
    print(f"movements left out ({len(table['left_out'])}):")
    for id, why in table["left_out"].items():
        print(f"  {id}: {why}")


def _corpus(id: str, corpus_of: dict[str, str]) -> str:
    """The corpus of a work left out: a quartet's id is sq and its number."""
    return corpus_of.get(id) or ("quartets" if id.startswith("sq") and id[2:].isdigit() else "orchestra")


def _compare(what: str, ours: int, research: int) -> None:
    print(f"  {what}: {ours:,} against the research's {research:,} ({(ours - research) / research:+.2%})")


def main(argv: list[str], *, raw_dir: Path = RAW, parts_dir: Path = PARTS, manifests_dir: Path = MANIFESTS,
         left_out_file: Path = LEFT_OUT, table_file: Path = MUSICNET_TABLE) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("which", nargs="?", choices=[MUSICNET], help="convert this corpus only")
    parser.add_argument("--check", action="store_true", help="print the check table of what was converted")
    args = parser.parse_args(argv)
    if not raw_dir.exists():
        print("There is no fetched data. Fetch it with: uv run python fetch_data.py (in the research folder).")
        return 1
    if args.check:
        if not (parts_dir / "index.json").exists() or not (parts_dir / "names.json").exists():
            print("The scores are not converted yet, so there is nothing to check. Convert them with: uv run python "
                  "convert_scores.py (in the research folder).")
            return 1
        return check(raw_dir=raw_dir, parts_dir=parts_dir, left_out_file=left_out_file, table_file=table_file)
    return run(args.which, raw_dir=raw_dir, parts_dir=parts_dir, manifests_dir=manifests_dir,
               left_out_file=left_out_file, table_file=table_file)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
