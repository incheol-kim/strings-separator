"""The network: its shape, the windows a piece is cut into, a batch of pieces of different lengths, its losses and
what they leave out, the link softmax, a training step, its seed, a saved network, and the sheet of the network
alone; on the CPU, with a tiny network and made-up examples."""

import json
import math
import random

import numpy as np
import pytest

torch = pytest.importorskip("torch")  # the train group of the research environment (`uv run --group train`)

import evaluate  # noqa: E402
from evaluate import Options  # noqa: E402
from lab import metrics, net  # noqa: E402
from lab.examples import Example  # noqa: E402
from strings_separator.instruments import STRINGS  # noqa: E402
from strings_separator.separate import features  # noqa: E402
from strings_separator.separate.features import (CANDIDATES, FEATURES, FEATURES_VERSION,  # noqa: E402
                                                    candidate_place)
from test_evaluate import files_under, made_up, put_splits  # noqa: E402

F = len(FEATURES)
FORMATION = [FEATURES.index(f"formation_{instrument}") for instrument in STRINGS]
QUARTET = ("vn1", "vn2", "va", "vc")


def example_of(n, *, seed, formation=QUARTET) -> Example:
    """A made-up example of n notes: an input of noise with the formation's columns, one true instrument of the
    formation a note, links to a note of the piece or none, a few link answers out of reach."""
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, F)).astype(np.float32)
    x[:, FORMATION] = [instrument in formation for instrument in STRINGS]
    instruments = np.zeros((n, len(STRINGS)), dtype=np.float32)
    instruments[np.arange(n), rng.choice([STRINGS.index(instrument) for instrument in formation], n)] = 1
    links = rng.integers(0, CANDIDATES, n)
    there = [{candidate_place(x, a) for a in range(x)} for x in range(n)]  # the places of notes in the piece
    away = np.array([link not in places for link, places in zip(links, there)], dtype=bool)
    links = np.where((rng.random(n) < 0.2) | away, -1, links)
    mask = (rng.random(n) < 0.9).astype(np.float32)
    return Example(x, instruments, links.astype(np.int64), np.where(mask == 0, 0, 1).astype(np.float32))


def tiny(seed=1):
    net.seeded(seed)
    return net.Separator(F, hidden=8, layers=1, link_dim=4)


def test_the_network_gives_the_outputs_of_its_contract():
    model = net.Separator(F)
    assert model.settings == {"features": F, "hidden": 128, "layers": 2, "cell": "lstm", "link_dim": 32}
    assert isinstance(model.rnn, torch.nn.LSTM) and model.rnn.bidirectional
    assert (model.rnn.num_layers, model.rnn.hidden_size, model.rnn.input_size) == (2, 128, 128)
    instrument, query, key, start = model(torch.randn(2, 10, F))
    assert instrument.shape == (2, 10, 5) and query.shape == key.shape == (2, 10, 32) and start.shape == (2, 10)
    other = net.Separator(F, hidden=16, layers=3, cell="gru", link_dim=8)
    assert isinstance(other.rnn, torch.nn.GRU) and other.rnn.num_layers == 3
    assert [tuple(output.shape) for output in other(torch.randn(1, 4, F))] == [(1, 4, 5), (1, 4, 8), (1, 4, 8), (1, 4)]
    with pytest.raises(ValueError, match="cell"):
        net.Separator(F, cell="transformer")


def test_a_long_piece_is_cut_into_windows_of_one_length_with_context_on_each_side():
    assert net.spans(0) == []
    assert net.spans(5, size=10, context=2) == [(0, 5, 0, 5)]
    assert net.spans(10, size=10, context=2) == [(0, 10, 0, 10)]
    # Windows of ten notes; the last one is taken back from the end of the piece, so it has more context before.
    assert net.spans(15, size=10, context=2) == [(0, 10, 0, 8), (5, 15, 8, 15)]
    assert net.spans(22, size=10, context=2) == [(0, 10, 0, 8), (6, 16, 8, 14), (12, 22, 14, 22)]
    assert (net.WINDOW, net.CONTEXT) == (2048, 64)
    for n in (1, 2047, 2048, 2049, 5000, 9001):
        spans = net.spans(n)
        assert [(inner_begin, inner_end) for _, _, inner_begin, inner_end in spans] == list(
            zip([0, *(inner_end for _, _, _, inner_end in spans[:-1])], [inner_end for *_, inner_end in spans]))
        assert spans[-1][3] == n  # the inner parts are the piece, each note once
        for begin, end, inner_begin, inner_end in spans:
            assert end - begin == min(n, 2048)
            assert inner_begin == 0 or inner_begin - begin >= 64  # all of a note's candidates are in its window
            assert inner_end == n or end - inner_end == 64


