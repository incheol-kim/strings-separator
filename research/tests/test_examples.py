"""Training examples: augmented sketches of the training works, made on the fly, with the network's input and its
answers; and the program reading the same sketch gives the same input."""

import dataclasses
import json
import multiprocessing
import random
from collections import Counter

import mido
import numpy as np
import pytest

from lab import corpus, examples
from lab.corpus import Work, train_works, write_index
from lab.examples import AUGMENT, CANDIDATES, Augment, augmentation, drawn, example
from strings_separator.instruments import STRINGS
from strings_separator.midi_io import parse_midi
from strings_separator.project import state_from_json, target_to_json
from strings_separator.separate.features import FEATURES, candidate_place, features, known
from strings_separator.separate.prepare import prepared
from test_guard import the_data

PPQ = 480
# Every augmentation off: the parts merged into one track as written, every part kept, nothing known.
PLAIN = Augment(speed=(1.0, 1.0), two=0.0, unshaken=1.0, short=0.0, drop=0.0, known=0.0)
KNOWN = slice(FEATURES.index("known_vn1"), FEATURES.index("unknown"))


def write_parts(path, parts, *, tempos=((0, 618_557), (8 * PPQ, 857_143))):
    """A parts file as the converter writes one: a first chunk with the tempos (97 then 70 beats a minute, at bar 3),
    then a track for each part ((tick, length, pitch) notes, in beats of PPQ ticks)."""
    file = mido.MidiFile(type=1, ticks_per_beat=PPQ)
    conductor, now = mido.MidiTrack(), 0
    for tick, tempo in tempos:
        conductor.append(mido.MetaMessage("set_tempo", tempo=tempo, time=tick - now))
        now = tick
    file.tracks.append(conductor)
    for number, notes in enumerate(parts):
        events = sorted([(round(PPQ * (beat + length)), 0, pitch) for beat, length, pitch in notes]
                        + [(round(PPQ * beat), 1, pitch) for beat, _, pitch in notes])  # at one tick the ends first
        track, now = mido.MidiTrack([mido.MetaMessage("track_name", name=f"Part {number + 1}")]), 0
        for at, on, pitch in events:
            track.append(mido.Message("note_on" if on else "note_off", channel=number, note=pitch,
                                      velocity=80 if on else 0, time=at - now))
            now = at
        file.tracks.append(track)
    path.parent.mkdir(parents=True, exist_ok=True)
    file.save(path)


# The link answers' piece (beats): the violins in a chord, then both on one D5 (a doubled note), then the first
# violins' double stop, then a run of the first violins' sixteenths while the cello rests long enough that its
# note after the rest has the one before it outside the candidates.
LINKED = [[(0, 1, 76), (1, 1, 74), (2, 1, 72), (2, 1, 64), (3, 1, 71),
           *((4 + k / 4, 0.25, 79 + k % 3) for k in range(52))],
          [(0, 1, 67), (1, 1, 74), (2, 1, 69), (3, 1, 67)],
          [(0, 4, 60)],
          [(0, 1, 48), (18, 1, 50)]]
# A richer piece for the input: five parts, chords, a doubled note, a rest, two tempos.
RICH = [[(beat / 2, 0.5, 76 + (beat * 5) % 7) for beat in range(48)] + [(30, 2, 81)],
        [(beat, 1, 67 + (beat * 3) % 5) for beat in range(20)] + [(30, 2, 81)],
        [(beat, 2, 60 + beat % 4) for beat in range(0, 24, 2)],
        [(beat, 1, 48 + (beat * 2) % 7) for beat in range(24)] + [(26, 1, 50), (26, 1, 43)],
        [(beat, 2, 36 + beat % 5) for beat in range(0, 28, 4)]]
FIVE = {"1": "vn1", "2": "vn2", "3": "va", "4": "vc", "5": "cb"}


@pytest.fixture
def data(tmp_path):
    """A parts folder and a split: a training work of five parts (`rich`), the link answers' quartet (`linked`), a
    work of each other set and a MusicNet movement."""
    parts = tmp_path / "parts"
    works = {}
    for id, corpus_name, notes, mapping in (
            ("rich", "orchestra", RICH, FIVE), ("linked", "quartets", LINKED, dict(list(FIVE.items())[:4])),
            ("v1", "quartets", RICH, FIVE), ("t1", "quartets", RICH, FIVE), ("h1", "quartets", RICH, FIVE),
            ("mn1", "musicnet", RICH, FIVE)):
        write_parts(parts / corpus_name / f"{id}.mid", notes)
        works[id] = Work(id, corpus_name, "Someone", f"Someone/{id}", id, f"{corpus_name}/{id}.mid", mapping,
                         {}, True, {}, ())
    write_index(parts, list(works.values()))
    splits = tmp_path / "splits.json"
    sets = {"rich": "train", "linked": "train", "v1": "val", "t1": "test", "h1": "held"}
    splits.write_text(json.dumps({"rule": "made here", "test_composers": [], "works": sets}), encoding="utf-8")
    return works, dict(parts_dir=parts, splits=splits)


