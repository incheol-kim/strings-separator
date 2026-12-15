"""Scoring an engine on one file that holds a sketch and its answer, one track an instrument."""

import dataclasses

import pytest

from evaluate import count, row_of, times_of
from lab.baselines import ENGINES, ModelFailed
from score_file import main, score_file
from strings_separator.midi_io import parse_midi
from strings_separator.project import note_id
from strings_separator.separate import model as program_model
from test_baselines import failing_model
from test_evaluate import midi_of

# (tick, length, pitch) of each answer track; the viola joins the second violin's A4 at 480 (one note, both parts').
VN1 = [(0, 480, 76), (480, 480, 77), (960, 480, 78)]
VN2 = [(0, 480, 69), (480, 480, 70)]
VA = [(0, 480, 60), (480, 480, 70)]
VC = [(0, 480, 48), (480, 480, 49), (1440, 480, 50)]  # the last is met by no note of the sketch
# The sketch as one keyboard plays them: the unison once, a note no part plays (90), and the first violin's last
# note two ticks late.
SKETCH = [(0, 480, 76), (0, 480, 69), (0, 480, 60), (0, 480, 48), (480, 480, 77), (480, 480, 70), (480, 480, 49),
          (960, 480, 90), (962, 478, 78)]


def the_file(sketch_first=True) -> bytes:
    parts = [("Violin I", 1, 40, VN1), ("Violin II", 2, 40, VN2), ("Viola", 3, 41, VA), ("Cello", 4, 42, VC)]
    sketch = ("Violins", 0, 48, SKETCH)  # a name the program would read as a violin's
    return midi_of([sketch, *parts] if sketch_first else [*parts, sketch])


def test_a_file_with_a_sketch_track_and_answer_tracks_is_scored_like_a_sketch():
    data = the_file()
    doc = parse_midi(data)
    assert [track.number for track in doc.tracks] == [1, 2, 3, 4, 5]
    seen = []

    def watching(doc, formation, divisi, fitted):
        seen.append(([(track.id, track.name) for track in doc.tracks], formation, divisi, fitted))
        return ENGINES["rules"](doc, formation, divisi, fitted)

    found = score_file(data, (1,), {"vn1": 2, "vn2": 3, "va": 4, "vc": 5}, engine="watching",
                       engines={"watching": watching})
    # The engine gets the sketch track only, by no instrument (as the sheet's sketches are named), and targets for
    # the answer's instruments in the standard order.
    assert seen == [([("1", "Sketch")], ("vn1", "vn2", "va", "vc"), 1, None)]
    # What the answer says of each note of the sketch, matched by start and pitch.
    sketch_doc = dataclasses.replace(doc, tracks=(dataclasses.replace(doc.tracks[0], name="Sketch"),))
    id_of = {(note.tick, note.pitch): note_id("1", index) for index, note in enumerate(doc.tracks[0].notes)}
    truth = {id_of[0, 76]: {"vn1"}, id_of[0, 69]: {"vn2"}, id_of[0, 60]: {"va"}, id_of[0, 48]: {"vc"},
             id_of[480, 77]: {"vn1"}, id_of[480, 70]: {"vn2", "va"}, id_of[480, 49]: {"vc"}}
    truth = {id: frozenset(played) for id, played in truth.items()}
    tracks = {id: tuple(sorted({"vn1": "2", "vn2": "3", "va": "4", "vc": "5"}[i] for i in played))
              for id, played in truth.items()}
    guess, where = ENGINES["rules"](sketch_doc, ("vn1", "vn2", "va", "vc"), 1, None)
    counts = count(times_of(sketch_doc), truth, tracks, guess, where)
    assert found["counts"] == counts
    assert (found["sketch_notes"], found["unanswered"], found["answer_notes"], found["unmet"]) == (9, 2, 10, 2)
    work = {"work": "file", "group": "quartet", **counts}
    assert found["row"] == row_of("file", "played", "quartet", [work])
    # Within two ticks the late note is the first violin's too.
    within = score_file(data, (1,), {"vn1": 2, "vn2": 3, "va": 4, "vc": 5}, within=2)
    assert (within["unanswered"], within["unmet"], within["counts"]["notes"]) == (1, 1, 8)
    # The tracks are found by their numbers wherever they are, and the deal engine can be asked for.
    elsewhere = score_file(the_file(sketch_first=False), (5,), {"vn1": 1, "vn2": 2, "va": 3, "vc": 4}, engine="deal")
    assert elsewhere["counts"]["notes"] == 7 and elsewhere["engine"] == "deal"


