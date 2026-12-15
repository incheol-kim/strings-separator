"""The training command, on a small made-up corpus (the score sheet's) with a tiny network on the CPU: what a run
writes, that the weights it keeps score on the sheet what its curve says, that a seed gives one run whoever makes
the examples, when it stops, the share of the training works it takes, and the options of the experiments (the
learning rate's schedule, the link weight, the augmentation, input columns left out, the number of candidates)."""

import dataclasses
import json
import math
import random

import numpy as np
import pytest

torch = pytest.importorskip("torch")  # the train group of the research environment (`uv run --group train`)

import evaluate  # noqa: E402
import train  # noqa: E402
from evaluate import Options  # noqa: E402
from lab import net  # noqa: E402
from lab.corpus import Work, read_index  # noqa: E402
from lab.examples import AUGMENT, example  # noqa: E402
from strings_separator.separate.features import CANDIDATES, FEATURES  # noqa: E402
from test_evaluate import made_up, put_splits  # noqa: E402

TINY = ["--hidden", "8", "--layers", "1", "--device", "cpu"]


def corpus(tmp_path):
    """The sheet's made-up corpus (train: sq1, or1; val: sq2, or2), its split, and the training works."""
    data, samples, splits = made_up(tmp_path)
    works = tuple(work for work in read_index(data / "parts") if splits.get(work.id) == "train")
    return dict(data_dir=data, splits_file=put_splits(tmp_path, splits), works=works), samples


def run(tmp_path, name, *options, **where):
    assert train.main(["--name", name, *TINY, *options], runs_dir=tmp_path / "train", **where) == 0
    folder = tmp_path / "train" / name
    return folder, json.loads((folder / "curve.json").read_text(encoding="utf-8"))


def test_a_run_writes_its_settings_its_curve_and_the_weights_of_its_best_epoch(tmp_path):
    where, samples = corpus(tmp_path)
    folder, curve = run(tmp_path, "tiny", "--epochs", "3", "--workers", "0", **where)
    assert sorted(path.name for path in folder.iterdir()) == ["best.pt", "config.json", "curve.json"]
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    assert config["command"].endswith("train.py --name tiny --hidden 8 --layers 1 --device cpu --epochs 3 --workers 0")
    assert {key: config["settings"][key] for key in ("name", "epochs", "hidden", "layers", "cell", "seed", "share")} \
        == {"name": "tiny", "epochs": 3, "hidden": 8, "layers": 1, "cell": "lstm", "seed": 1, "share": 100}
    assert config["train"] == ["or1", "sq1"] and config["val"] == ["or2", "sq2"]
    assert (config["window"], config["context"], config["device"]) == (2048, 64, "cpu")
    assert [epoch["epoch"] for epoch in curve["epochs"]] == [1, 2, 3]
    for epoch in curve["epochs"]:
        assert list(epoch["val"]) == ["one", "two", "human", "played", "all"]
        assert epoch["train"]["loss"] > 0 and epoch["train"]["windows"] == 2 and epoch["seconds"]["epoch"] >= 0
        assert {"accuracy", "f1", "head_f1", "files", "notes"} <= set(epoch["val"]["one"])
    accuracies = [epoch["val"]["all"]["right"] / epoch["val"]["all"]["notes"] for epoch in curve["epochs"]]
    assert curve["best"] == accuracies.index(max(accuracies)) + 1
    # The weights kept are the best epoch's: the sheet of the network alone says what the curve says of it.
    best = curve["epochs"][curve["best"] - 1]["val"]
    for variant in ("one", "two", "human", "played"):
        evaluate.run("net", Options(set="val", variant=variant), model=folder / "best.pt", device="cpu",
                     data_dir=where["data_dir"], samples_dir=samples, splits_file=where["splits_file"],
                     runs_dir=tmp_path / "eval", say=lambda line: None)
        sheet = json.loads((tmp_path / "eval" / f"net-tiny.set-val.variant-{variant}.json").read_text(
            encoding="utf-8"))
        assert sheet["model"] == "tiny"
        assert {key: sheet["totals"][0][key] for key in ("accuracy", "f1")} == {
            key: best[variant][key] for key in ("accuracy", "f1")}, variant
    # A run of that name is not written over.
    with pytest.raises(SystemExit):
        train.main(["--name", "tiny", *TINY, "--epochs", "1", "--workers", "0"], runs_dir=tmp_path / "train", **where)


def test_a_seed_gives_one_run_whether_the_examples_are_made_here_or_in_worker_processes(tmp_path):
    where, _ = corpus(tmp_path)

    def learned(name, *options):
        _, curve = run(tmp_path, name, "--epochs", "2", *options, **where)
        return [(epoch["train"], epoch["val"]) for epoch in curve["epochs"]]

    here = learned("here", "--workers", "0")
    assert learned("workers", "--workers", "2") == here
    assert learned("other", "--workers", "0", "--seed", "2") != here