def test_training_cuts_a_piece_into_the_windows_the_program_runs_its_model_in():
    assert net.spans is features.spans and (net.WINDOW, net.CONTEXT) == (features.WINDOW, features.CONTEXT)
    for n in range(5001):
        assert net.spans(n) == features.spans(n), n


def test_a_window_keeps_its_answers_and_counts_its_inner_notes_only():
    example = example_of(15, seed=1)
    cut = net.windows(example, size=10, context=2)
    assert [len(window.features) for window in cut] == [10, 10]
    second = cut[1]
    assert np.array_equal(second.features, example.features[5:15])
    assert np.array_equal(second.instruments, example.instruments[5:15])
    assert np.array_equal(second.links, example.links[5:15])  # a place among the candidates is the same anywhere
    assert second.counted.tolist() == [False] * 3 + [True] * 7
    assert np.array_equal(second.link_counted, second.counted & (example.mask[5:15] == 1))
    assert cut[0].counted.tolist() == [True] * 8 + [False] * 2


def test_windows_go_into_batches_of_their_own_length_where_they_can():
    # Full windows (of the window's length) together, the shorter ones (whole short pieces) together by length: a
    # batch of full windows needs no padding, and the network runs it without packing.
    cut = [window for k, n in enumerate((25, 3, 10, 7, 30, 4, 9, 12)) for window in
           net.windows(example_of(n, seed=k), size=10, context=2)]
    grouped = net.batches(cut, 3, random.Random(1), size=10)
    assert sorted(id(window) for batch in grouped for window in batch) == sorted(map(id, cut))  # each once
    full = [batch for batch in grouped if len(batch[0].features) == 10]
    short = [batch for batch in grouped if len(batch[0].features) < 10]
    assert all(len(window.features) == 10 for batch in full for window in batch)
    assert [[len(window.features) for window in batch] for batch in short] == [[3, 4, 7], [9]]
    assert sum(map(len, full)) == len(cut) - 4 and all(len(batch) == 3 for batch in full[:-1])
    again = net.batches(cut, 3, random.Random(1), size=10)
    assert [[id(window) for window in batch] for batch in again] == [[id(window) for window in batch]
                                                                    for batch in grouped]
    assert net.batches(cut, 3, random.Random(2), size=10) != grouped


def test_pieces_of_different_lengths_in_one_batch_give_what_each_gives_alone():
    model = tiny()
    short, long = example_of(7, seed=1), example_of(12, seed=2)
    batch = net.batch_of([*net.windows(short), *net.windows(long)])
    assert tuple(batch.x.shape) == (2, 12, F) and batch.lengths.tolist() == [7, 12]
    assert not batch.counted[0, 7:].any() and not batch.link_counted[0, 7:].any()  # the padding counts nowhere
    together = model(batch.x, batch.lengths)
    for row, example in enumerate((short, long)):
        alone = model(torch.from_numpy(example.features)[None])
        n = len(example.features)
        for both, one in zip(together, alone):
            assert torch.allclose(both[row, :n], one[0], atol=1e-6)
    batch.x[0, 7:] = 100.0  # what fills the padding changes nothing
    for again, before in zip(model(batch.x, batch.lengths), together):
        assert torch.allclose(again[0, :7], before[0, :7], atol=1e-6)
    same = net.batch_of([*net.windows(example_of(12, seed=3)), *net.windows(long)])  # no padding
    for given, plain in zip(model(same.x, same.lengths), model(same.x)):
        assert torch.allclose(given, plain, atol=1e-6)


