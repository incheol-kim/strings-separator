"""Calibration: a temperature fitted on made-up logits whose true temperature is known is found again, the expected
calibration error of calibrated probabilities is small and of over-confident ones large, a temperature moves no
choice of the network alone, doubling and the link head's shares on a hand-made case, and the command on a tiny
network (the file it writes)."""

import json

import numpy as np
import pytest

import calibrate
from lab import baselines
from strings_separator.instruments import STRINGS

RNG = np.random.default_rng(7)


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def softmax(z):
    e = np.exp(z - z.max(axis=-1, keepdims=True))
    return e / e.sum(axis=-1, keepdims=True)


def made_up_instruments(true_t, n=200_000):
    """Logits and answers drawn from probabilities sigmoid(z / true_t): a network whose logits are too large by
    exactly true_t."""
    z = RNG.normal(0, 3, n)
    return z, (RNG.random(n) < sigmoid(z / true_t)).astype(float)


def made_up_links(true_t, n=60_000, options=49):
    z = RNG.normal(0, 2, (n, options))
    p = softmax(z / true_t)
    target = (p.cumsum(axis=1) < RNG.random((n, 1))).sum(axis=1).clip(max=options - 1)
    return z, target


def test_the_instrument_temperature_is_found_again_from_made_up_logits():
    z, y = made_up_instruments(2.0)
    t = calibrate.fit(lambda t: calibrate.instrument_nll(z, y, t))
    assert t == pytest.approx(2.0, rel=0.03)
    z, y = made_up_instruments(0.5)
    assert calibrate.fit(lambda t: calibrate.instrument_nll(z, y, t)) == pytest.approx(0.5, rel=0.03)


def test_the_link_temperature_is_found_again_from_made_up_logits():
    z, target = made_up_links(1.6)
    t = calibrate.fit(lambda t: calibrate.link_nll(z, target, t))
    assert t == pytest.approx(1.6, rel=0.03)


def test_the_search_stays_between_a_quarter_and_four_and_is_the_same_every_time():
    z, y = made_up_instruments(1.0, 20_000)
    # answers that the logits cannot be too sure of: every answer the opposite of its logit, the best is "as soft as
    # allowed"
    t = calibrate.fit(lambda t: calibrate.instrument_nll(z, 1.0 - (z > 0), t))
    assert t == pytest.approx(4.0, rel=1e-3)
    sure = calibrate.fit(lambda t: calibrate.instrument_nll(z * 100, (z > 0).astype(float), t))
    assert sure == pytest.approx(0.25, rel=1e-3)
    assert calibrate.fit(lambda t: calibrate.instrument_nll(z, y, t)) == calibrate.fit(
        lambda t: calibrate.instrument_nll(z, y, t))


def test_the_ece_of_calibrated_probabilities_is_near_zero_and_of_over_confident_ones_larger():
    z, y = made_up_instruments(2.0)
    over = calibrate.ece(sigmoid(z), y)  # logits too large by 2: over-confident
    t = calibrate.fit(lambda t: calibrate.instrument_nll(z, y, t))
    after = calibrate.ece(sigmoid(z / t), y)
    assert after < 0.01 < 0.05 < over
    assert calibrate.ece(np.array([0.9, 0.9, 0.9, 0.9]), np.array([1.0, 1.0, 1.0, 0.0])) == pytest.approx(0.15)
    assert calibrate.ece(np.zeros(0), np.zeros(0)) == 0.0


def test_the_ece_of_the_link_head_is_measured_on_its_top_option_and_falls_with_its_temperature():
    z, target = made_up_links(1.6)
    t = calibrate.fit(lambda t: calibrate.link_nll(z, target, t))
    before, after = calibrate.link_ece(z, target, 1.0), calibrate.link_ece(z, target, t)
    assert after < 0.01 < 0.05 < before


def test_a_temperature_moves_no_choice_of_the_network_alone():
    """The most probable instrument and the others at 0.5 are the same at any temperature: sigmoid(z / t) >= 0.5 is
    z >= 0, and dividing the logits by a positive number keeps their order."""
    z = RNG.normal(0, 4, (500, 5))
    formation = ("vn1", "va", "vc")
    before = baselines.chosen(sigmoid(z), formation)
    for t in (0.25, 0.7, 3.0):
        assert baselines.chosen(sigmoid(z / t), formation) == before
    assert calibrate.changed(sigmoid(z), sigmoid(z / 3.0), formation) == 0
    low, high = np.full((2, 5), 0.1), np.full((2, 5), 0.1)
    low[0, STRINGS.index("va")], high[0, STRINGS.index("vn1")] = 0.7, 0.7  # another first choice
    low[1, STRINGS.index("va")] = low[1, STRINGS.index("vn1")] = 0.6  # one note doubled in one, not in the other
    high[1, STRINGS.index("vn1")], high[1, STRINGS.index("va")] = 0.6, 0.4
    assert calibrate.changed(low, high, formation) == 2