def test_the_same_notes_give_the_same_input_in_training_and_in_the_program(data):
    works, where = data
    work = works["rich"]
    seen = Counter()
    for seed in range(40):
        made = drawn(work, rng=random.Random(seed), **where)
        given = example(work, rng=random.Random(seed), **where)
        # The program opens the sketch's bytes and is given the same targets and the same notes fixed by hand.
        doc = parse_midi(made.midi)
        state = state_from_json({"targets": [target_to_json(target) for target in made.state.targets],
                                 "manual": {id: list(on) for id, on in made.state.manual.items()}}, doc)
        prep = prepared(doc, state)
        assert given.features.dtype == np.float32 and given.features.shape == (len(prep.notes), len(FEATURES))
        assert np.array_equal(features(prep, state), given.features), seed
        assert np.array_equal(known(prep, state), given.features[:, KNOWN]), seed
        # The tempo is scaled in the file itself: the seconds change, the ticks do not.
        original = parse_midi((where["parts_dir"] / work.file).read_bytes())
        speed = made.augment.speed
        assert doc.tempo.changes == tuple((tick, round(tempo / speed)) for tick, tempo in original.tempo.changes)
        seen.update([made.augment.layout, made.augment.overlaps or "unshaken", "drop" if made.augment.drop else "all",
                     "known" if made.state.manual else "none"])
    assert all(seen[kind] for kind in ("one", "two", "unshaken", "short", "played", "drop", "all", "known", "none"))


def test_the_same_seed_gives_the_same_example(data):
    works, where = data
    first, again = (example(works["rich"], rng=random.Random(3), **where) for _ in range(2))
    for field in ("features", "instruments", "links", "mask"):
        assert np.array_equal(getattr(first, field), getattr(again, field)), field
    other = example(works["rich"], rng=random.Random(4), **where)
    assert not (first.features.shape == other.features.shape and np.array_equal(first.features, other.features))


def test_an_example_is_made_only_from_a_training_work(data):
    works, where = data
    example(works["rich"], rng=random.Random(1), **where)
    for id, named in (("v1", "val"), ("t1", "test"), ("h1", "held")):
        with pytest.raises(ValueError, match=named):
            example(works[id], rng=random.Random(1), **where)
    with pytest.raises(ValueError, match="MusicNet"):
        example(works["mn1"], rng=random.Random(1), **where)
    # A work the split does not name: of the scores' corpora it is data not converted, of any other corpus only one
    # the guard let through (`train_works`) is taken.
    for corpus_name in ("quartets", "extra"):
        stranger = dataclasses.replace(works["rich"], id="new1", corpus=corpus_name)
        with pytest.raises(ValueError, match="train_works"):
            example(stranger, rng=random.Random(1), **where)
    # The same work in train under another corpus's name is no training work either.
    with pytest.raises(ValueError, match="train_works"):
        example(dataclasses.replace(works["rich"], corpus="extra"), rng=random.Random(1), **where)


def test_an_added_work_is_taken_only_when_the_works_train_works_gave_admit_it(tmp_path):
    given = the_data(tmp_path)
    index = {work.id: work for work in corpus.read_index(given["parts_dir"])}
    where = dict(parts_dir=given["parts_dir"], splits=given["splits"])
    works = train_works(**given)
    assert "x_new" in {work.id for work in works} and "x_k525" not in {work.id for work in works}
    # Calling train_works leaves nothing behind: without the admission the added work is refused, here too.
    with pytest.raises(ValueError, match="train_works"):
        example(index["x_new"], rng=random.Random(1), **where)
    assert len(example(index["x_new"], rng=random.Random(1), let_through=works, **where).links) > 0
    with pytest.raises(ValueError, match="train_works"):  # what the guard refused is not among them
        example(index["x_k525"], rng=random.Random(1), let_through=works, **where)
    with pytest.raises(ValueError, match="val"):  # the split decides the scores' corpora, whatever is passed
        example(index["q_val"], rng=random.Random(1), let_through=[*works, index["q_val"]], **where)