def test_the_loss_counts_neither_the_context_nor_the_padding_nor_an_instrument_outside_the_formation():
    model = tiny()
    cut = [*net.windows(example_of(15, seed=3, formation=("vn1", "va", "vc")), size=10, context=2),
           *net.windows(example_of(4, seed=4))]
    batch = net.batch_of(cut)
    before = net.losses(model, batch)
    batch.instruments[batch.formation == 0] = 1 - batch.instruments[batch.formation == 0]
    batch.instruments[~batch.counted] = 1 - batch.instruments[~batch.counted]  # the context and the padding
    after = net.losses(model, batch)
    for field in ("total", "instrument", "link"):
        assert torch.equal(getattr(after, field), getattr(before, field)), field
    batch.instruments[0, 3] = 1 - batch.instruments[0, 3]  # an inner note of the first window: it counts
    assert not torch.equal(net.losses(model, batch).instrument, before.instrument)
    # Each loss is a mean over the notes it counts: the instruments' summed over the formation's.
    assert before.total == before.instrument + before.link


def test_each_loss_is_its_mean_over_the_notes_it_counts_whatever_the_outputs_elsewhere():
    cut = [*net.windows(example_of(15, seed=3, formation=("vn1", "va", "vc")), size=10, context=2),
           *net.windows(example_of(4, seed=4))]
    batch = net.batch_of(cut)
    counted, linked = batch.counted, batch.link_counted
    assert ((batch.links == -1) & linked).any() and (~linked & counted).any()  # a start, and an answer out of reach
    torch.manual_seed(5)
    instrument, link = torch.randn(*batch.instruments.shape), torch.randn(*batch.links.shape, CANDIDATES + 1)
    lost = net.losses_of(instrument, link, batch, link_weight=0.5)
    # By hand: the instruments' binary cross-entropy summed over the formation's, averaged over the counted notes; the
    # link's cross-entropy over the options (an answer of -1 is the start), averaged over the notes whose answer counts.
    rows = [(row, x) for row in range(batch.x.shape[0]) for x in range(batch.x.shape[1])]
    by_hand = [sum(-math.log(sigmoid) if truth else -math.log(1 - sigmoid)
                   for sigmoid, truth, there in zip(torch.sigmoid(instrument[row, x]).tolist(),
                                                    batch.instruments[row, x].tolist(),
                                                    batch.formation[row, x].tolist())
                   if there) for row, x in rows if counted[row, x]]
    assert lost.instrument.item() == pytest.approx(sum(by_hand) / len(by_hand), rel=1e-5)
    chosen = [(row, x, int(batch.links[row, x]) if batch.links[row, x] >= 0 else net.START)
              for row, x in rows if linked[row, x]]
    by_hand = [math.log(sum(math.exp(value) for value in link[row, x].tolist())) - link[row, x, answer].item()
               for row, x, answer in chosen]
    assert lost.link.item() == pytest.approx(sum(by_hand) / len(by_hand), rel=1e-5)
    assert lost.total.item() == pytest.approx(lost.instrument.item() + 0.5 * lost.link.item())
    # Outputs where nothing counts change nothing: other logits for every option of a note whose link answer does not
    # count (not one value added to all, which a softmax would not see), and for every instrument not counted.
    noise = 50.0 * torch.randn(*link.shape)
    moved = net.losses_of(instrument + 50.0 * torch.randn(*instrument.shape) * ((batch.formation == 0)
                                                                              | ~counted[..., None]),
                          link + noise * (~linked)[..., None], batch, link_weight=0.5)
    for field in ("total", "instrument", "link"):
        assert torch.equal(getattr(moved, field), getattr(lost, field)), field
    assert not torch.equal(net.losses_of(instrument, link + noise * linked[..., None], batch).link, lost.link)


def test_the_link_softmax_gives_its_candidates_as_the_program_numbers_them_and_nothing_before_the_piece():
    torch.manual_seed(0)
    n = CANDIDATES + 4
    query, key, start = torch.randn(1, n, 4), torch.randn(1, n, 4), torch.randn(1, n)
    logits = net.link_logits(query, key, start)
    assert tuple(logits.shape) == (1, n, CANDIDATES + 1) and net.START == CANDIDATES
    probabilities = logits.softmax(-1)
    for x in range(n):
        places = {candidate_place(x, a): a for a in range(n) if candidate_place(x, a) is not None}
        for place in range(CANDIDATES):
            if place in places:
                assert torch.isclose(logits[0, x, place], query[0, x] @ key[0, places[place]] / 2)  # / sqrt(4)
            else:
                assert probabilities[0, x, place] == 0  # a candidate before the piece
        assert torch.isclose(probabilities[0, x].sum(), torch.tensor(1.0))
        assert logits[0, x, net.START] == start[0, x]


