"""Which works are for training, which for validation, which for test, and which are held: by a rule with no
randomness, so that the same works always fall the same way and every number of the later stages rests on one
frozen answer (`splits.json`).

A work is never split: the movements of one work (`Work.work`) go together, so a work goes where the strongest
of its ids sends it. In order of strength:

1. an id of the always-test pieces: the work is `test`;
2. an id that is also a MusicNet piece (`held`): the work is `held`, kept out of everything, because MusicNet's
   recordings are what public research tests on;
3. a work of a test composer: `test` (in both corpora);
4. the rest, by the hash of the work's name: one in ten is `val`, the others `train`.

Test composers (`chosen_composers`): first the ones named beforehand (the orchestra's, chosen by hand: see
make_splits.py), then from the quartets composers in the order of the SHA-256 of their name, each one with at
most 4% of the quartets' notes, until all test composers together hold 10% of them. Shares are counted over
every work given, the held and the always-test ones too.
"""

import hashlib
import json
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from typing import Collection, Mapping, Sequence

from .corpus import COMPLETE_THE_DATA, CORPORA, Incomplete, Work

BIGGEST_PICK = Fraction(4, 100)  # a quartet composer with more of the quartets' notes than this is passed over
TEST_SHARE = Fraction(10, 100)  # the test composers hold at least this much of the quartets' notes
VALIDATION_ONE_IN = 10

RULE = (
    "Only the works of the quartets and the orchestra are split (the MusicNet rows are a set of their own). "
    "A work is the set of files that share one work name (the movements); its files always go to the same set. "
    "Each work goes to the first of these that fits. (1) If any of its ids is one of sq20428156, sq10675759, "
    "sq8885439, sq11738245: test. (2) If any of its ids is one of the quartets ids listed in the 'works' "
    "table of tables/musicnet.json (the same works as MusicNet's pieces): held. (3) If its composer is a test "
    "composer: test, in both corpora. (4) Otherwise: read the first 8 hexadecimal digits of the SHA-256 of the "
    "work name (UTF-8) as a number; if it is divisible by 10 the work is val, otherwise train. The test "
    "composers are the two named by hand from the orchestra, 'Bruckner, Anton' and 'Beach, Amy' (two "
    "late-romantic symphonies with a contrabass throughout, decided before any engine was scored on any set), "
    "and the quartet composers that this walk adds. Let N be the sum of the notes of every quartets work, held "
    "and always-test ones included (a work's notes are the sum of its 'notes' in index.json). Let S be the sum "
    "of the notes of the quartets works of the named composers (0 for one who has none). List the composers "
    "of the quartets in ascending order of the hexadecimal SHA-256 of the name (UTF-8). Take them one by one. "
    "Before each, if S has reached 10% of N (S*10 >= N), stop. Pass over the composer if already named, or if "
    "his quartets notes are more than 4% of N (at most 4% is allowed); otherwise make him a test composer and "
    "add his quartets notes to S. The test composers are the named ones and those added."
)


def _notes(works: Collection[Work]) -> int:
    return sum(sum(work.notes.values()) for work in works)


def _by_composer(works: Sequence[Work]) -> dict[str, list[Work]]:
    found: dict[str, list[Work]] = defaultdict(list)
    for work in works:
        found[work.composer].append(work)
    return found


def _check(works: Sequence[Work]) -> None:
    for work in works:
        if work.corpus not in CORPORA:
            raise ValueError(f"{work.id}: the corpus {work.corpus!r} is not split (only {', '.join(CORPORA)}; "
                             "musicnet is a set of its own)")


def chosen_composers(works: Sequence[Work], named: Collection[str] = ()) -> tuple[str, ...]:
    """The test composers, sorted: the named ones and those the walk over the quartets adds."""
    _check(works)
    known = {work.composer for work in works}
    for name in named:
        if name not in known:
            raise ValueError(f"{name!r} is named as a test composer but has no work among the works given")
    quartets = _by_composer([work for work in works if work.corpus == "quartets"])
    total = _notes([work for own in quartets.values() for work in own])
    chosen = list(dict.fromkeys(named))
    got = sum(_notes(quartets.get(name, ())) for name in chosen)
    for name in sorted(quartets, key=lambda name: hashlib.sha256(name.encode("utf-8")).hexdigest()):
        if got >= TEST_SHARE * total:
            break
        notes = _notes(quartets[name])
        if name in chosen or notes > BIGGEST_PICK * total:
            continue
        chosen.append(name)
        got += notes
    return tuple(sorted(chosen))


def split(works: Sequence[Work], *, always_test: Collection[str], held: Collection[str],
          test_composers: Collection[str] = ()) -> dict[str, str]:
    """{work id: "train" | "val" | "test" | "held"}, for the works of `quartets` and `orchestra`."""
    _check(works)
    test_set = set(chosen_composers(works, test_composers))
    groups: dict[tuple[str, str], list[Work]] = defaultdict(list)
    for work in works:
        groups[(work.corpus, work.work)].append(work)
    result = {}
    for (_, name), group in groups.items():
        ids = {work.id for work in group}
        if ids & set(always_test):
            where = "test"
        elif ids & set(held):
            where = "held"
        elif group[0].composer in test_set:
            where = "test"
        elif int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:8], 16) % VALIDATION_ONE_IN == 0:
            where = "val"
        else:
            where = "train"
        for work in group:
            result[work.id] = where
    return result


def read_split(file: Path) -> dict[str, str]:
    """The works of the committed split: {work id: set}."""
    if not file.exists():
        raise Incomplete(f"There is no {file.name}. It is kept in the repository and never made again, since every "
                         "score rests on it: restore it with git.")
    return json.loads(file.read_text(encoding="utf-8"))["works"]


def check_fit(works: Sequence[Work], splits: Mapping[str, str], *, shown: int = 5) -> None:
    """The split must be the index's: a work of the corpora missing from it would be scored in no set, and an id of
    the split missing from the index would be scored nowhere. The split is the contract of every score, so what
    does not fit is the data (a fetch or a conversion that did not finish); the message says so first, then shows
    a few of the ids on each side."""
    ids = {work.id for work in works if work.corpus in CORPORA}
    sides = [(what, sorted(differ)) for what, differ in (("In the index but not in the split", ids - set(splits)),
                                                         ("In the split but not in the index", set(splits) - ids))
             if differ]
    if sides:
        raise Incomplete(" ".join([
            "The index of the parts files does not fit splits.json.", COMPLETE_THE_DATA,
            *(f"{what}: {', '.join(differ[:shown])}" + (f" (and {len(differ) - shown} more)." if len(differ) > shown
                                                        else ".") for what, differ in sides),
            "splits.json is the frozen split every score rests on: complete the data to fit it, never the other way."]))