def test_training_stops_when_the_validation_accuracy_has_not_risen_for_its_patience():
    assert not train.stopping([0.5, 0.6], 2)
    assert not train.stopping([0.5, 0.6, 0.6], 2)  # as high is not higher
    assert train.stopping([0.5, 0.6, 0.6, 0.55], 2)
    assert train.stopping([0.7, 0.6], 1)
    assert train.best_epoch([0.5, 0.6, 0.6, 0.55]) == 2  # the first of the highest, counted from 1


def steps_seen(monkeypatch):
    """Every training step of a run, as (the learning rate, the link weight, the losses it returned)."""
    seen, real = [], net.step

    def step(model, optimiser, batch, **given):
        lost = real(model, optimiser, batch, **given)
        seen.append((optimiser.param_groups[0]["lr"], given["link_weight"], lost))
        return lost

    monkeypatch.setattr(net, "step", step)
    return seen


def test_the_learning_rate_is_constant_or_falls_by_a_cosine_to_a_tenth_over_the_epochs(tmp_path, monkeypatch):
    cosine = train.Settings("x", epochs=5, lr=1e-3, schedule="cosine")
    assert [train.rate(cosine, epoch) for epoch in range(1, 6)] == pytest.approx(
        [1e-3, 1e-4 + 9e-4 * (1 + math.cos(math.pi / 4)) / 2, 5.5e-4, 1e-4 + 9e-4 * (1 - math.cos(math.pi / 4)) / 2,
         1e-4])
    assert [train.rate(dataclasses.replace(cosine, schedule="constant"), epoch) for epoch in range(1, 6)] == [1e-3] * 5
    assert train.Settings("x").schedule == "constant"
    # A run trains each epoch at its rate (here one step an epoch), and its curve says it.
    seen = steps_seen(monkeypatch)
    where, _ = corpus(tmp_path)
    _, curve = run(tmp_path, "cosine", "--epochs", "3", "--schedule", "cosine", "--lr", "0.01", "--workers", "0",
                   **where)
    assert [epoch["lr"] for epoch in curve["epochs"]] == pytest.approx([0.01, 0.0055, 0.001])
    assert [rate for rate, _, _ in seen] == pytest.approx([0.01, 0.0055, 0.001])


def test_the_link_weight_multiplies_the_link_loss_in_training(tmp_path, monkeypatch):
    seen = steps_seen(monkeypatch)
    where, _ = corpus(tmp_path)
    _, curve = run(tmp_path, "linked", "--epochs", "2", "--link-weight", "2", "--workers", "0", **where)
    assert [weight for _, weight, _ in seen] == [2.0, 2.0]
    for _, _, lost in seen:
        assert lost.total == pytest.approx(lost.instrument + 2 * lost.link)
    for epoch in curve["epochs"]:
        assert epoch["train"]["loss"] == pytest.approx(epoch["train"]["instrument"] + 2 * epoch["train"]["link"])


def test_each_augmentation_can_be_left_out_and_the_share_of_known_notes_chosen(tmp_path):
    default = train.Settings("x")
    assert train.augment_of(default) == AUGMENT and default.known == 10
    assert train.augment_of(dataclasses.replace(default, tempo=False)) == dataclasses.replace(AUGMENT, speed=(1, 1))
    assert train.augment_of(dataclasses.replace(default, shaking=False)) == dataclasses.replace(AUGMENT, unshaken=1)
    assert train.augment_of(dataclasses.replace(default, dropping=False)) == dataclasses.replace(AUGMENT, drop=0)
    for percent, share in ((0, 0.0), (5, 0.05), (20, 0.2)):
        assert train.augment_of(dataclasses.replace(default, known=percent)) == dataclasses.replace(AUGMENT,
                                                                                                    known=share)
    plain = dataclasses.replace(AUGMENT, speed=(1.0, 1.0), unshaken=1.0, drop=0.0, known=0.0)
    where, _ = corpus(tmp_path)
    folder, _ = run(tmp_path, "plain", "--epochs", "1", "--no-tempo", "--no-shaking", "--no-dropping", "--known", "0",
                    "--workers", "0", **where)
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    assert config["augment"] == json.loads(json.dumps(dataclasses.asdict(plain)))
    assert {key: config["settings"][key] for key in ("tempo", "shaking", "dropping", "known")} == {
        "tempo": False, "shaking": False, "dropping": False, "known": 0}
    # The examples are made with them, here and in worker processes alike.
    for workers in (0, 2):
        making = train.Examples(where["works"], 1, workers, let_through=where["works"],
                                parts_dir=where["data_dir"] / "parts", splits=where["splits_file"], augment=plain)
        try:
            made = making.take(1)
        finally:
            making.close()
        for work, given in zip(where["works"], made):
            expected = example(work, rng=random.Random(train.example_seed(1, 1, work)), augment=plain,
                               parts_dir=where["data_dir"] / "parts", splits=where["splits_file"])
            assert np.array_equal(given.features, expected.features), (workers, work.id)