def test_the_command_prints_the_counts_and_a_row_and_refuses_what_does_not_fit(tmp_path, capsys):
    file = tmp_path / "played.mid"
    file.write_bytes(the_file())
    assert main([str(file), "--sketch", "1", "--answer", "vn1=2,vn2=3,va=4,vc=5"]) == 0
    said = capsys.readouterr().out
    assert "2 notes of the sketch no answer holds" in said and "2 notes of the answer" in said
    assert any(line.split()[:4] == ["file", "played", "quartet", "1"] for line in said.splitlines())
    assert sorted(path.name for path in tmp_path.iterdir()) == ["played.mid"]  # it writes nothing
    for argv, says in ((["--sketch", "9", "--answer", "vn1=2"], "strings-separator list"),
                       (["--sketch", "1", "--answer", "vn1=1"], "both"),
                       (["--sketch", "1", "--answer", "tuba=2"], "tuba"),
                       (["--sketch", "1", "--answer", "vn1=2,vn1=3"], "vn1"),
                       (["--sketch", "1", "--answer", "vn1=2,vn2=2"], "2"),
                       (["--sketch", "1", "--answer", "vn1=2", "--within", "-1"], "-1")):
        with pytest.raises(SystemExit) as raised:
            main([str(file), *argv])
        assert raised.value.code == 2, argv
        assert says in capsys.readouterr().err, argv
    assert main([str(tmp_path / "missing.mid"), "--sketch", "1", "--answer", "vn1=2"]) == 1
    assert "missing.mid" in capsys.readouterr().out


def test_the_engine_of_the_programs_model_can_be_asked_for(tmp_path, capsys):
    # The program's engine of its trained model (the program's own model, its "rules" where it cannot use it), counted
    # as the sheet counts it.
    file = tmp_path / "played.mid"
    file.write_bytes(the_file())
    answer = {"vn1": 2, "vn2": 3, "va": 4, "vc": 5}
    found = score_file(file.read_bytes(), (1,), answer, engine="model")
    doc = parse_midi(the_file())
    sketch_doc = dataclasses.replace(doc, tracks=(dataclasses.replace(doc.tracks[0], name="Sketch"),))
    seen = []

    def watching(doc, formation, divisi, fitted):
        seen.append(formation)
        return ENGINES["model"](doc, formation, divisi, fitted)

    watched = score_file(file.read_bytes(), (1,), answer, engine="watching", engines={"watching": watching})
    assert seen == [("vn1", "vn2", "va", "vc")] and found["counts"] == watched["counts"]
    guess, where = ENGINES["model"](sketch_doc, ("vn1", "vn2", "va", "vc"), 1, None)
    assert found["engine"] == "model" and found["counts"]["notes"] == 7 and len(guess) == len(where) == 9
    assert main([str(file), "--sketch", "1", "--answer", "vn1=2,vn2=3,va=4,vc=5", "--engine", "model"]) == 0
    assert "the model engine" in capsys.readouterr().out


def test_the_engine_named_is_the_one_that_ran_when_the_model_cannot_be_used(tmp_path, monkeypatch, capsys):
    # Where the program cannot use its model, "model" runs as the rules: the rules' numbers are named the rules'.
    monkeypatch.setattr(program_model, "MODEL_FILE", tmp_path / "none" / "separator.onnx")
    program_model.forget()
    try:
        file = tmp_path / "played.mid"
        file.write_bytes(the_file())
        answer = {"vn1": 2, "vn2": 3, "va": 4, "vc": 5}
        found = score_file(file.read_bytes(), (1,), answer, engine="model")
        assert found["engine"] == "rules" and found["counts"] == score_file(file.read_bytes(), (1,), answer)["counts"]
        assert main([str(file), "--sketch", "1", "--answer", "vn1=2,vn2=3,va=4,vc=5", "--engine", "model"]) == 0
        said = capsys.readouterr().out
        assert "the rules engine" in said and "the model engine" not in said and "cannot use its model" in said
    finally:
        program_model.forget()


def test_a_model_that_fails_while_scoring_the_file_stops_the_score(tmp_path, monkeypatch):
    # (the rules' numbers are not given under the model's name)
    failing = failing_model()
    monkeypatch.setattr(program_model, "usable", lambda: failing)
    with pytest.raises(ModelFailed, match="failed while it scored"):
        score_file(the_file(), (1,), {"vn1": 2, "vn2": 3, "va": 4, "vc": 5}, engine="model")
