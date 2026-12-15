"""The export of a trained network to the file the program reads: its outputs against the network's on the CPU, the
calibration inside the graph, the description beside it, the refusals, and the tiny model the program's tests use;
with tiny networks and made-up pieces."""

import json
import math

import numpy as np
import pytest

torch = pytest.importorskip("torch")  # the train group of the research environment (`uv run --group train`)
onnx = pytest.importorskip("onnx")

import export  # noqa: E402
from lab import net  # noqa: E402
from strings_separator.separate import model as program  # noqa: E402
from strings_separator.separate.features import (CANDIDATES, CONTEXT, FEATURES, FEATURES_VERSION,  # noqa: E402
                                                    WINDOW)
from test_evaluate import made_up, put_splits  # noqa: E402

F = len(FEATURES)


@pytest.fixture(autouse=True)
def _nothing_remembered():
    program.forget()
    yield
    program.forget()


def tiny(seed=3):
    net.seeded(seed)
    return net.Separator(F, hidden=8, layers=1, link_dim=8).eval()


def pieces(count=20, seed=0):
    """Made-up inputs of many lengths, a few longer than a window."""
    rng = np.random.default_rng(seed)
    lengths = [1, 2, 47, 49, 300, 2048, 2049, 4500, *rng.integers(3, 3000, count - 8)]
    return [rng.normal(size=(n, F)).astype(np.float32) for n in lengths[:count]]


def test_the_exported_model_gives_what_the_trained_one_gives(tmp_path):
    model = tiny()
    path = tmp_path / "separator.onnx"
    export.export(model, path, instrument=2.0, link=0.5)
    session = program.session_of(path.read_bytes())
    made = pieces()
    check = export.compare(model, 2.0, 0.5, session, made)
    assert sorted(check.between) == sorted(check.onnx) == ["instrument", "key", "link", "query", "start"]
    # On 20 pieces, against the network in PyTorch's float32 and in float64: within 1e-4, the same top choices.
    assert all(value < 1e-4 for value in check.between.values()), check
    assert all(value < 1e-4 for value in check.onnx.values()), check
    assert check.passed and check.top_differs == {"instrument": 0, "link": 0} and export.BOUND == 1e-4
    # A graph that computes something else does not pass: here the instruments' temperature left out.
    other = tmp_path / "other.onnx"
    export.export(model, other, instrument=1.0, link=0.5)
    wrong = export.compare(model, 2.0, 0.5, program.session_of(other.read_bytes()), made[:3])
    assert not wrong.passed and wrong.onnx["instrument"] > 1e-2 and wrong.onnx["key"] < 1e-4
    # The calibration is inside the graph: the instruments' logits over their temperature, the query over
    # sqrt(link_dim) times the link's, the start's logit over the link's; the key as it is.
    x = made[4]
    with torch.no_grad():
        instrument, query, key, start = (output[0].numpy() for output in model(torch.from_numpy(x)[None]))
    got = [output[0] for output in session.run(list(program.OUTPUTS), {program.INPUT: x[None]})]
    for out, expected in zip(got, (instrument / 2.0, query / (math.sqrt(8) * 0.5), key, start / 0.5)):
        assert np.allclose(out, expected, rtol=0, atol=1e-5)
    # The link logits the program makes of them are training's (`net.link_logits`) over the link's temperature.
    with torch.no_grad():
        trained = net.link_logits(*(torch.from_numpy(part)[None] for part in (query, key, start)))[0].numpy() / 0.5
    made_by_the_program = program.link_logits(*got[1:])
    there = np.isfinite(made_by_the_program)
    assert np.array_equal(there, trained > -1e8) and there[:, -1].all()
    assert np.allclose(made_by_the_program[there], trained[there], rtol=0, atol=1e-4)


