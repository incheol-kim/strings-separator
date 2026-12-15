"""Measures on the validation works how well doubling chooses the phrases a resting track plays along with another, by
the rules' condition alone and with the trained network's test added to it; fits the network's threshold; and writes
it into the model's description when the two together do better.

    uv run python fit_doubling.py [--model ../models/separator.onnx] [--workers N] [--check]

1. The placements (`placements`): the four sketches of every validation work (`VARIANTS_MEASURED`: one, two, human and
   played), each with a target for each instrument of its answer (the formation, as the score sheet makes it), divisi
   1 and the piece's doubling on, placed once by the search of the program's engine of the model (`decode` with the
   model's weights and centres and the network's scores of the sketch, `fit_rules.scored`); then doubled
   (`doubling.doubled`) by the rules' condition (loud, or in a weak register) and by the rules' condition with the
   network's test at each threshold of THRESHOLDS (0.05 to 5 nats). The search's placement and every other condition
   of doubling are the same in each: only the fifth condition differs. This is what the program renders with the
   piece's doubling on (a test holds it to `separate`).
   For information only, outside the choice: doubling with no fifth condition, and with the network's test alone at
   each threshold. The program has neither: they are doubling with every note given one velocity first, so that every
   phrase is as loud as the median and passes the rules' test (`one_velocity`).
2. The measure: a note of the answer is doubled in the answer when two or more of its formation's instruments play it,
   and guessed doubled when it is on two or more of the string tracks (`doubling_counts`). Precision, recall and F1 of
   that come from the counts of a variant's files added up; the mean of the four variants' F1 is what is compared, as
   an exact fraction.
3. The choice (`choose`): the threshold at which the rules' condition with the network's test has the highest mean F1,
   the smaller of two as high. The two together win when their mean F1 there is higher than the rules' condition
   alone. Then the description gets "doubling": the threshold and the record of the fit; else it has none (one
   written before is taken out), and the engine of the model doubles by the rules' condition alone. Only that key
   changes: the description's other fields stay as they are, byte for byte (a description not written as the export
   and the fits write it, which would move them, is refused before anything is measured; `--check`, which writes
   nothing, reads it all the same). The network's test alone
   is given its own best threshold of the same sweep, the same way, for the table.
4. It writes runs/doubling/val.json (each variant's counts and numbers, for the rules and for every threshold, the rows
   for information, and the choice) and prints the table. For information it gives accuracy too (a note is right when
   one of the tracks it is on is one of its instruments, so doubling raises it: not the measure here) and the search's
   link F1 (the sheet counts links by each note's first track, which doubling does not change). No clock and no path:
   the same data, model and code give the same bytes, whatever the number of workers.

`--check` measures again and says whether the description's doubling is what the measure gives (exit status 1 when it
is not); it writes nothing.

Nothing here looks at the test sets, MusicNet or the program's test pieces.
"""

import argparse
import dataclasses
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path
from typing import Callable, Mapping, Sequence

import fit_rules
from evaluate import count
from fit_rules import Unusable, scored, usable
from lab.baselines import answers, program_state
from lab.corpus import Incomplete, read_index
from lab.metrics import accuracy
from lab.splits import check_fit, read_split
from strings_separator.separate import model as program_model
from strings_separator.separate.decode import decode
from strings_separator.separate.doubling import doubled
from strings_separator.separate.prepare import Prepared
from strings_separator.separate.model import Model, Scores
from strings_separator.separate.rules import Weights

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SPLITS = HERE / "splits.json"
RUNS = HERE / "runs"
MODEL = program_model.MODEL_FILE