def test_a_process_of_its_own_takes_an_added_work_with_the_admission_it_is_given(tmp_path):
    # As a worker of training would: train_works once in this process, the works passed to the other.
    given = the_data(tmp_path)
    works = train_works(**given)
    added = next(work for work in works if work.id == "x_new")
    where = dict(parts_dir=given["parts_dir"], splits=given["splits"])
    with multiprocessing.get_context("spawn").Pool(1) as pool:
        made = pool.apply(example, (added,), dict(rng=random.Random(1), let_through=works, **where))
        assert np.array_equal(made.features, example(added, rng=random.Random(1), let_through=works, **where).features)
        with pytest.raises(ValueError, match="train_works"):
            pool.apply(example, (added,), dict(rng=random.Random(1), **where))


def test_a_two_track_sketch_comes_with_either_track_first(data):
    # Of one pitch in one chord, the program takes the note of the first track first: a file may have either first.
    works, where = data
    orders = Counter()
    for seed in range(12):
        made = drawn(works["rich"], rng=random.Random(seed), augment=dataclasses.replace(PLAIN, two=1.0), **where)
        names = tuple(track.name for track in made.doc.tracks)
        orders[names] += 1
        assert made.augment.lower_first == (names[0] == "Sketch lower")
        upper = {track.id for track in made.doc.tracks if track.name == "Sketch upper"}
        for note in made.prep.notes:
            played = {made.parts[track] for track in made.truth[note.id]}
            assert played <= ({"vn1", "vn2"} if note.source in upper else {"va", "vc", "cb"}), seed
    assert set(orders) == {("Sketch upper", "Sketch lower"), ("Sketch lower", "Sketch upper")}


def test_the_link_answer_is_the_previous_note_of_the_same_part(data):
    works, where = data
    made = drawn(works["linked"], rng=random.Random(1), augment=PLAIN, **where)
    given = example(works["linked"], rng=random.Random(1), augment=PLAIN, **where)
    pitches = [note.pitch for note in made.prep.notes]
    assert pitches[:10] == [76, 67, 60, 48, 74, 72, 69, 64, 71, 67]
    # Each part's first note has no note before it: no link, and that answer counts.
    assert given.links[:4].tolist() == [-1, -1, -1, -1] and given.mask[:4].tolist() == [1, 1, 1, 1]
    # The D5 both violins play follows the first violins' E5 (its first instrument's part): 3 notes back is place 3.
    assert given.links[4] == 3
    # Both violins go on from the D5; the double stop's two notes both follow it.
    assert given.links[5:8].tolist() == [0, 1, 2]
    # From a double stop the next note follows the nearer in pitch: B4 the C5 (not the E4), G4 the second's A4.
    assert given.links[8:10].tolist() == [2, 2] and given.mask[4:10].all()
    # The run's first note follows the B4; each next one the one before it.
    assert given.links[10] == 1 and (given.links[11:62] == 0).all()
    # The cello's note after its rest: the note before it is 58 notes back, beyond the 48 candidates: no answer.
    assert CANDIDATES == 48 and examples.candidate_place is candidate_place  # the program's own rule
    assert pitches[62] == 50 and given.links[62] == -1 and given.mask[62] == 0
    assert given.links.dtype == np.int64 and given.mask.dtype == np.float32


def test_the_link_answers_reach_as_far_back_as_the_candidates_asked_for(data):
    # Another number than the program's is an experiment of training only.
    works, where = data
    given = {candidates: example(works["linked"], rng=random.Random(1), augment=PLAIN, candidates=candidates,
                                 **where) for candidates in (24, 48, 96)}
    plain = example(works["linked"], rng=random.Random(1), augment=PLAIN, **where)
    assert np.array_equal(given[48].links, plain.links) and np.array_equal(given[48].mask, plain.mask)
    # The cello's note after its rest (note 62) follows its first note (note 3), at place 58: within 96, beyond 48.
    assert given[96].links[62] == 58 == 62 - 1 - 3 and given[96].mask[62] == 1
    for candidates in (24, 48):
        far = given[96].links >= candidates
        assert np.array_equal(given[candidates].links, np.where(far, -1, given[96].links)), candidates
        assert np.array_equal(given[candidates].mask, np.where(far, 0, given[96].mask)), candidates
    assert far[62] and np.array_equal(given[24].features, given[96].features)