def test_groups_of_input_columns_can_be_left_out_and_the_network_kept_zeroes_them(tmp_path):
    assert list(train.GROUPS) == ["pitch", "timing", "chord", "neighbours", "sounding", "formation", "known"]
    assert sorted(column for group in train.GROUPS.values() for column in group) == sorted(FEATURES)  # each once
    assert train.columns_of(("timing", "pitch")) == ("pitch", "gap", "held")  # in the order of FEATURES
    assert train.columns_of(()) == ()
    where, samples = corpus(tmp_path)
    folder, curve = run(tmp_path, "blind", "--epochs", "1", "--leave-out", "known,timing", "--workers", "0", **where)
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    columns = [*train.GROUPS["timing"], *train.GROUPS["known"]]
    assert config["settings"]["leave_out"] == ["timing", "known"] and config["dropped"] == columns
    trained = net.load(folder / "best.pt", device="cpu")
    assert trained.model.settings["dropped"] == columns
    # The sheet of the weights kept (which zero the columns themselves) says what the curve says.
    evaluate.run("net", Options(set="val", variant="one"), model=folder / "best.pt", device="cpu",
                 data_dir=where["data_dir"], samples_dir=samples, splits_file=where["splits_file"],
                 runs_dir=tmp_path / "eval", say=lambda line: None)
    sheet = json.loads((tmp_path / "eval" / "net-blind.set-val.variant-one.json").read_text(encoding="utf-8"))
    assert sheet["totals"][0]["accuracy"] == curve["epochs"][0]["val"]["one"]["accuracy"]
    with pytest.raises(SystemExit):
        train.main(["--name", "nothing", *TINY, "--leave-out", "velocity"], runs_dir=tmp_path / "train", **where)


def test_the_number_of_link_candidates_is_an_option_of_the_experiment(tmp_path):
    default = train.Settings("x")
    assert default.candidates == CANDIDATES and train.context_of(default) == net.CONTEXT
    # A note's candidates are all in its window: the context grows with them.
    assert train.context_of(dataclasses.replace(default, candidates=96)) == 96
    assert train.context_of(dataclasses.replace(default, candidates=24)) == net.CONTEXT
    where, _ = corpus(tmp_path)
    folder, curve = run(tmp_path, "near", "--epochs", "1", "--candidates", "24", "--workers", "0", **where)
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    assert (config["candidates"], config["context"], config["settings"]["candidates"]) == (24, 64, 24)
    trained = net.load(folder / "best.pt", device="cpu")
    assert trained.model.settings["candidates"] == 24
    x = np.zeros((5, len(FEATURES)), dtype=np.float32)
    assert trained.outputs(x)[1].shape == (5, 25)
    assert curve["epochs"][0]["val"]["all"]["head_true"] > 0
    # The validation's link answers reach as far back as the candidates.
    near, far = (train.validation(where["data_dir"], where["splits_file"], lambda line: None, candidates=candidates)
                 for candidates in (24, 96))
    for one, other in zip(near, far):
        assert np.array_equal(one.links, np.where(other.links >= 24, -1, other.links))
        assert np.array_equal(one.mask, np.where(other.links >= 24, 0, other.mask))


def test_a_share_of_the_training_takes_whole_works_and_a_smaller_share_is_part_of_a_larger():
    base = Work("f", "quartets", "Someone", "w", "t", "quartets/f.mid", {}, {}, True, {}, ())
    works = tuple(dataclasses.replace(base, id=f"f{k:02}", work=f"w{k // 2}") for k in range(20))  # 10 works, 2 files
    assert train.share_of(works, 100) == works
    half, quarter = train.share_of(works, 50), train.share_of(works, 25)
    assert len({work.work for work in half}) == 5 and len({work.work for work in quarter}) == 3  # rounded up
    assert all(work in half for chosen in half for work in works if work.work == chosen.work)  # every file of a work
    assert {work.id for work in quarter} <= {work.id for work in half}
    assert list(half) == sorted(half, key=works.index)  # in the index's order
    assert train.share_of(tuple(reversed(works)), 50) == tuple(reversed(half))  # the works chosen are the same