def test_an_export_is_the_same_file_twice(tmp_path):
    export.export(tiny(), tmp_path / "one.onnx")
    export.export(tiny(), tmp_path / "two.onnx")
    assert (tmp_path / "one.onnx").read_bytes() == (tmp_path / "two.onnx").read_bytes()
    graph = onnx.load(str(tmp_path / "one.onnx"))
    assert graph.opset_import[0].version == export.OPSET
    assert [put.name for put in graph.graph.input] == [program.INPUT]
    assert [put.name for put in graph.graph.output] == list(program.OUTPUTS)


def a_run(tmp_path, name="tiny", **config):
    """A finished, calibrated training run of a tiny network, as train.py and calibrate.py leave it."""
    folder = tmp_path / "train" / name
    net.save(folder / "best.pt", tiny(), {"name": name, "epoch": 2})
    settings = {"name": name, "epochs": 60, "hidden": 8, "layers": 1, "cell": "lstm", "link_dim": 8, "seed": 7}
    (folder / "config.json").write_text(json.dumps({
        "name": name, "command": f"uv run --group train python train.py --name {name} --hidden 8 --seed 7",
        "settings": settings, "window": WINDOW, "context": CONTEXT, "candidates": CANDIDATES, "dropped": [],
        "features_version": FEATURES_VERSION, "features": list(FEATURES), "train": ["sq1", "or1"],
        "train_works": 2, **config}), encoding="utf-8")
    val = {variant: {"accuracy": 50.0 + k, "f1": 40.0 + k, "notes": 10} for k, variant in
           enumerate(("one", "two", "human", "played", "all"))}
    (folder / "curve.json").write_text(json.dumps({"name": name, "best": 2, "stopped": "patience", "epochs": [
        {"epoch": 1, "val": val}, {"epoch": 2, "val": val}, {"epoch": 3, "val": val}]}), encoding="utf-8")
    (folder / "calibration.json").write_text(json.dumps({"model": name, "instrument": 1.25, "link": 0.8,
                                                         "fitted_on": "val"}), encoding="utf-8")
    return folder


def test_the_command_exports_a_run_with_its_description_and_puts_it_in_the_models_folder(tmp_path, capsys):
    data, _, splits = made_up(tmp_path)
    folders = dict(runs_dir=tmp_path / "train", data_dir=data, splits_file=put_splits(tmp_path, splits),
                   models_dir=tmp_path / "models")
    folder = a_run(tmp_path)
    assert export.main(["--name", "tiny", "--models"], **folders) == 0
    assert sorted(path.name for path in (tmp_path / "models").iterdir()) == ["separator.json", "separator.onnx"]
    assert (tmp_path / "models" / "separator.onnx").read_bytes() == (folder / "separator.onnx").read_bytes()
    assert (tmp_path / "models" / "separator.json").read_bytes() == (folder / "separator.json").read_bytes()
    described = json.loads((folder / "separator.json").read_text("utf-8"))
    assert list(described) == ["features_version", "candidates", "window", "context", "opset", "exporter", "shape",
                               "trained", "calibration", "scores", "checked", "weights", "centres"]
    assert (described["features_version"], described["candidates"], described["window"], described["context"],
            described["opset"]) == (FEATURES_VERSION, CANDIDATES, WINDOW, CONTEXT, export.OPSET)
    assert described["shape"] == {"features": F, "hidden": 8, "layers": 1, "cell": "lstm", "link_dim": 8}
    trained = described["trained"]
    assert (trained["run"], trained["seed"], trained["epochs"], trained["best_epoch"]) == ("tiny", 7, 3, 2)
    assert trained["command"] == "uv run --group train python train.py --name tiny --hidden 8 --seed 7"
    assert (trained["works"], trained["files"]) == (2, 2)
    # The corpora it was trained on, with their licences, as the manifests of the fetched data pin them.
    assert [(source["corpus"], source["licence"]) for source in trained["data"]] == [("quartets", "CC0-1.0"),
                                                                                    ("orchestra", "CC0-1.0")]
    assert all(source["origin"].startswith("https://github.com/") and len(source["commit"]) == 40
               for source in trained["data"])
    assert described["calibration"] == {"instrument": 1.25, "link": 0.8, "fitted_on": "val"}
    assert described["scores"] == {"val": {variant: {"accuracy": 50.0 + k, "link_f1": 40.0 + k} for k, variant in
                                           enumerate(("one", "two", "human", "played"))}}
    # Checked on the validation sketches (each variant of the first works by id; here the two there are).
    checked = described["checked"]
    assert checked["pieces"] == 8 and checked["set"] == "val" and checked["notes"] > 0
    assert list(checked["largest_difference"]) == ["onnx_runtime", "pytorch_float32",
                                                   "onnx_runtime_and_pytorch_float32"]
    assert all(value < export.BOUND for kind in checked["largest_difference"].values() for value in kind.values())
    assert checked["top_differs"] == {"instrument": 0, "link": 0}
    assert described["weights"] is None and described["centres"] is None
    text = (folder / "separator.json").read_text("utf-8")
    assert str(tmp_path.anchor) not in text and "\\" not in text  # no path of this computer
    # The program reads it.
    loaded = program.load(tmp_path / "models" / "separator.onnx")
    assert isinstance(loaded, program.Model) and loaded.description == described
    # The same run exported again gives the same bytes.
    first = {name: (folder / name).read_bytes() for name in ("separator.onnx", "separator.json")}
    assert export.main(["--name", "tiny"], **folders) == 0
    assert {name: (folder / name).read_bytes() for name in first} == first
    assert "largest difference" in capsys.readouterr().err


