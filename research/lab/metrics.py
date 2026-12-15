"""The measures of the score sheet: how many notes sit on a right instrument, how many neighbouring notes
of a part stay together (links), and how often a part is cut in two (jumps). Pure functions of small
tables; they read no file, no clock and no random source.

Links and jumps go from one group of notes that begin together to the next. A hand does not strike a chord on
one tick, so the notes of a group may begin up to `within` apart (in the unit of the times given)."""

from typing import Mapping, Sequence

import numpy as np

from strings_separator.instruments import STRINGS
from strings_separator.separate.features import CANDIDATES, candidate_place


def accuracy(truth: Mapping[str, frozenset[str]], guess: Mapping[str, frozenset[str]]) -> tuple[int, int]:
    """(notes right, notes counted). The notes of `truth` are the ones counted; a note of `guess` that
    `truth` does not hold is ignored. A note is right when one of the instruments it was put on is one
    of its true ones (no special case for "other": a guess of {"other"} shares nothing with a string part)
    and a note missing from `guess` is wrong."""
    right = sum(1 for id, true in truth.items() if guess.get(id, frozenset()) & true)
    return right, len(truth)


def _groups(notes: Sequence[tuple[float, str]], within: float) -> list[list[str]]:
    """The note ids of a track in groups of notes that begin together, in order: walking the notes by time (ties
    by id, so that the order they come in does not matter), a note joins the group when it begins at most
    `within` after the group's first note, else it begins the next group. Measured from the first note, so that
    notes that follow one another closely never chain into one group; `within` 0 groups the same times only."""
    groups: list[list[str]] = []
    first = 0.0
    for time, id in sorted(notes):
        if groups and time - first <= within:
            groups[-1].append(id)
        else:
            groups.append([id])
            first = time
    return groups


def links(tracks: Mapping[str, Sequence[tuple[float, str]]], *, within: float = 0) -> frozenset[tuple[str, str]]:
    """The pairs (earlier note, later note) of notes that follow one another in a track, the tracks given as
    (time, note id) pairs: every note of a group that begins together (see `_groups`) with every note of the next
    group. Track names do not matter, only which notes were put on one track, so an answer is compared by its
    links."""
    found = set()
    for notes in tracks.values():
        groups = _groups(notes, within)
        for before, after in zip(groups, groups[1:]):
            found.update((a, b) for a in before for b in after)
    return frozenset(found)


def link_scores(true: frozenset, guessed: frozenset) -> tuple[float, float, float]:
    """(precision, recall, F1) of the guessed links against the true ones; 0.0 where the divisor is 0."""
    both = len(true & guessed)
    precision = both / len(guessed) if guessed else 0.0
    recall = both / len(true) if true else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def jumps(true_tracks: Mapping[str, Sequence[tuple[float, str]]], where: Mapping[str, str], *,
          within: float = 0) -> int:
    """How often a true part changes track: following each true part in order of time, a step to the next
    group of notes (grouped as `links` groups them) counts once when the tracks of the two groups have none in
    common. A note missing from `where` counts as on a track of its own that no other note is on, so a melody
    that passes through an unplaced note jumps twice, to it and away from it."""
    count = 0
    for notes in true_tracks.values():
        groups = [[where.get(id, f"\0unplaced {id}") for id in group] for group in _groups(notes, within)]
        count += sum(1 for before, after in zip(groups, groups[1:]) if not set(before) & set(after))
    return count


# --- the link head of the network alone ---------------------------------------------------------------------------
#
# Besides the sheet's links, which come from the tracks an engine fills, the network's link head is measured on its
# own: each note is taken to continue one note before it (or none), and those pairs are compared with the true ones,
# a note's predecessor in its part (`examples.link_answers`). Places are numbered as the program numbers them
# (`features.candidate_place`).


def place_among(x: int, a: int, candidates: int = CANDIDATES) -> int | None:
    """The place of note `a` among the `candidates` link candidates of note `x`, or None when it is none of them. Of
    the program's number, CANDIDATES, it is the program's own `features.candidate_place`. Another number is asked for
    only by an experiment of training: then the candidates are the `candidates` notes just before x, numbered as the
    program numbers its own, the nearest first (`candidate_distances` checks that the program does)."""
    if candidates == CANDIDATES:
        return candidate_place(x, a)
    place = x - 1 - a
    return place if a >= 0 and 0 <= place < candidates else None