VARIANTS_MEASURED = ("one", "two", "human", "played")
# The thresholds tried, in nats of the network's mean -log p: 0.05 to 5 by 0.05 (a mean p from about 0.95 down to
# 0.007; 0.69 is a mean p of one half).
THRESHOLDS = tuple(round(0.05 * k, 2) for k in range(1, 101))
UNITS = ("precision (both / guessed), recall (both / doubled), f1 and the shares (guessed / notes, doubled / notes) "
         "are percentages to one decimal place, from the counts of the variant's files added up: doubled counts the "
         "notes of the answer two or more of their formation's instruments play, guessed those on two or more string "
         "tracks, both those that are both; mean_f1 is the mean of the four variants' F1, to two decimal places (the "
         "choice compares it exactly); accuracy (a note right when one of the tracks it is on is one of its "
         "instruments) rises with every note put on more tracks, so it is not the measure here; link_f1 is the "
         "search's, by each note's first track, which doubling does not change")


# --- the measure --------------------------------------------------------------------------------------------------


def doubling_counts(truth: Mapping[str, frozenset[str]], placement: Mapping[str, tuple[str, ...]],
                    other: str) -> tuple[int, int, int]:
    """(notes of the answer doubled in it, those guessed doubled, those both): doubled in the answer is two or more of
    its instruments, guessed doubled is on two or more tracks that are not `other`. A note the answer does not hold
    counts nowhere."""
    true = guessed = both = 0
    for id, instruments in truth.items():
        is_true = len(instruments) >= 2
        is_guessed = sum(1 for track in placement.get(id, ()) if track != other) >= 2
        true += is_true
        guessed += is_guessed
        both += is_true and is_guessed
    return true, guessed, both


def one_velocity(prep: Prepared) -> Prepared:
    """The notes of `prep` with one velocity: every phrase is then as loud as the median, so the rules' test of
    condition 5 holds of every phrase and what is left of it is the network's test, if any."""
    return dataclasses.replace(prep, notes=tuple(dataclasses.replace(note, velocity=64) for note in prep.notes))


def placements(sketch, weights: Weights, centres: Mapping[str, float], given: Scores,
               thresholds: Sequence[float]) -> dict:
    """The placements of a sketch (`fit_rules._sketch`) by the engine of the model with these weights, centres and
    network's scores, the piece's doubling on, as `separate` gives them (a note that found no seat on the other track):
    the search's alone ("alone"), with doubling by the rules' condition ("rules") and by the rules' condition with the
    network's test at each threshold ("rules_and_network"); and, for information, with doubling by no fifth condition
    ("none") and by the network's test alone at each threshold ("network")."""
    state = dataclasses.replace(program_state(sketch.doc, sketch.formation, 1), doubling=True)
    decoded = decode(sketch.prep, state, weights=weights, centres=centres, scores=given)
    other = sketch.targets[-1].id
    found, alike = decoded.placement, one_velocity(sketch.prep)

    def whole(placed: Mapping[str, tuple[str, ...]]) -> dict:
        return {note.id: (other,) if note.id in decoded.reasons else placed[note.id] for note in sketch.prep.notes}

    return {"alone": whole(found), "rules": whole(doubled(sketch.prep, state, found)),
            "rules_and_network": [whole(doubled(sketch.prep, state, found, scores=given, threshold=threshold))
                                  for threshold in thresholds],
            "none": whole(doubled(alike, state, found)),
            "network": [whole(doubled(alike, state, found, scores=given, threshold=threshold))
                        for threshold in thresholds]}


# The conditions measured, each a placement or a placement for each threshold (`placements`).
_ONE = ("rules", "none")
_SWEPT = ("rules_and_network", "network")


