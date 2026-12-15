import dataclasses
import importlib.resources
import json
import math

import pytest

from strings_separator.instruments import COMFORTABLE_RANGES, STRINGS
from strings_separator.separate import rules
from strings_separator.separate.rules import Weights, crossing, height, load, step

W = Weights(tilt=0.5, outside=2, leap=1, rest=3, enter=10, cross=4, cross_step=0.5, legato=6, share=5, split=7, spill=50,
            pull=2)
C = {"vn1": 74.0, "vn2": 67.0, "va": 60.0, "vc": 50.0, "cb": 42.0}


def _shipped():
    return json.loads(importlib.resources.files("strings_separator.separate").joinpath("rules.json").read_text("utf-8"))


def _write(tmp_path, data):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_height_grows_with_the_distance_from_the_instruments_centre():
    assert height(74, "vn1", W, C) == 0
    assert height(70, "vn1", W, C) == 2.0


def test_height_costs_more_outside_the_comfortable_range():
    assert height(90, "vn1", W, C) == 0.5 * 16 + 2 * 2          # 88 is the top of the comfortable range
    assert height(34, "vc", W, C) == 0.5 * 16 + 2 * 2


def test_the_edge_of_the_comfortable_range_is_still_inside():
    low, high = COMFORTABLE_RANGES["va"]
    assert height(high, "va", W, C) == 0.5 * (high - 60)
    assert height(low, "va", W, C) == 0.5 * (60 - low)
    assert height(high + 1, "va", W, C) == 0.5 * (high + 1 - 60) + 2


def test_a_step_costs_its_semitones_and_its_silence_and_never_more_than_entering():
    assert step(2, 0.0, W) == 2 and step(0, 0.5, W) == 1.5 and step(7, 1.0, W) == 10 and step(40, 0.0, W) == 10


def test_a_step_of_nothing_costs_nothing():
    assert step(0, 0.0, W) == 0


def test_crossing_costs_only_beyond_the_other_line():
    assert crossing(0, W) == 0 and crossing(-3, W) == 0 and crossing(2, W) == 5.0


def test_the_shipped_file_holds_every_weight_and_every_string():
    weights, centres = load()
    assert all(math.isfinite(v) and v >= 0 for v in dataclasses.astuple(weights)) and set(centres) == set(STRINGS)


def test_the_shipped_weights_keep_two_shares_below_a_spill():
    # A note held under a line saves two shares when it is taken off its track (its own and that of the one note it
    # joins as it begins), so while two shares cost less than a spill such a note never goes to other on share's
    # account. The guard covers that case: a note that alone joins more notes saves more (a note of a chord between
    # two short mates that do not overlap each other saves three).
    weights, _ = load()
    assert 2 * weights.share < weights.spill


def test_the_module_holds_what_the_shipped_file_holds():
    assert (rules.WEIGHTS, dict(rules.CENTRES)) == load()


def test_a_file_with_a_weight_missing_or_unknown_is_refused(tmp_path):
    data = _shipped()
    del data["weights"]["leap"]
    with pytest.raises(ValueError, match="leap"):
        load(_write(tmp_path, data))
    data = _shipped()
    data["weights"]["bounce"] = 1.0
    with pytest.raises(ValueError, match="bounce"):
        load(_write(tmp_path, data))


@pytest.mark.parametrize("name", [field.name for field in dataclasses.fields(Weights)])
def test_every_weight_is_required_share_among_them(tmp_path, name):
    assert "share" in [field.name for field in dataclasses.fields(Weights)]
    data = _shipped()
    del data["weights"][name]
    with pytest.raises(ValueError, match=f"weight {name} is missing"):
        load(_write(tmp_path, data))


@pytest.mark.parametrize("bad", ["3", None, True, -1.0, float("inf"), float("nan")])
def test_a_weight_that_is_no_finite_number_from_zero_up_is_refused(tmp_path, bad):
    data = _shipped()
    data["weights"]["rest"] = bad
    with pytest.raises(ValueError, match="rest"):
        load(_write(tmp_path, data))


def test_a_file_with_a_centre_missing_or_unknown_is_refused(tmp_path):
    data = _shipped()
    del data["centres"]["va"]
    with pytest.raises(ValueError, match="va"):
        load(_write(tmp_path, data))
    data = _shipped()
    data["centres"]["tuba"] = 30.0
    with pytest.raises(ValueError, match="tuba"):
        load(_write(tmp_path, data))
    data = _shipped()
    data["centres"]["vc"] = "low"
    with pytest.raises(ValueError, match="vc"):
        load(_write(tmp_path, data))


@pytest.mark.parametrize("text", ["[]", "3", '"weights"', "null"])
def test_a_file_that_holds_no_object_is_refused_as_a_bad_file(tmp_path, text):
    path = tmp_path / "rules.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="object"):
        load(path)


def test_the_centres_of_the_module_cannot_be_changed_by_a_caller():
    with pytest.raises(TypeError):
        rules.CENTRES["vn1"] = 0.0
    assert rules.CENTRES["vn1"] == load()[1]["vn1"]


def test_what_is_under_fitted_is_ignored(tmp_path):
    data = _shipped()
    data["fitted"] = {"set": "val", "score": 0.9}
    assert load(_write(tmp_path, data)) == load()


def test_the_installed_package_holds_the_file():
    resource = importlib.resources.files("strings_separator.separate").joinpath("rules.json")
    assert resource.is_file() and "weights" in json.loads(resource.read_text("utf-8"))