def candidate_distances(candidates: int = CANDIDATES) -> np.ndarray:
    """For each candidate place (0 ... candidates - 1), how many notes before a note its candidate is, as
    `place_among` numbers them (the program's `features.candidate_place`, for its number): read for notes that have
    all their candidates, where it must count back from the note alike for every note. Another number than the
    program's is refused unless the program numbers its own the nearest first, as `place_among` numbers the others."""
    if candidates != CANDIDATES and candidate_distances().tolist() != list(range(1, CANDIDATES + 1)):
        raise ValueError("features.candidate_place does not number the candidates the nearest first: another number "
                         "of candidates cannot be numbered alike")
    tables = []
    for x in (candidates, 2 * candidates):
        found = {place_among(x, a, candidates): x - a for a in range(x)}
        found.pop(None, None)
        tables.append([found.get(place) for place in range(candidates)])
    distances = tables[0]
    if tables[1] != distances or sorted(distances) != list(range(1, candidates + 1)):
        raise ValueError("features.candidate_place does not number the CANDIDATES notes before a note alike for every "
                         "note: the link logits cannot be laid out by place")
    return np.array(distances, dtype=np.int64)


def predecessors(link: np.ndarray, on: Sequence[frozenset[str]], main: Sequence[str],
                 chord: Sequence[int], *, candidates: int = CANDIDATES) -> np.ndarray:
    """For each note x (in the order of `Prepared.notes`), the place among its candidates of the note it is taken to
    continue, or -1 for none: of the start and the candidates a (at the places `place_among` gives them) that are on
    x's instrument (`on[a]`, the instruments a was put on, holds `main[x]`, the one x was put on first) in a chord
    before x's (`chord`, each note's chord), the one with the highest logit (`link[x]`: the `candidates` places, then
    the start); of two as high, the start, then the nearer candidate."""
    link = np.asarray(link, dtype=np.float64)
    if link.shape[1:] != (candidates + 1,):
        raise ValueError(f"link logits of {link.shape[1:]} options: {candidates} candidates and the start are "
                         f"{candidates + 1}")
    if not len(link):
        return np.zeros(0, dtype=np.int64)
    distance = candidate_distances(candidates)
    member = np.array([[instrument in played for instrument in STRINGS] for played in on], dtype=bool)
    column = np.array([STRINGS.index(instrument) for instrument in main])
    chord = np.asarray(chord)
    x = np.arange(len(link))[:, None]
    a = x - distance[None, :]
    there = a >= 0
    a = np.where(there, a, 0)
    allowed = there & (chord[a] < chord[x]) & member[a, column[:, None]]
    nearer = np.argsort(distance, kind="stable")  # the places from the nearest candidate
    options = np.concatenate([link[:, candidates:], np.where(allowed, link[:, :candidates], -np.inf)[:, nearer]],
                             axis=1)
    best = np.argmax(options, axis=1)  # the first of the highest: the start, then the nearer candidate
    return np.where(best == 0, -1, nearer[np.maximum(best - 1, 0)]).astype(np.int64)


def head_links(predicted: np.ndarray, answers: np.ndarray, mask: np.ndarray) -> tuple[int, int, int]:
    """(true, guessed, both) of the link head's pairs: the true links are the notes that have a predecessor in their
    part (an answer of 0 or more, or a mask of 0: the predecessor is further back than the candidates, a true link
    no guess can find); the guessed, the notes taken to continue a candidate (`predecessors` of 0 or more); both,
    the guessed whose place is the answer."""
    predicted, answers = np.asarray(predicted), np.asarray(answers)
    out_of_reach = np.asarray(mask) == 0
    guessed = predicted >= 0
    return (int(np.sum(answers >= 0) + np.sum(out_of_reach)), int(np.sum(guessed)),
            int(np.sum(guessed & (predicted == answers) & ~out_of_reach)))