def test_the_instruments_answer_is_every_true_instrument(data):
    works, where = data
    made = drawn(works["linked"], rng=random.Random(1), augment=PLAIN, **where)
    given = example(works["linked"], rng=random.Random(1), augment=PLAIN, **where)
    assert given.instruments.dtype == np.float32 and given.instruments.shape == (len(made.prep.notes), 5)
    assert given.instruments[4].tolist() == [1, 1, 0, 0, 0]  # the doubled D5
    assert given.instruments[0].tolist() == [1, 0, 0, 0, 0] and given.instruments[3].tolist() == [0, 0, 0, 1, 0]
    assert (given.instruments.sum(axis=1) >= 1).all()
    # Nothing is known and the targets are the formation's, in score order.
    assert [(target.id, target.instrument) for target in made.state.targets] == [
        ("t1", "vn1"), ("t2", "vn2"), ("t3", "va"), ("t4", "vc")]
    assert not made.state.manual and given.features[:, FEATURES.index("unknown")].all()


def test_a_dropped_instrument_leaves_its_notes_and_its_target_out(data):
    works, where = data
    for seed in range(6):
        made = drawn(works["rich"], rng=random.Random(seed), augment=dataclasses.replace(PLAIN, drop=1.0), **where)
        gone = made.augment.drop
        assert gone in STRINGS
        assert gone not in {target.instrument for target in made.state.targets}
        assert gone not in made.parts.values()
        assert not any(gone in {made.parts[track] for track in made.truth[note.id]} for note in made.prep.notes)
        given = example(works["rich"], rng=random.Random(seed), augment=dataclasses.replace(PLAIN, drop=1.0), **where)
        assert given.features[0, FEATURES.index(f"formation_{gone}")] == 0
        assert not given.instruments[:, STRINGS.index(gone)].any()


def test_notes_known_are_fixed_by_hand_on_the_targets_of_their_true_instruments(data):
    works, where = data
    fixed = 0
    for seed in range(10):
        made = drawn(works["rich"], rng=random.Random(seed), augment=dataclasses.replace(PLAIN, known=0.5), **where)
        targets = {target.id: target.instrument for target in made.state.targets}
        n = len(made.prep.notes)
        assert len(made.state.manual) == round(made.augment.known * n) and made.augment.known <= 0.5
        for id, on in made.state.manual.items():
            assert sorted(targets[target] for target in on) == sorted({made.parts[t] for t in made.truth[id]})
        given = example(works["rich"], rng=random.Random(seed), augment=dataclasses.replace(PLAIN, known=0.5), **where)
        rows = [note.id in made.state.manual for note in made.prep.notes]
        assert np.array_equal(given.features[rows][:, KNOWN], given.instruments[rows])
        fixed += len(made.state.manual)
    assert fixed > 0


def test_the_augmentation_is_drawn_in_its_proportions():
    rng = random.Random(7)
    quartet = ("vn1", "vn2", "va", "vc")
    drawn_ = [augmentation(rng, quartet) for _ in range(4000)]
    assert AUGMENT == Augment()
    assert all(0.8 <= a.speed <= 1.2 for a in drawn_) and abs(np.mean([a.speed for a in drawn_]) - 1.0) < 0.01

    def share(test):
        return sum(1 for a in drawn_ if test(a)) / len(drawn_)

    assert abs(share(lambda a: a.layout == "two") - 0.3) <= 0.03
    assert abs(share(lambda a: a.lower_first) - 0.15) <= 0.03 and not any(a.lower_first for a in drawn_
                                                                           if a.layout == "one")
    assert abs(share(lambda a: a.overlaps is None) - 0.2) <= 0.03
    assert abs(share(lambda a: a.overlaps == "short") - 0.2) <= 0.03
    assert abs(share(lambda a: a.overlaps == "played") - 0.6) <= 0.03
    assert abs(share(lambda a: a.drop is None) - 0.6) <= 0.03 and all(a.drop in (None, *quartet) for a in drawn_)
    assert all(0 <= a.known <= 0.10 for a in drawn_) and abs(np.mean([a.known for a in drawn_]) - 0.05) < 0.005
    assert all((a.seed is None) == (a.overlaps is None) for a in drawn_)
    assert len({a.seed for a in drawn_ if a.seed is not None}) > 3000  # a new seed each time
    # A formation of one instrument keeps it.
    assert all(augmentation(rng, ("vn1",)).drop is None for _ in range(200))
