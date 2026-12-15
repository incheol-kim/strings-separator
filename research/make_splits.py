"""Splits the works of the quartets and the orchestra into train, val, test and held by the rule (lab/splits.py), and
writes splits.json when there is none. The works of MusicNet are a set of their own and do not appear in it.

    uv run python make_splits.py            write the split; or say that the file holds it already
    uv run python make_splits.py --force    replace a committed split that differs (on purpose only)

The committed splits.json is the contract of every score: the rule over a later index (a reader fixed, a file
fetched again) may give another split, and a split that differs is never written without --force. The command
then lists what would move and writes nothing.
"""

import argparse
import json
from pathlib import Path
from typing import Sequence

from lab.corpus import COMPLETE_THE_DATA, CORPORA, Incomplete, read_index
from lab.splits import RULE, chosen_composers, split

HERE = Path(__file__).resolve().parent
PARTS = HERE / "data" / "parts"
MUSICNET_TABLE = HERE / "tables" / "musicnet.json"
SPLITS = HERE / "splits.json"

# Pieces to test on whatever the rest says: the program's test pieces that are in the quartets.
ALWAYS_TEST = ("sq20428156", "sq10675759", "sq8885439", "sq11738245")

# The orchestra's test composers, named by hand: Bruckner's Symphony No.5 and Beach's "Gaelic" Symphony are two
# complete late-romantic symphonies with a contrabass throughout, by composers with nothing else in the corpus
# but one small quartet (Beach Op.89). Decided before any engine was scored on any set; a rule by share had
# picked Bach, whose works have continuo and a violone, not the five-part writing the program is for.
ORCHESTRA_TEST_COMPOSERS = ("Beach, Amy", "Bruckner, Anton")

SHOWN = 30  # the most ids a refusal lists


def made(parts_dir: Path, table_file: Path) -> dict:
    """splits.json as the rule makes it from the index and the MusicNet table: rule, test composers, works."""
    works = [work for work in read_index(parts_dir) if work.corpus in CORPORA]
    table = json.loads(table_file.read_text(encoding="utf-8"))
    held = sorted({id for ids in table["works"].values() for id in ids})
    where = split(works, always_test=ALWAYS_TEST, held=held, test_composers=ORCHESTRA_TEST_COMPOSERS)
    return {"rule": RULE, "test_composers": list(chosen_composers(works, ORCHESTRA_TEST_COMPOSERS)),
            "works": {id: where[id] for id in sorted(where)}}


def differences(kept: dict, new: dict) -> list[str]:
    """What would change from the kept split to the new one: the ids that move (from which set to which), then the
    test composers that would come (+) and go (-)."""
    old, now = kept.get("works", {}), new["works"]
    moves = [f"{id}: {old.get(id, '(not in the file)')} -> {now.get(id, '(not in the index)')}"
             for id in sorted(set(old) | set(now)) if old.get(id) != now.get(id)]
    lines = [f"Works that would move ({len(moves)}):", *(f"  {line}" for line in moves[:SHOWN])]
    if len(moves) > SHOWN:
        lines.append(f"  ... and {len(moves) - SHOWN} more")
    before, after = set(kept.get("test_composers", ())), set(new["test_composers"])
    if before != after:
        lines += ["Test composers that would change:", *(f"  + {name}" for name in sorted(after - before)),
                  *(f"  - {name}" for name in sorted(before - after))]
    return lines


def main(argv: Sequence[str] | None = None, *, parts_dir: Path = PARTS, table_file: Path = MUSICNET_TABLE,
         splits_file: Path = SPLITS) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true",
                        help="replace a splits.json that holds another split (every earlier score then rests on "
                             "a split that is gone)")
    args = parser.parse_args(argv)
    try:
        new = made(parts_dir, table_file)
    except Incomplete as error:
        print(error)
        return 1
    if splits_file.exists():
        kept = json.loads(splits_file.read_text(encoding="utf-8"))
        if kept.get("works") == new["works"] and kept.get("test_composers") == new["test_composers"]:
            print(f"{splits_file.name} holds the same split already: nothing is written.")
            return 0
        if not args.force:
            print(f"{splits_file.name} holds another split than the rule gives over this index: nothing is written.")
            print("\n".join(differences(kept, new)))
            print(f"The committed {splits_file.name} is the contract of every later score: an engine scored on another "
                  f"split cannot be compared with the scores before. {COMPLETE_THE_DATA} To replace the split on "
                  "purpose: make_splits.py --force.")
            return 1
    splits_file.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    counts = {name: sum(1 for value in new["works"].values() if value == name)
              for name in ("train", "val", "test", "held")}
    print(f"{len(new['works'])} works written to {splits_file.name}: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