@pytest.mark.parametrize("candidates", [24, 96])
def test_another_number_of_candidates_changes_the_width_of_the_link_softmax(candidates):
    # An experiment of training only: the program's network has CANDIDATES (and its settings do not name them).
    torch.manual_seed(0)
    n = candidates + 4
    query, key, start = torch.randn(1, n, 4), torch.randn(1, n, 4), torch.randn(1, n)
    logits = net.link_logits(query, key, start, candidates)
    assert tuple(logits.shape) == (1, n, candidates + 1)
    probabilities = logits.softmax(-1)
    for x in range(n):
        for place in range(candidates):
            a = metrics.place_among(x, x - 1 - place, candidates)
            if x - 1 - place >= 0:
                assert a == place and torch.isclose(logits[0, x, place], query[0, x] @ key[0, x - 1 - place] / 2,
                                                     atol=1e-6)
            else:
                assert a is None and probabilities[0, x, place] == 0
        assert logits[0, x, candidates] == start[0, x]  # the start is the last option
    model = net.Separator(F, hidden=8, layers=1, link_dim=4, candidates=candidates)
    assert model.settings["candidates"] == candidates and "candidates" not in tiny().settings
    assert net.outputs(model, example_of(n, seed=1).features)[1].shape == (n, candidates + 1)
    assert net.outputs(model, example_of(0, seed=1).features)[1].shape == (0, candidates + 1)
    # The loss takes an answer of -1 as the start, the last option, whatever the width.
    made = example_of(n, seed=2)
    made = Example(made.features, made.instruments, np.where(made.links < candidates, made.links, -1), made.mask)
    batch = net.batch_of(net.windows(made))
    instrument, query, key, start = model(batch.x)
    link = net.link_logits(query, key, start, candidates)
    target = torch.where(batch.links >= 0, batch.links, candidates)
    expected = torch.nn.functional.cross_entropy(link[batch.link_counted], target[batch.link_counted])
    assert torch.isclose(net.losses(model, batch).link, expected)


def test_columns_left_out_are_zeroed_at_the_input_whatever_they_hold(tmp_path):
    plain = tiny()
    dropped = ("gap", "held", "formation_vn1", "unknown")
    masked = net.Separator(F, hidden=8, layers=1, link_dim=4, dropped=("unknown", "gap", "formation_vn1", "held"))
    masked.load_state_dict(plain.state_dict())  # the same weights: the columns are not part of them
    assert masked.settings["dropped"] == list(dropped) and "dropped" not in plain.settings  # in the order of FEATURES
    torch.manual_seed(3)
    x = torch.randn(2, 9, F)
    columns = [FEATURES.index(name) for name in dropped]
    zeroed, moved = x.clone(), x.clone()
    zeroed[..., columns] = 0.0
    moved[..., columns] = 100.0 * torch.randn(2, 9, len(columns))
    for given, without, other in zip(masked(x), plain(zeroed), masked(moved)):
        assert torch.equal(given, without) and torch.equal(given, other)
    assert not torch.equal(masked(x)[0], plain(x)[0])
    path = tmp_path / "run" / "best.pt"
    net.save(path, masked, {"name": "run"})
    trained = net.load(path, device="cpu")
    assert trained.model.settings == masked.settings
    assert np.array_equal(trained.outputs(moved[0].numpy())[0], net.outputs(masked, x[0].numpy())[0])
    with pytest.raises(ValueError, match="column"):
        net.Separator(F, dropped=("velocity",))


def test_a_training_step_lowers_the_loss():
    model = tiny()
    batch = net.batch_of([*net.windows(example_of(30, seed=5)), *net.windows(example_of(20, seed=6))])
    first = net.step(model, torch.optim.Adam(model.parameters(), lr=1e-2), batch)
    assert first.total == pytest.approx(first.instrument + first.link)
    assert net.losses(model, batch).total.item() < first.total