def _measured(job: tuple) -> dict:
    """The counts of one sketch: its notes, those doubled in the answer, those placed right and the links of the
    search alone; and for each condition (of each threshold), [guessed doubled, both, right]."""
    data_dir, work, variant, weights, centres, given, thresholds = job
    sketch = fit_rules._sketch(data_dir, work, variant)
    found = placements(sketch, weights, centres, given, thresholds)
    other = sketch.targets[-1].id
    guess, where = answers(sketch.targets, found["alone"])
    counted = count(sketch.times, sketch.truth, sketch.tracks, guess, where)
    true, _, _ = doubling_counts(sketch.truth, found["alone"], other)

    def of(placement: Mapping[str, tuple[str, ...]]) -> list[int]:
        _, guessed, both = doubling_counts(sketch.truth, placement, other)
        right, _ = accuracy(sketch.truth, answers(sketch.targets, placement)[0])
        return [guessed, both, right]

    return {"notes": counted["notes"], "doubled": true, "right": counted["right"],
            "true_links": counted["true_links"], "guessed_links": counted["guessed_links"],
            "both_links": counted["both_links"], **{name: of(found[name]) for name in _ONE},
            **{name: [of(placed) for placed in found[name]] for name in _SWEPT}}


def _percent(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def f1_of(true: int, guessed: int, both: int) -> Fraction:
    """The F1 of guessed against true, exactly: 2 both / (true + guessed)."""
    return Fraction(2 * both, true + guessed) if true + guessed else Fraction(0)


def _row(notes: int, true: int, guessed: int, both: int, right: int) -> dict:
    return {"notes": notes, "doubled": true, "guessed": guessed, "both": both,
            "precision": _percent(both, guessed), "recall": _percent(both, true),
            "f1": round(100 * float(f1_of(true, guessed, both)), 1),
            "doubled_share": _percent(true, notes), "guessed_share": _percent(guessed, notes), "right": right,
            "accuracy": _percent(right, notes)}


def _mean(f1s: Mapping[str, Fraction]) -> Fraction:
    return sum(f1s.values(), Fraction(0)) / len(f1s)


def choose(rules_f1: Mapping[str, Fraction], sweep: Sequence[Mapping[str, Fraction]]
           ) -> tuple[int, Fraction, Fraction, bool]:
    """The place in the sweep of the best threshold (the highest mean F1 of the variants, the first of two as high), its
    mean F1, the rules' mean F1, and whether the network's condition wins there (higher than the rules')."""
    means = [_mean(f1s) for f1s in sweep]
    best = max(means)
    place = means.index(best)
    return place, best, _mean(rules_f1), best > _mean(rules_f1)


def measure(data_dir: Path, splits: Mapping[str, str], model: Model, *, workers: int,
            thresholds: Sequence[float] = THRESHOLDS, say: Callable[[str], None] = lambda line: None) -> dict:
    """Steps 1 to 3 of the module's account on the validation works, with the network of `model` (its weights and
    centres weigh the search): the sheet that runs/doubling/val.json holds. The network's scores are made here, in this
    process, once for each sketch, and given to the workers with each job; the counts are added in the order of the
    jobs, so that the sheet does not depend on the number of workers."""
    works = read_index(data_dir / "parts")
    check_fit(works, splits)
    chosen = sorted((work for work in works if splits.get(work.id) == "val"), key=lambda work: work.id)
    jobs = [(work, variant) for variant in VARIANTS_MEASURED for work in chosen]
    try:
        given = []
        for place, (work, variant) in enumerate(jobs, 1):
            sketch = fit_rules._sketch(data_dir, work, variant)
            given.append(scored(model, sketch, {}))
            say(f"[{place}/{len(jobs)}] the network's scores of the {variant} sketch of {work.id}: "
                f"{len(sketch.prep.notes):,} notes")
        order = sorted(range(len(jobs)), key=lambda job: -len(given[job].instrument))  # the largest first
        tasks = [(data_dir, *jobs[job], model.weights, dict(model.centres), given[job], tuple(thresholds))
                 for job in order]
        if workers > 1:
            with ProcessPoolExecutor(workers) as pool:
                results = list(pool.map(_measured, tasks))
        else:
            results = [_measured(task) for task in tasks]
    finally:
        fit_rules._LOADED.clear()
    by_job = dict(zip(order, results))
    sums = {}
    for variant in VARIANTS_MEASURED:
        files = [by_job[job] for job in range(len(jobs)) if jobs[job][1] == variant]
        total = {key: sum(found[key] for found in files)
                 for key in ("notes", "doubled", "right", "true_links", "guessed_links", "both_links")}
        for name in _ONE:
            total[name] = [sum(found[name][k] for found in files) for k in range(3)]
        for name in _SWEPT:
            total[name] = [[sum(found[name][t][k] for found in files) for k in range(3)]
                           for t in range(len(thresholds))]
        sums[variant] = total
    return _sheet(sums, model, thresholds, len({work.work for work in chosen}), len(chosen))


def _sheet(sums: Mapping[str, dict], model: Model, thresholds: Sequence[float], works: int, files: int) -> dict:
    """The sheet of the counts of each variant added up."""
    def condition(counts_of: Callable[[dict], list[int]]) -> tuple[dict, dict]:
        rows, f1s = {}, {}
        for variant, total in sums.items():
            guessed, both, right = counts_of(total)
            rows[variant] = _row(total["notes"], total["doubled"], guessed, both, right)
            f1s[variant] = f1_of(total["doubled"], guessed, both)
        return rows, f1s

    def percent(f1: Fraction) -> float:
        return round(100 * float(f1), 2)

    rules_rows, rules_f1 = condition(lambda total: total["rules"])
    none_rows, none_f1 = condition(lambda total: total["none"])
    sweep = [condition(lambda total, t=t: total["rules_and_network"][t]) for t in range(len(thresholds))]
    lone = [condition(lambda total, t=t: total["network"][t]) for t in range(len(thresholds))]
    place, best, rules_mean, wins = choose(rules_f1, [f1s for _, f1s in sweep])
    lone_place, lone_best, _, _ = choose(rules_f1, [f1s for _, f1s in lone])
    alone = {}
    for variant, total in sums.items():
        links = f1_of(total["true_links"], total["guessed_links"], total["both_links"])
        alone[variant] = {"notes": total["notes"], "doubled": total["doubled"], "right": total["right"],
                          "accuracy": _percent(total["right"], total["notes"]),
                          "link_f1": round(100 * float(links), 1)}
    return {"model": hashlib.sha256(model.path.read_bytes()).hexdigest(), "weights": dataclasses.asdict(model.weights),
            "set": "val", "works": works, "files": files, "variants": list(VARIANTS_MEASURED), "divisi": 1,
            "units": UNITS, "thresholds": list(thresholds), "search": alone,
            "rules": {"variants": rules_rows, "mean_f1": percent(rules_mean)},
            "rules_and_network": [{"threshold": threshold, "variants": rows, "mean_f1": percent(_mean(f1s))}
                                  for threshold, (rows, f1s) in zip(thresholds, sweep)],
            "network": {"chosen": thresholds[lone_place], "mean_f1": percent(lone_best),
                        "variants": lone[lone_place][0],
                        "sweep": [{"threshold": threshold, "mean_f1": percent(_mean(f1s))}
                                  for threshold, (_, f1s) in zip(thresholds, lone)]},
            "none": {"variants": none_rows, "mean_f1": percent(_mean(none_f1))},
            "chosen": thresholds[place], "mean_f1": percent(best),
            "verdict": "rules_and_network" if wins else "rules"}


def entry_of(sheet: Mapping) -> dict | None:
    """What the model's description holds of doubling after this measure: the threshold and the record of its fit when
    the rules' condition with the network's test won, else nothing."""
    if sheet["verdict"] != "rules_and_network":
        return None
    return {"threshold": sheet["chosen"], "fitted_on": sheet["set"], "variants": list(sheet["variants"]),
            "f1": sheet["mean_f1"], "rule_f1": sheet["rules"]["mean_f1"]}


# --- the table ------------------------------------------------------------------------------------------------------


_LINE = "{:<20} {:<7} {:>8} {:>8} {:>8} {:>9} {:>7} {:>6} {:>9}"


def table(sheet: Mapping) -> str:
    """The sheet as a person reads it: the rules' condition, with the network's test at the threshold chosen and, for
    information, the network's test alone at its own and no fifth condition, each variant; the sweeps' mean F1; the
    search alone; the verdict."""
    chosen = next(row for row in sheet["rules_and_network"] if row["threshold"] == sheet["chosen"])
    lone = sheet["network"]
    lines = [f"doubling on the validation works ({sheet['works']} works, {sheet['files']} files): the engine of the "
             "model's placement, divisi 1, the piece's doubling on; a note doubled in the answer when two or more of "
             "its instruments play it, guessed doubled when it is on two or more string tracks; in %",
             _LINE.format("condition", "variant", "notes", "doubled", "guessed", "precision", "recall", "F1",
                          "accuracy*")]
    for name, rows in (("rules", sheet["rules"]["variants"]),
                       (f"rules, net < {sheet['chosen']:.2f}", chosen["variants"]),
                       (f"(net < {lone['chosen']:.2f})", lone["variants"]),
                       ("(no fifth)", sheet["none"]["variants"])):
        for variant, row in rows.items():
            lines.append(_LINE.format(name, variant, f"{row['notes']:,}", f"{row['doubled']:,}", f"{row['guessed']:,}",
                                      f"{row['precision']:.1f}", f"{row['recall']:.1f}", f"{row['f1']:.1f}",
                                      f"{row['accuracy']:.1f}"))
    lines += ["", f"mean F1 of the four variants: the rules' condition {sheet['rules']['mean_f1']:.2f}; with the "
                  f"network's test {sheet['mean_f1']:.2f} at {sheet['chosen']:.2f} (the best of "
                  f"{len(sheet['thresholds'])} thresholds, {sheet['thresholds'][0]:g} to {sheet['thresholds'][-1]:g})",
              f"for information, outside the choice: the network's test alone {lone['mean_f1']:.2f} at "
              f"{lone['chosen']:.2f}; no fifth condition {sheet['none']['mean_f1']:.2f}",
              "the sweep of the rules' condition with the network's test (threshold: mean F1):",
              *_sweep_lines(sheet["rules_and_network"]),
              "the sweep of the network's test alone (for information):",
              *_sweep_lines(lone["sweep"]),
              "the search alone (no doubling): " + ", ".join(
                  f"{variant} accuracy {row['accuracy']:.1f}, link F1 {row['link_f1']:.1f}"
                  for variant, row in sheet["search"].items()),
              "* accuracy counts a note right when one of the tracks it is on is one of its instruments, so doubling "
              "raises it: not the measure here",
              "verdict: " + (f"the rules' condition with the network's test, threshold {sheet['chosen']:.2f}"
                             if sheet["verdict"] == "rules_and_network"
                             else "the rules' condition alone (the network's test adds nothing better)")]
    return "\n".join(lines)


def _sweep_lines(rows: Sequence[Mapping]) -> list[str]:
    return ["  " + ", ".join(f"{row['threshold']:.2f}: {row['mean_f1']:.2f}" for row in rows[at:at + 10])
            for at in range(0, len(rows), 10)]


# --- the description --------------------------------------------------------------------------------------------------


def _text(data: Mapping) -> bytes:
    """A description as the export and the fits write it."""
    return (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def fitted_model(model_file: Path, *, to_write: bool = True) -> Model:
    """The model at `model_file` as the program reads it, with the weights of its search, and (`to_write`: its
    description is to be written) its description written as the export and the fits write it; Unusable when not."""
    found = usable(model_file)
    if found.weights is None:
        raise Unusable(f"The model {model_file.name} has no weights of its search yet: fit them first "
                       "(fit_rules.py --engine model).")
    described = model_file.with_suffix(".json")
    data = described.read_bytes()
    if to_write and _text(json.loads(data)) != data:
        raise Unusable(f"{described.name} is not written as the export and the fits write it: its other fields would "
                       "move, so nothing is written.")
    return found


def _describe(model_file: Path, entry: dict | None) -> None:
    """Writes `entry` as the description's doubling (takes it out for None), its other fields as they were."""
    described = model_file.with_suffix(".json")
    data = {key: value for key, value in json.loads(described.read_bytes()).items() if key != "doubling"}
    if entry is not None:
        data["doubling"] = entry
    passing = described.with_name(described.name + ".partial")
    passing.write_bytes(_text(data))
    passing.replace(described)
    program_model.forget()  # what this process read of the model is no longer its description


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    passing = path.with_name(path.name + ".partial")
    passing.write_bytes(_text(data))
    passing.replace(path)


def fit(data_dir: Path, splits: Mapping[str, str], model_file: Path, *, workers: int,
        thresholds: Sequence[float] = THRESHOLDS, runs_dir: Path = RUNS, tell: Callable[[str], None] = print,
        say: Callable[[str], None] = lambda line: None) -> dict:
    """Measures (the module's account), writes the sheet into runs_dir/doubling/val.json and the description's doubling,
    and returns the sheet."""
    found = fitted_model(model_file)
    sheet = measure(data_dir, splits, found, workers=workers, thresholds=thresholds, say=say)
    _write_json(runs_dir / "doubling" / "val.json", sheet)
    _describe(model_file, entry_of(sheet))
    tell(table(sheet))
    return sheet


def check(data_dir: Path, splits: Mapping[str, str], model_file: Path, *, workers: int,
          thresholds: Sequence[float] = THRESHOLDS, tell: Callable[[str], None] = print,
          say: Callable[[str], None] = lambda line: None) -> bool:
    """Whether the description's doubling is what the measure gives; it writes nothing (so a description written any
    other way than the fits write it is read all the same)."""
    found = fitted_model(model_file, to_write=False)
    said = json.loads(model_file.with_suffix(".json").read_bytes()).get("doubling")
    now = entry_of(measure(data_dir, splits, found, workers=workers, thresholds=thresholds, say=say))
    if said == now:
        tell(f"the record holds: {json.dumps(now)}")
        return True
    tell(f"the record does not hold: the description says {json.dumps(said)}, the measure gives {json.dumps(now)}")
    return False


# --- the command ------------------------------------------------------------------------------------------------------


def _at_least_one(text: str) -> int:
    try:
        number = int(text)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"a whole number of 1 or more, not {text!r}")
    return number


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def main(argv: Sequence[str] | None = None, *, data_dir: Path = DATA, splits_file: Path = SPLITS,
         runs_dir: Path = RUNS) -> int:
    parser = argparse.ArgumentParser(description="Measure doubling on the validation works by the rules' condition "
                                                 "alone and with the trained network's test added, fit the network's "
                                                 "threshold and write it into the model's description when the two "
                                                 "together do better.")
    parser.add_argument("--model", type=Path, default=None,
                        help="the trained model (default: the program's, models/separator.onnx)")
    parser.add_argument("--workers", type=_at_least_one, default=max(1, (os.cpu_count() or 1) - 2),
                        help="processes that place the sketches (default: as many as the computer has, but two)")
    parser.add_argument("--check", action="store_true",
                        help="only measure again and say whether the description's doubling is what it gives")
    args = parser.parse_args(argv)
    model_file = MODEL if args.model is None else args.model.resolve()
    try:
        splits = read_split(splits_file)
        if args.check:
            return 0 if check(data_dir, splits, model_file, workers=args.workers, say=_say) else 1
        fit(data_dir, splits, model_file, workers=args.workers, runs_dir=runs_dir, say=_say)
    except (Incomplete, Unusable) as error:  # no data or no model to use: a sentence, not a traceback
        print(error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