def test_a_run_without_its_calibration_or_of_another_input_is_refused(tmp_path, capsys):
    data, _, splits = made_up(tmp_path)
    folders = dict(runs_dir=tmp_path / "train", data_dir=data, splits_file=put_splits(tmp_path, splits),
                   models_dir=tmp_path / "models")
    with pytest.raises(SystemExit):
        export.main(["--name", "nothing"], **folders)
    (a_run(tmp_path, "uncalibrated") / "calibration.json").unlink()
    with pytest.raises(SystemExit):
        export.main(["--name", "uncalibrated"], **folders)
    assert "calibrate.py" in capsys.readouterr().err
    a_run(tmp_path, "fewer", candidates=24)
    a_run(tmp_path, "dropped", dropped=["pitch"])
    a_run(tmp_path, "wider", context=96)
    for name in ("fewer", "dropped", "wider"):
        assert export.main(["--name", name, "--models"], **folders) == 1, name
    assert not (tmp_path / "models").exists()


def test_an_export_that_gives_other_numbers_than_the_network_is_refused(tmp_path, monkeypatch, capsys):
    data, _, splits = made_up(tmp_path)
    folders = dict(runs_dir=tmp_path / "train", data_dir=data, splits_file=put_splits(tmp_path, splits),
                   models_dir=tmp_path / "models")
    folder = a_run(tmp_path)
    exported = export.export

    def without_the_link_temperature(model, path, *, instrument=1.0, link=1.0):
        exported(model, path, instrument=instrument)

    monkeypatch.setattr(export, "export", without_the_link_temperature)
    assert export.main(["--name", "tiny", "--models"], **folders) == 1
    assert "largest difference" in capsys.readouterr().out
    assert not (tmp_path / "models").exists() and not (folder / "separator.json").exists()


def test_tiny_makes_the_model_the_programs_tests_use(tmp_path):
    assert export.main(["--tiny"], fixtures_dir=tmp_path) == 0
    assert sorted(path.name for path in tmp_path.iterdir()) == ["tiny.json", "tiny.onnx"]
    assert (tmp_path / "tiny.onnx").stat().st_size < 64 * 1024
    described = json.loads((tmp_path / "tiny.json").read_text("utf-8"))
    assert described["shape"] == {"features": F, "hidden": 8, "layers": 1, "cell": "lstm", "link_dim": 8}
    assert (described["trained"], described["calibration"], described["scores"]) == (None, None, None)
    assert (described["features_version"], described["candidates"]) == (FEATURES_VERSION, CANDIDATES)
    assert isinstance(program.load(tmp_path / "tiny.onnx"), program.Model)
    first = (tmp_path / "tiny.onnx").read_bytes()
    assert export.main(["--tiny"], fixtures_dir=tmp_path) == 0
    assert (tmp_path / "tiny.onnx").read_bytes() == first