def test_the_same_seed_gives_the_same_first_loss():
    batch = net.batch_of(net.windows(example_of(30, seed=5)))

    def first_loss(seed):
        model = tiny(seed)
        drawn = (random.random(), float(np.random.random()))  # every source of training is seeded
        return net.step(model, torch.optim.Adam(model.parameters()), batch).total, drawn

    assert first_loss(1) == first_loss(1)
    assert first_loss(2)[0] != first_loss(1)[0]


def test_a_saved_network_loads_to_the_same_outputs_and_one_of_another_input_is_refused(tmp_path):
    model = tiny()
    path = tmp_path / "run" / "best.pt"
    net.save(path, model, {"name": "run", "epoch": 3})
    trained = net.load(path, device="cpu")
    assert trained.name == "run" and trained.config["epoch"] == 3
    assert trained.config["model"] == model.settings and trained.config["features"] == list(FEATURES)
    x = example_of(9, seed=7).features
    probabilities, link = trained.outputs(x)
    instrument, query, key, start = model(torch.from_numpy(x)[None])
    assert probabilities.shape == (9, 5) and np.allclose(probabilities, torch.sigmoid(instrument[0]).detach().numpy())
    assert link.shape == (9, CANDIDATES + 1)
    assert np.allclose(link, net.link_logits(query, key, start)[0].detach().numpy())
    assert [output.shape for output in trained.outputs(np.zeros((0, F), dtype=np.float32))] == [(0, 5),
                                                                                              (0, CANDIDATES + 1)]
    saved = torch.load(path, weights_only=True)
    saved["config"]["features_version"] = FEATURES_VERSION + 1
    torch.save(saved, path)
    with pytest.raises(ValueError, match="input"):
        net.load(path, device="cpu")


def test_a_whole_piece_is_judged_with_what_the_engine_is_given_and_the_losses_training_counts():
    model = tiny()
    example = example_of(30, seed=8)
    probabilities, link, lost = net.judged(model, example, "cpu")
    given = net.outputs(model, example.features, "cpu")
    assert np.array_equal(probabilities, given[0]) and np.array_equal(link, given[1])
    whole = net.Window(example.features, example.instruments, example.links, np.ones(30, dtype=bool),
                       example.mask == 1)  # every note counted, the link answers where the mask says
    expected = net.losses(model, net.batch_of([whole]))
    assert (lost.total, lost.instrument, lost.link) == (expected.total.item(), expected.instrument.item(),
                                                        expected.link.item())
    nothing = net.judged(model, example_of(0, seed=1), "cpu")
    assert [part.shape for part in nothing[:2]] == [(0, 5), (0, CANDIDATES + 1)] and nothing[2] is None


def test_the_sheet_scores_the_network_alone_from_its_weights(tmp_path):
    data, samples, splits = made_up(tmp_path)
    folders = dict(data_dir=data, samples_dir=samples, splits_file=put_splits(tmp_path, splits),
                   runs_dir=tmp_path / "runs")
    path = tmp_path / "train" / "tiny" / "best.pt"
    net.save(path, tiny(), {"name": "tiny"})
    table = evaluate.run("net", Options(set="val", variant="one"), model=path, device="cpu", **folders)
    written = files_under(tmp_path / "runs")
    assert sorted(written) == ["net-tiny.set-val.variant-one.json"]
    sheet = json.loads(written["net-tiny.set-val.variant-one.json"])
    assert list(sheet)[:4] == ["engine", "model", "device", "engine_code"]
    assert (sheet["engine"], sheet["model"], sheet["device"]) == ("net", "tiny", "cpu")  # it decides a few notes
    assert sheet["engine_code"] == evaluate.engine_code("net", model=path) != evaluate.engine_code("deal")
    assert [work["id"] for work in sheet["works"]] == ["or2", "sq2"] and sheet["works"][0]["unplaced"] == 0
    assert table.splitlines()[1].startswith(f"net (model tiny; device cpu; code {sheet['engine_code'][:12]}): set val")
    assert evaluate.main(["--engine", "net", "--set", "val", "--variant", "played", "--model", str(path), "--device",
                          "cpu"], **folders) == 0
    assert "net-tiny.set-val.variant-played.json" in files_under(tmp_path / "runs")
