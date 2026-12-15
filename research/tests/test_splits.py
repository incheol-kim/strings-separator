"""The split of the works into training, validation and test: on small works made here, and the frozen file."""

import dataclasses
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

import pytest

import make_splits
from lab.corpus import Incomplete, Work, write_index
from lab.splits import RULE, check_fit, chosen_composers, split

HERE = Path(__file__).resolve().parent.parent
NAMED = ("Orch, Middle",)
ALWAYS = ("sq20428156", "sq10675759", "sq8885439", "sq11738245")


def a_work(id, composer, notes, *, corpus="quartets", work=None, parts=None) -> Work:
    return Work(id=id, corpus=corpus, composer=composer, work=work or f"{composer}/{id}", title=id,
                file=f"{corpus}/{id}.mid", parts=parts or {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"},
                notes={"vn1": notes}, tempo_stated=True, left_out={}, flags=())


def sha(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16)


def composers_by_hash(names):
    return sorted(names, key=lambda name: hashlib.sha256(name.encode("utf-8")).hexdigest())


def a_corpus():
    """Twelve quartet composers of 100 notes (8.3% each would pass no 4% rule, so a big one is added), a few
    works each, and an orchestra of three composers."""
    works = []
    for number in range(40):
        name = f"Composer{number:02d}, A"
        for piece in range(3):
            works.append(a_work(f"sq{number}_{piece}", name, 10))
    works.append(a_work("sq_big_1", "Big, Composer", 400))
    works.append(a_work("sq_big_2", "Big, Composer", 400))
    works.append(a_work("o1", "Orch, Large", 300, corpus="orchestra"))
    works.append(a_work("o2", "Orch, Middle", 150, corpus="orchestra"))
    works.append(a_work("o3", "Orch, Small", 20, corpus="orchestra"))
    return works


def test_every_work_is_in_one_set():
    works = a_corpus()
    result = split(works, always_test=(), held=(), test_composers=NAMED)
    assert set(result) == {w.id for w in works}
    assert set(result.values()) <= {"train", "val", "test", "held"}


def test_movements_of_a_work_stay_together():
    works = [a_work(f"m{n}", "Dvorak, A", 10, work="Dvorak/Quartet") for n in range(5)]
    works += [a_work(f"x{n}", "Other, B", 10, work=f"Other/{n // 2}") for n in range(30)]
    result = split(works, always_test=(), held=())
    assert len({result[f"m{n}"] for n in range(5)}) == 1
    # one movement named always-test or held takes the whole work with it
    assert set(split(works, always_test=("m2",), held=()).values()) >= {"test"}
    together = split(works, always_test=("m2",), held=())
    assert {together[f"m{n}"] for n in range(5)} == {"test"}
    together = split(works, always_test=(), held=("m3",))
    assert {together[f"m{n}"] for n in range(5)} == {"held"}
    both = split(works, always_test=("m0",), held=("m1",))
    assert {both[f"m{n}"] for n in range(5)} == {"test"}


def test_a_test_composer_is_nowhere_else():
    works = a_corpus()
    chosen = chosen_composers(works, NAMED)
    assert chosen
    result = split(works, always_test=(), held=(), test_composers=NAMED)
    for work in works:
        if work.composer in chosen:
            assert result[work.id] == "test"
        else:
            assert result[work.id] != "test"


def test_held_and_always_test_win():
    works = a_corpus()
    chosen = chosen_composers(works, NAMED)
    outside = next(w for w in works if w.composer not in chosen and w.corpus == "quartets")
    inside = next(w for w in works if w.composer in chosen and w.corpus == "quartets")
    result = split(works, always_test=(outside.id,), held=(inside.id, outside.id), test_composers=NAMED)
    assert result[inside.id] == "held"
    assert result[outside.id] == "test"


def hash_first(count):
    """`count` made-up names, the ones with the smallest SHA-256 first."""
    return composers_by_hash([f"Name{n:03d}, X" for n in range(count + 40)])[:count]


def test_big_composers_stay_in_training():
    # the composer who comes first in the hash walk has 4.1% of the quartets' notes: passed over, not chosen
    names = hash_first(94)
    works = [a_work("big", names[0], 41), a_work("exact", names[1], 40)]
    works += [a_work(f"s{n}", name, 10) for n, name in enumerate(names[2:-1])]
    works.append(a_work("last", names[-1], 9))
    assert sum(sum(w.notes.values()) for w in works) == 1000
    chosen = chosen_composers(works)
    assert names[0] not in chosen
    assert split(works, always_test=(), held=())["big"] != "test"


def test_a_composer_at_exactly_four_percent_is_allowed_and_one_over_is_not():
    names = hash_first(94)
    works = [a_work("big", names[0], 41), a_work("exact", names[1], 40)]
    works += [a_work(f"s{n}", name, 10) for n, name in enumerate(names[2:-1])]
    works.append(a_work("last", names[-1], 9))
    chosen = chosen_composers(works)
    assert names[1] in chosen and names[0] not in chosen
    # the walk went on past the passed-over one: 40 + 6 composers of 10 reach 100 of 1000
    assert chosen == tuple(sorted([names[1], *names[2:8]]))


def test_the_rule_in_words_counts_the_quartets_only_and_is_the_one_in_the_file():
    assert "every work of both corpora" not in RULE
    assert "every quartets work" in RULE
    assert "ascending" in RULE and "at most 4%" in RULE and "reached 10%" in RULE
    frozen = json.loads((HERE / "splits.json").read_text(encoding="utf-8"))
    assert frozen["rule"] == RULE


def test_the_quartet_composers_are_taken_in_the_order_of_their_hash_until_a_tenth():
    works = [w for w in a_corpus() if w.corpus == "quartets"]
    total = sum(sum(w.notes.values()) for w in works)
    chosen = chosen_composers(works)
    order = [name for name in composers_by_hash({w.composer for w in works}) if name != "Big, Composer"]
    notes = {name: sum(sum(w.notes.values()) for w in works if w.composer == name) for name in order}
    expected, got = [], 0
    for name in order:
        if got * 10 >= total:
            break
        expected.append(name)
        got += notes[name]
    assert chosen == tuple(sorted(expected))
    assert got * 10 >= total and (got - notes[expected[-1]]) * 10 < total


def test_named_test_composers_are_test_in_both_corpora():
    works = [a_work(f"q{n}", f"Q{n:02d}, A", 10) for n in range(30)]
    works += [a_work("qb", "Both, A", 20), a_work("ob", "Both, A", 100, corpus="orchestra", work="Both/Sym"),
              a_work("o2", "Other, A", 900, corpus="orchestra")]
    result = split(works, always_test=(), held=(), test_composers=("Both, A",))
    assert result["qb"] == "test" and result["ob"] == "test" and result["o2"] != "test"
    # his 20 notes count toward the tenth of 320: the walk adds composers (10 each) until 32 are reached
    chosen = chosen_composers(works, ("Both, A",))
    assert "Both, A" in chosen and len(chosen) == 3
    assert chosen_composers(works) != chosen


def test_a_misspelt_test_composer_is_an_error():
    with pytest.raises(ValueError, match="Bruckner, Anon"):
        split(a_corpus(), always_test=(), held=(), test_composers=("Bruckner, Anon",))


def test_the_same_works_give_the_same_split():
    works = a_corpus()
    shuffled = list(works)
    random.Random(7).shuffle(shuffled)
    assert split(works, always_test=ALWAYS, held=("sq3_1",), test_composers=NAMED) == split(
        shuffled, always_test=ALWAYS, held=("sq3_1",), test_composers=NAMED)
    assert chosen_composers(works, NAMED) == chosen_composers(shuffled, NAMED)


def test_the_rest_goes_by_the_hash_of_the_work():
    works = a_corpus()
    chosen = chosen_composers(works, NAMED)
    result = split(works, always_test=(), held=(), test_composers=NAMED)
    for work in works:
        if work.composer in chosen:
            continue
        digest = int(hashlib.sha256(work.work.encode("utf-8")).hexdigest()[:8], 16)
        assert result[work.id] == ("val" if digest % 10 == 0 else "train")


def test_musicnet_rows_are_refused():
    with pytest.raises(ValueError, match="musicnet"):
        split([a_work("mn1", "X, Y", 10, corpus="musicnet")], always_test=(), held=())


def test_the_split_in_the_repository_holds():
    frozen = json.loads((HERE / "splits.json").read_text(encoding="utf-8"))
    assert list(frozen) == ["rule", "test_composers", "works"]
    works = frozen["works"]
    for id in ALWAYS:
        assert works[id] == "test"
    table = json.loads((HERE / "tables" / "musicnet.json").read_text(encoding="utf-8"))
    held = {id for ids in table["works"].values() for id in ids} - set(ALWAYS)
    assert held and all(works.get(id) == "held" for id in held)
    assert frozen["test_composers"] and frozen["test_composers"] == sorted(frozen["test_composers"])
    assert "Bach, Johann Sebastian" not in frozen["test_composers"]
    assert {"Bruckner, Anton", "Beach, Amy"} <= set(frozen["test_composers"])
    assert not any(where == "test" for id, where in works.items() if id.startswith("Bach_"))
    assert all(where == "test" for id, where in works.items() if id.startswith(("Beach_", "Bruckner_")))
    assert {where for id, where in works.items() if id.startswith(("Beach_", "Bruckner_"))} == {"test"}
    assert list(works) == sorted(works)
    assert set(works.values()) <= {"train", "val", "test", "held"}


def test_the_committed_split_is_the_one_every_score_rests_on():
    # The file, not the rule, is the contract: the rule over a later index (a reader fixed, a file fetched again)
    # may give another split, and it is not to be made again to fit. The SHA-256 is of the canonical JSON of the
    # works (keys sorted, no blanks, UTF-8). Changing it means that every earlier score is no longer comparable
    # with the next, and it needs the owner's word.
    frozen = json.loads((HERE / "splits.json").read_text(encoding="utf-8"))
    works = frozen["works"]
    assert Counter(works.values()) == {"train": 212, "val": 27, "test": 29, "held": 19}
    assert frozen["test_composers"] == [
        "Andrée, Elfrida", "Arriaga, Juan Crisóstomo de", "Beach, Amy", "Borodin, Alexander", "Bridge, Frank",
        "Bruckner, Anton", "Busoni, Ferruccio", "Fauré, Gabriel", "Franck, César", "Glazunov, Alexander",
        "Lalo, Edouard", "Moeran, Ernest John", "Suk, Josef"]
    canonical = json.dumps(works, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == "0d21f2a56b20d3443e93a7f8eadbe94bebc5db6870a3b6f19ae7fec29c74cb70"


# --- the index against the split, and the command that makes the split -------------------------------------------


def few_works():
    """Thirty quartet composers of one work of 10 notes, a work MusicNet holds, and the two orchestral test
    composers make_splits.py names."""
    works = [a_work(f"sq{n}", f"Composer{n:02d}, A", 10) for n in range(30)]
    return works + [a_work("sq_held", "Held, One", 10), a_work("or_beach", "Beach, Amy", 10, corpus="orchestra"),
                    a_work("or_bruckner", "Bruckner, Anton", 10, corpus="orchestra")]


def test_an_index_that_does_not_fit_the_split_is_refused_with_the_likely_cause_first():
    works = few_works() + [a_work("mn1", "X, Y", 10, corpus="musicnet")]  # MusicNet is no part of the split
    splits = {work.id: "train" for work in works if work.corpus != "musicnet"}
    check_fit(works, splits)
    for id in [f"sq{n}" for n in range(12)]:
        del splits[id]
    splits["sq_gone"] = "test"
    with pytest.raises(Incomplete) as raised:
        check_fit(works, splits)
    said = str(raised.value)
    assert said.index("fetch_data.py --check") < said.index("convert_scores.py") < said.index("sq0")
    assert "In the index but not in the split: sq0, sq1, sq10, sq11, sq2 (and 7 more)" in said
    assert "In the split but not in the index: sq_gone." in said
    assert "make_splits" not in said


def paths_for_make_splits(tmp_path, works):
    parts = tmp_path / "parts"
    write_index(parts, works)
    table = tmp_path / "musicnet.json"
    table.write_text(json.dumps({"parts": {}, "works": {"Held|Quartet": ["sq_held"]}, "left_out": {}}),
                     encoding="utf-8")
    return dict(parts_dir=parts, table_file=table, splits_file=tmp_path / "splits.json")


def made_by_the_rule(works):
    named = make_splits.ORCHESTRA_TEST_COMPOSERS
    return (split(works, always_test=make_splits.ALWAYS_TEST, held=("sq_held",), test_composers=named),
            chosen_composers(works, named))


def test_make_splits_help_writes_nothing(tmp_path, capsys):
    paths = paths_for_make_splits(tmp_path, few_works())
    with pytest.raises(SystemExit) as raised:
        make_splits.main(["--help"], **paths)
    assert raised.value.code == 0 and "--force" in capsys.readouterr().out
    assert not paths["splits_file"].exists()


def test_make_splits_writes_the_split_where_there_is_none_and_nothing_when_it_is_the_same(tmp_path, capsys):
    works = few_works()
    paths = paths_for_make_splits(tmp_path, works)
    assert make_splits.main([], **paths) == 0
    written = json.loads(paths["splits_file"].read_text(encoding="utf-8"))
    where, composers = made_by_the_rule(works)
    assert written == {"rule": RULE, "test_composers": list(composers), "works": dict(sorted(where.items()))}
    capsys.readouterr()
    before = paths["splits_file"].read_bytes(), paths["splits_file"].stat().st_mtime_ns
    assert make_splits.main([], **paths) == 0
    assert "the same" in capsys.readouterr().out
    assert (paths["splits_file"].read_bytes(), paths["splits_file"].stat().st_mtime_ns) == before


def test_make_splits_refuses_another_split_and_says_what_would_move(tmp_path, capsys):
    works = few_works()
    paths = paths_for_make_splits(tmp_path, works)
    make_splits.main([], **paths)
    kept = paths["splits_file"].read_bytes()
    old, old_composers = made_by_the_rule(works)
    # A test composer's quartet grows past 4% of the quartets' notes, so the walk passes him over and takes
    # another; and a work of the index is gone.
    grown = next(work for work in works if work.composer in old_composers and work.corpus == "quartets")
    changed = [dataclasses.replace(work, notes={"vn1": 30}) if work is grown else work
               for work in works if work.id != "sq29"]
    write_index(paths["parts_dir"], changed)
    new, new_composers = made_by_the_rule(changed)
    capsys.readouterr()
    assert make_splits.main([], **paths) == 1
    said = capsys.readouterr().out
    assert paths["splits_file"].read_bytes() == kept
    moved = sorted(id for id in new if new[id] != old.get(id))
    assert moved and all(f"{id}: {old[id]} -> {new[id]}" in said for id in moved)
    assert f"sq29: {old['sq29']} -> (not in the index)" in said
    assert f"- {grown.composer}" in said
    assert all(f"+ {name}" in said for name in set(new_composers) - set(old_composers))
    assert "contract" in said and "fetch_data.py --check" in said and "--force" in said
    assert make_splits.main(["--force"], **paths) == 0
    assert json.loads(paths["splits_file"].read_text(encoding="utf-8"))["works"] == dict(sorted(new.items()))


def test_make_splits_without_the_parts_files_says_how_to_make_them(tmp_path, capsys):
    paths = paths_for_make_splits(tmp_path, few_works())
    (paths["parts_dir"] / "index.json").unlink()
    assert make_splits.main([], **paths) == 1
    assert "convert_scores.py" in capsys.readouterr().out
    assert not paths["splits_file"].exists()