def test_the_program_says_a_graph_of_other_inputs_or_outputs_is_broken(tmp_path):
    export.main(["--tiny"], fixtures_dir=tmp_path)
    description = (tmp_path / "tiny.json").read_bytes()
    helper, types = onnx.helper, onnx.TensorProto

    def graph(input_name, columns, output_names):
        inputs = [helper.make_tensor_value_info(input_name, types.FLOAT, [1, "n", columns])]
        outputs = [helper.make_tensor_value_info(name, types.FLOAT, None) for name in output_names]
        nodes = [helper.make_node("Identity", [input_name], [name]) for name in output_names]
        made = helper.make_model(helper.make_graph(nodes, "other", inputs, outputs),
                                 opset_imports=[helper.make_opsetid("", export.OPSET)])
        made.ir_version = 8
        return made

    for name, made in {"input": graph("x", F, program.OUTPUTS), "columns": graph(program.INPUT, F - 1, program.OUTPUTS),
                       "outputs": graph(program.INPUT, F, ("instrument", "query", "key"))}.items():
        folder = tmp_path / name
        folder.mkdir()
        onnx.save(made, str(folder / "separator.onnx"))
        (folder / "separator.json").write_bytes(description)
        program.session_of((folder / "separator.onnx").read_bytes())  # ONNX Runtime reads it...
        assert program.load(folder / "separator.onnx") is program.ModelProblem.BROKEN, name  # ...not as the model


def test_the_program_says_a_graph_of_other_widths_or_another_input_type_is_broken(tmp_path):
    # A graph with the program's input and outputs by name, but an instrument output of four, a query and a key of
    # two lengths, or an input of doubles, is broken for the program when it is read, not a numpy error later. The
    # same graph of the right widths and type is read as a model: it is the widths and the type that are refused.
    export.main(["--tiny"], fixtures_dir=tmp_path)
    description = (tmp_path / "tiny.json").read_bytes()
    helper, types, arrays = onnx.helper, onnx.TensorProto, onnx.numpy_helper

    def graph(instrument=5, query=8, key=8, kind=types.FLOAT):
        dtype = np.float32 if kind == types.FLOAT else np.float64
        weights = {"wi": (F, instrument), "wq": (F, query), "wk": (F, key), "ws": (F,)}
        nodes = [helper.make_node("MatMul", [program.INPUT, weight], [output])
                 for weight, output in zip(weights, program.OUTPUTS)]
        widths = (instrument, query, key)
        outputs = [helper.make_tensor_value_info(output, kind, [1, "notes", width])
                   for output, width in zip(program.OUTPUTS, widths)]
        outputs.append(helper.make_tensor_value_info("start", kind, [1, "notes"]))
        made = helper.make_model(
            helper.make_graph(nodes, "widths", [helper.make_tensor_value_info(program.INPUT, kind, [1, "notes", F])],
                              outputs, [arrays.from_array(np.zeros(shape, dtype), name)
                                        for name, shape in weights.items()]),
            opset_imports=[helper.make_opsetid("", export.OPSET)])
        made.ir_version = 8
        return made

    for name, made in {"right": graph(), "instrument": graph(instrument=4), "query and key": graph(key=6),
                       "doubles": graph(kind=types.DOUBLE)}.items():
        folder = tmp_path / name
        folder.mkdir()
        onnx.save(made, str(folder / "separator.onnx"))
        (folder / "separator.json").write_bytes(description)
        program.session_of((folder / "separator.onnx").read_bytes())  # ONNX Runtime reads it...
        found = program.load(folder / "separator.onnx")
        if name == "right":
            assert isinstance(found, program.Model), name
        else:
            assert found is program.ModelProblem.BROKEN, name  # ...not as the model