def test_doubling_is_two_formation_instruments_at_a_half_and_is_counted_against_the_answers():
    formation = ("vn1", "vn2", "va")
    p = np.zeros((6, 5))
    y = np.zeros((6, 5))
    for note, (guess, truth) in enumerate([("vn1", "vn1"), ("vn1 vn2", "vn1 vn2"), ("vn1 vn2", "vn1"),
                                           ("vn1", "vn1 va"), ("vn1 va", "vn1 va"), ("va", "va")]):
        for name in guess.split():
            p[note, STRINGS.index(name)] = 0.8
        for name in truth.split():
            y[note, STRINGS.index(name)] = 1.0
    p[:, STRINGS.index("vc")] = 0.9  # an instrument outside the formation never counts
    y[:, STRINGS.index("vc")] = 1.0
    true, guessed, both, notes = calibrate.doubling(p, y, formation)
    assert (true, guessed, both, notes) == (3, 3, 2, 6)


def test_the_link_head_is_scored_by_its_top_option_and_by_the_notes_that_start_a_part():
    start = 3
    link = np.array([[0.0, 5.0, 0.0, 1.0],  # answer 1, top 1: right
                     [4.0, 0.0, 0.0, 1.0],  # answer 2, top 0: wrong
                     [0.0, 0.0, 0.0, 9.0],  # answer start, top start: right
                     [9.0, 0.0, 0.0, 1.0],  # answer start, top 0: wrong
                     [0.0, 0.0, 0.0, 9.0]])  # not counted
    answers = np.array([1, 2, -1, -1, 0])
    mask = np.array([1, 1, 1, 1, 0])
    top, starts = calibrate.link_shares(link, answers, mask)
    assert top == (2, 4) and starts == (1, 2)
    assert start == link.shape[1] - 1


@pytest.fixture
def tiny_run(tmp_path):
    torch = pytest.importorskip("torch")  # noqa: F841
    import test_train

    where, _ = test_train.corpus(tmp_path)
    test_train.run(tmp_path, "tiny", "--epochs", "2", "--workers", "0", **where)
    return tmp_path, {key: where[key] for key in ("data_dir", "splits_file")}


def test_the_raw_logits_of_a_network_are_those_of_its_probabilities_and_of_its_links(tiny_run):
    from lab import net

    tmp_path, where = tiny_run
    trained = net.load(tmp_path / "train" / "tiny" / "best.pt", "cpu")
    x = np.random.default_rng(3).normal(size=(40, len(net.FEATURES))).astype(np.float32)
    instrument, link = net.logits(trained.model, x, "cpu")
    probabilities, same_link = net.outputs(trained.model, x, "cpu")
    assert instrument.shape == (40, 5) and instrument.dtype == np.float64
    np.testing.assert_allclose(sigmoid(instrument), probabilities, atol=1e-6)
    np.testing.assert_array_equal(link, same_link)
    assert net.logits(trained.model, x[:0], "cpu")[0].shape == (0, 5)


def test_the_command_writes_the_temperatures_and_what_was_measured_on_the_validation_sketches(tiny_run):
    tmp_path, where = tiny_run
    assert calibrate.main(["--name", "tiny", "--device", "cpu"], runs_dir=tmp_path / "train", **where) == 0
    kept = json.loads((tmp_path / "train" / "tiny" / "calibration.json").read_text(encoding="utf-8"))
    assert kept["fitted_on"] == "val" and kept["variants"] == ["one", "two", "human", "played"]
    assert 0.25 <= kept["instrument"] <= 4 and 0.25 <= kept["link"] <= 4
    measured = kept["measured"]
    for kind in ("instrument", "link"):
        assert measured["nll"][kind]["after"] <= measured["nll"][kind]["before"] + 1e-12
        assert set(measured["ece"][kind]) == {"one", "two", "human", "played", "all"}
        assert set(measured["ece"][kind]["all"]) == {"before", "after"}
    assert set(measured["doubling"]) == {"one", "two", "human", "played", "all"}
    assert {"precision", "recall", "f1", "doubled_share"} <= set(measured["doubling"]["all"])
    assert {"top", "start"} <= set(measured["link"]["all"])
    assert measured["changed"]["all"] == 0
    # Again: the same file (nothing in it is random or says when it was made).
    first = (tmp_path / "train" / "tiny" / "calibration.json").read_bytes()
    assert calibrate.main(["--name", "tiny", "--device", "cpu"], runs_dir=tmp_path / "train", **where) == 0
    assert (tmp_path / "train" / "tiny" / "calibration.json").read_bytes() == first
