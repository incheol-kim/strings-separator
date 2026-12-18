"""The command line: the version, `list` and `render`."""

import json
import os
import socket
import subprocess
import sys
import tomllib
import unicodedata
from dataclasses import replace
from pathlib import Path

import pytest
from helpers import (NO_RUNTIME, Failing, a_model_that, copy_of_tiny, in_time, make_midi, needs_runtime, python_gauge,
                     runtime_marked)

import strings_separator
import strings_separator.separate.auto as auto_module
from strings_separator import cli
from strings_separator.midi_io import parse_midi
from strings_separator.project import default_state
from strings_separator.separate import DEFAULT_ENGINE, model

ROOT = Path(__file__).resolve().parents[1]


def written_version() -> str:
    """The version as it is written in pyproject.toml, the only place where it is written."""
    return tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]


def test_the_version_is_the_one_written_in_pyproject():
    assert strings_separator.__version__ == written_version()


def test_version_option_prints_the_name_and_the_version(capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == f"strings-separator {written_version()}"


@pytest.mark.parametrize("words, taken", [
    ([], ["serve"]),
    (["곡.mid"], ["serve", "곡.mid"]),
    (["곡.MIDI"], ["serve", "곡.MIDI"]),
    (["곡.mid", "5960"], ["serve", "곡.mid", "--port", "5960"]),
    (["5960"], ["serve", "--port", "5960"]),
    (["list", "a.mid"], ["list", "a.mid"]),
    (["render", "a.mid"], ["render", "a.mid"]),
    (["--version"], ["--version"]),
    (["serve", "--no-open"], ["serve", "--no-open"]),
    (["no-such-command"], ["no-such-command"]),
])
def test_shorthand_reads_a_file_and_a_port_as_serve(words, taken):
    assert cli.shorthand(words) == taken


@pytest.mark.parametrize("words, taken", [
    (["곡.mid", "5961", "--engine", "model"], ["serve", "곡.mid", "--port", "5961", "--engine", "model"]),
    (["곡.mid", "--no-open"], ["serve", "곡.mid", "--no-open"]),
    (["곡.mid", "--port", "5961", "--no-open"], ["serve", "곡.mid", "--port", "5961", "--no-open"]),
    (["--engine", "rules", "곡.mid", "5961"], ["serve", "--engine", "rules", "곡.mid", "--port", "5961"]),
    (["곡.mid", "--engine=model"], ["serve", "곡.mid", "--engine=model"]),
    (["5961", "--no-open"], ["serve", "--port", "5961", "--no-open"]),
    # the value of an option is passed on as it is, whatever it looks like: argparse says what is wrong with it
    (["곡.mid", "--engine", "net"], ["serve", "곡.mid", "--engine", "net"]),
    (["곡.mid", "--port", "x.mid"], ["serve", "곡.mid", "--port", "x.mid"]),
    (["곡.mid", "--engine"], ["serve", "곡.mid", "--engine"]),
    # a word that is none of a file, a number or an option of serve: all left for argparse to say
    (["곡.mid", "--targets", "vn1"], ["곡.mid", "--targets", "vn1"]),
    (["곡.mid", "5961", "nonsense"], ["곡.mid", "5961", "nonsense"]),
    (["--help"], ["--help"]),
])
def test_shorthand_passes_the_options_of_serve_on(words, taken):
    assert cli.shorthand(words) == taken


def test_a_file_a_port_and_an_engine_without_a_command_start_that_server(tmp_path, capsys, monkeypatch):
    # run.bat piece.mid 5961 --engine model: a server on that port whose pieces open with that engine.
    made = []
    monkeypatch.setattr(cli, "make_server",
                        lambda port, opened, engine: made.append((port, opened, engine)) or Served(engine))
    piece = write(tmp_path, "piece.mid", four_part_piece())
    assert cli.main([str(piece), "5961", "--engine", "deal", "--no-open"]) == 0
    assert made == [(5961, piece, "deal")]
    with pytest.raises(SystemExit) as stop:
        cli.main([str(piece), "5961", "--engine", "net"])
    assert stop.value.code == 2 and "--engine" in capsys.readouterr().err


def test_serve_refuses_a_port_that_is_taken(capsys):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        assert cli.main(["serve", "--port", str(port), "--no-open"]) == 2
    assert str(port) in capsys.readouterr().err


@pytest.mark.parametrize("platform, script", [("win32", "kill.bat"), ("darwin", "./kill.sh"), ("linux", "./kill.sh")])
def test_serve_with_every_port_taken_names_the_script_of_the_system_that_ends_them(capsys, monkeypatch, platform,
                                                                                       script):
    def all_taken(port, opened, engine):
        raise OSError("no port from 5959 to 5978 is free")

    monkeypatch.setattr(cli, "make_server", all_taken)
    monkeypatch.setattr(sys, "platform", platform)
    assert cli.main(["serve", "--no-open"]) == 2
    said = capsys.readouterr().err
    assert "no port from 5959 to 5978 is free" in said and f"({script} ends them)" in said
    assert ("kill.sh" in said) == (script == "./kill.sh") and ("kill.bat" in said) == (script == "kill.bat")


def test_serve_refuses_a_port_that_is_none(capsys):
    assert cli.main(["serve", "--port", "70000", "--no-open"]) == 2
    assert "70000" in capsys.readouterr().err


def test_serve_refuses_a_file_that_cannot_be_read(tmp_path, capsys):
    assert cli.main(["serve", str(tmp_path / "none.mid"), "--no-open"]) == 2
    assert "none.mid" in capsys.readouterr().err


def test_an_unknown_word_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["no-such-command"])
    assert stop.value.code == 2


# ---------------------------------------------------------------------------------------------
# list and render

def write(folder, name, data) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def run(capsys):
    """run("render", "a.mid") -> (exit code, what was printed, what was said on stderr)."""
    def go(*words):
        try:
            code = cli.main(list(words))
        except SystemExit as stop:
            code = stop.code
        out, err = capsys.readouterr()
        return code, out, err
    return go


def four_part_piece():
    chords = [(beat, 1, pitch, 80) for beat in range(8) for pitch in (79, 72, 64, 48)]
    return make_midi([{"name": "Piano", "notes": chords}])


def saved_tracks(path):
    """The result tracks a save made, by name."""
    return {track.name: track for track in parse_midi(path.read_bytes()).tracks if track.made_here}


def saved_pitches(path, *names):
    return sorted(note.pitch for name, track in saved_tracks(path).items() if not names or name in names
                  for note in track.notes)


def test_render_writes_the_file_beside_the_source(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, out, _ = run("render", str(source), "--targets", "vn1,vn2,va,vc")
    assert code == 0
    saved = tmp_path / "piece_sep.mid"
    assert saved.exists() and source.read_bytes() == four_part_piece()  # the source is untouched
    names = [track.name for track in parse_midi(saved.read_bytes()).tracks]
    assert names == ["Piano", "Violin 1", "Violin 2", "Viola", "Cello"]
    assert out.startswith("piece.mid -> ") and "4 tracks (Violin 1, Violin 2, Viola, Cello)" in out
    assert str(saved) in out and "32 notes" in out and ";" not in out


def three_tracks():
    return make_midi([{"name": "Piano", "notes": [(0, 1, 79, 80), (1, 1, 79, 80)]},
                      {"name": "Violin II", "cc": {64: [(0, 127), (1, 0)]}, "notes": [(0, 1, 72, 80), (1, 1, 72, 80)]},
                      {"name": "Drums", "channel": 9, "notes": [(0, 1, 36, 80), (1, 1, 38, 80)]}])


def test_list_shows_the_tracks(tmp_path, run):
    code, out, _ = run("list", str(write(tmp_path, "piece.mid", three_tracks())))
    assert code == 0
    first, *rows = out.splitlines()
    assert first.startswith("piece.mid: 3 tracks") and "0:01.0" in first and "120 bpm" in first
    assert len(rows) == 4  # the header and a line for each track
    piano, violin, drums = rows[1:]
    assert piano.split()[:3] == ["1", "Piano", "other"] and "yes" in piano and "G5-G5" in piano
    assert "vn2" in violin and "yes" in violin and violin.endswith("pedal")
    assert "no: drums" in drums and "pedal" not in drums


@pytest.mark.parametrize("beats, shown", [(59.96, "1:00.0"), (119.96, "2:00.0")])
def test_list_rounds_the_length_before_it_splits_it(tmp_path, run, beats, shown):
    data = make_midi([{"notes": [(0, beats, 60, 80)]}], ppq=100, tempos=((0, 60),))   # a beat is a second
    code, out, _ = run("list", str(write(tmp_path, "piece.mid", data)))
    assert code == 0 and f" with notes, {shown}, 60 bpm" in out.splitlines()[0]


def display_width(text):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


def test_list_lines_up_names_in_any_script(tmp_path, run):
    data = make_midi([{"name": "바이올린", "notes": [(0, 1, 76, 80)]}, {"name": "Viola", "notes": [(0, 1, 60, 80)]}])
    _, out, _ = run("list", str(write(tmp_path, "piece.mid", data)))
    rows = out.splitlines()[2:]

    def next_column(row, name):  # where the column after the name begins, in the columns a console shows
        after = row.index(name) + len(name)
        return display_width(row[:after]) + len(row[after:]) - len(row[after:].lstrip())

    assert next_column(rows[0], "바이올린") == next_column(rows[1], "Viola")


def test_list_json(tmp_path, run):
    code, out, _ = run("list", str(write(tmp_path, "piece.mid", three_tracks())), "--json")
    assert code == 0 and len(out.strip().splitlines()) == 1
    found = json.loads(out)
    assert found["file"] == "piece.mid" and found["ppq"] == 480 and found["bpm"] == 120 and found["seconds"] == 1
    piano, violin, drums = found["tracks"]
    assert violin["instrument"] == "vn2" and violin["named"] is True and violin["pedal"] is True
    assert piano["instrument"] == "other" and piano["named"] is False and piano["pedal"] is False
    assert violin["number"] == 2 and violin["id"] and violin["name"] == "Violin II" and violin["notes"] == 2
    assert violin["lowest"] == violin["highest"] == 72 and violin["use"] is True and violin["removed"] is False
    assert drums["use"] is False and violin["madeHere"] is False and violin["aside"] == 0


def test_list_says_why_a_track_is_not_used(tmp_path, run):
    first = write(tmp_path, "piece.mid", four_part_piece())
    run("render", str(first), "--targets", "vn1,vn2,va,vc")
    _, out, _ = run("list", str(tmp_path / "piece_sep.mid"))
    assert out.count("no: result of an earlier save") == 4


def test_render_chooses_the_ensemble_by_default(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, out, _ = run("render", str(source))
    assert code == 0
    assert list(saved_tracks(tmp_path / "piece_sep.mid")) == ["Violin 1", "Violin 2", "Viola", "Cello"]
    assert "(Violin 1, Violin 2, Viola, Cello)" in out


def test_render_json(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, out, err = run("render", str(source), "--targets", "vn1,vn2,va,vc", "--json")
    assert code == 0 and err == ""
    found = json.loads(out)
    assert found == {"file": "piece.mid", "ok": True, "out": str(tmp_path / "piece_sep.mid"),
                     "targets": ["vn1", "vn2", "va", "vc"], "notes": 32,
                     "overflow": {"short": 0, "missing": 0, "outOfRange": 0, "pinned": 0, "divisiHint": None},
                     "engine": "rules"}


def test_render_json_with_notes_in_other(tmp_path, run):
    chords = [(beat, 1, pitch, 80) for beat in range(4) for pitch in (79, 72, 64)]
    source = write(tmp_path, "piece.mid", make_midi([{"notes": chords + [(4, 1, 106, 80)]}]))  # 106: above vn1
    code, out, _ = run("render", str(source), "--targets", "vn1,other", "--divisi", "2", "--json")
    assert code == 0
    # (three notes at once on one track of divisi 2: with divisi 3 each would have a seat)
    assert json.loads(out)["overflow"] == {"short": 4, "missing": 1, "outOfRange": 1, "pinned": 0, "divisiHint": 3}


def test_divisi_and_other_in_the_targets(tmp_path, run):
    chords = [(beat, 1, pitch, 80) for beat in range(4) for pitch in (79, 72, 64)]
    source = write(tmp_path, "piece.mid", make_midi([{"notes": chords}]))
    code, out, _ = run("render", str(source), "--targets", "vn1,other", "--divisi", "2")
    assert code == 0
    tracks = saved_tracks(tmp_path / "piece_sep.mid")
    assert len(tracks["Violin 1"].notes) == 8 and len(tracks["Other"].notes) == 4
    assert "4 to Other (4 short of 1 instrument, 0 out of range, 0 pinned)" in out


def test_the_result_line_names_the_divisi_that_would_seat_the_notes_that_lack_a_seat_when_it_is_known(tmp_path, run):
    # Three notes at once on one track of divisi 2 leave one a chord without a seat, and with divisi 3 none.
    chords = [(beat, 1, pitch, 80) for beat in range(4) for pitch in (79, 72, 64)]
    source = write(tmp_path, "piece.mid", make_midi([{"notes": chords}]))
    code, out, _ = run("render", str(source), "--targets", "vn1,other", "--divisi", "2")
    assert code == 0 and out.strip().endswith(
        "4 to Other (4 short of 1 instrument, 0 out of range, 0 pinned); a divisi of 3 would seat every note that lacks a seat")
    code, out, _ = run("render", str(source), "--targets", "vn1,other", "--divisi", "2", "--json")
    assert code == 0 and json.loads(out)["overflow"]["divisiHint"] == 3
    # notes out of range alone: no divisi is named
    above = write(tmp_path, "above.mid", make_midi([{"notes": [(0, 1, 72, 80), (1, 1, 106, 80)]}]))
    code, out, _ = run("render", str(above), "--targets", "vn1")
    assert code == 0 and "1 to Other (0 short of 0 instruments, 1 out of range, 0 pinned)" in out and "divisi" not in out


def three_sources():
    return make_midi([{"notes": [(b, 1, 60, 80) for b in range(4)]},
                      {"notes": [(b, 1, 70, 80) for b in range(4)]},
                      {"notes": [(b, 1, 80, 80) for b in range(4)]}])


@pytest.mark.parametrize("option", [["--use", "1,3"], ["--skip", "2"]])
def test_use_and_skip(tmp_path, run, option):
    source = write(tmp_path, "piece.mid", three_sources())
    assert run("render", str(source), "--targets", "vn1,vn2,va", *option)[0] == 0
    assert saved_pitches(tmp_path / "piece_sep.mid") == [60] * 4 + [80] * 4


def test_inst_pins_a_track(tmp_path, run):
    # track 1 is the higher: without the pin it would be Violin 1's
    high, low = [(b, 1, 80, 80) for b in range(4)], [(b, 1, 70, 80) for b in range(4)]
    source = write(tmp_path, "piece.mid", make_midi([{"notes": high}, {"notes": low}]))
    saved = tmp_path / "piece_sep.mid"
    assert run("render", str(source), "--targets", "vn1,va")[0] == 0
    assert saved_pitches(saved, "Violin 1") == [80] * 4  # (what the pin is to change)
    assert run("render", str(source), "--targets", "vn1,va", "--inst", "1=va")[0] == 0
    assert saved_pitches(saved, "Viola") == [80] * 4 and saved_pitches(saved, "Violin 1") == [70] * 4


def test_inst_takes_into_use_a_track_that_has_music_for_its_new_instrument(tmp_path, run):
    low = {"name": "Violin", "notes": [(b, 1, 48, 80) for b in range(4)]}  # below the violin: it opens out of use
    high = {"notes": [(b, 1, 76, 80) for b in range(4)]}
    source = write(tmp_path, "piece.mid", make_midi([low, high]))
    saved = tmp_path / "piece_sep.mid"
    assert run("render", str(source), "--targets", "vn1,vc")[0] == 0
    assert saved_pitches(saved) == [76] * 4  # (what the option is to change)
    assert run("render", str(source), "--targets", "vn1,vc", "--inst", "1=vc")[0] == 0
    assert saved_pitches(saved, "Cello") == [48] * 4 and saved_pitches(saved, "Violin 1") == [76] * 4
    assert run("render", str(source), "--targets", "vn1,vc", "--inst", "1=vc", "--skip", "1")[0] == 0
    assert saved_pitches(saved) == [76] * 4  # --skip (and --use) says the last word


def test_keep_all_takes_into_use_a_track_of_notes_below_every_string(tmp_path, run):
    deep = {"notes": [(b, 1, 20, 80) for b in range(4)]}  # below B0: no music when sifted, so out of use
    high = {"notes": [(b, 1, 76, 80) for b in range(4)]}
    source = write(tmp_path, "piece.mid", make_midi([deep, high]))
    saved = tmp_path / "piece_sep.mid"
    assert run("render", str(source), "--targets", "vn1")[0] == 0
    assert saved_pitches(saved) == [76] * 4
    assert run("render", str(source), "--targets", "vn1", "--keep-all", "1")[0] == 0
    assert saved_pitches(saved, "Other") == [20] * 4 and saved_pitches(saved, "Violin 1") == [76] * 4


def test_inst_says_the_instrument_was_not_read_from_the_name():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 1, 76, 80)]}]))
    options = cli._Options.read(cli._parser().parse_args(["render", "piece.mid", "--inst", "1=va"]))
    source = cli._with_options(doc, default_state(doc), options).sources["1"]
    assert (source.instrument, source.named, source.use) == ("va", False, True)


def test_a_pinned_track_overflows_to_other_not_to_another_instrument(tmp_path, run):
    chords = [(b, 1, pitch, 80) for b in range(4) for pitch in (80, 84)]
    low = [(b, 1, 70, 80) for b in range(4)]
    source = write(tmp_path, "piece.mid", make_midi([{"notes": chords}, {"notes": low}]))
    assert run("render", str(source), "--targets", "vn1,va", "--inst", "1=va")[0] == 0
    saved = tmp_path / "piece_sep.mid"
    assert len(saved_pitches(saved, "Viola")) == 4 and len(saved_pitches(saved, "Other")) == 4
    assert saved_pitches(saved, "Violin 1") == [70] * 4


def test_keep_all_keeps_the_key_switches(tmp_path, run):
    switches = [(0, 0.1, 12, 100), (0.5, 0.1, 14, 100)]
    source = write(tmp_path, "piece.mid", make_midi([{"notes": switches + [(b, 1, 64, 80) for b in range(1, 5)]}]))
    run("render", str(source), "--targets", "vn1")
    saved = tmp_path / "piece_sep.mid"
    assert saved_pitches(saved) == [64] * 4
    run("render", str(source), "--targets", "vn1", "--keep-all", "1")
    assert saved_pitches(saved, "Other") == [12, 14] and saved_pitches(saved, "Violin 1") == [64] * 4


def test_range(tmp_path, run):
    source = write(tmp_path, "piece.mid", make_midi([{"notes": [(0, 1, 72, 80), (1, 1, 84, 80)]}]))
    assert run("render", str(source), "--targets", "vn1", "--range", "vn1=G3-C5")[0] == 0
    saved = tmp_path / "piece_sep.mid"
    assert saved_pitches(saved, "Violin 1") == [72] and saved_pitches(saved, "Other") == [84]
    assert run("render", str(source), "--targets", "vn1", "--range", "vn1=60-90")[0] == 0
    assert saved_pitches(saved, "Violin 1") == [72, 84] and "Other" not in saved_tracks(saved)


def test_pedal(tmp_path, run):
    arpeggio = {"cc": {64: [(0, 127), (4, 0)]}, "notes": [(0, 0.5, 60, 80), (1, 0.5, 64, 80), (2, 0.5, 67, 80)]}
    source = write(tmp_path, "piece.mid", make_midi([arpeggio]))
    original = {(n.tick, n.dur, n.pitch) for n in parse_midi(source.read_bytes()).tracks[0].notes}
    saved = tmp_path / "piece_sep.mid"
    run("render", str(source), "--targets", "vn1")
    assert "Other" not in saved_tracks(saved)
    run("render", str(source), "--targets", "vn1", "--pedal")
    assert len(saved_tracks(saved)["Other"].notes) == 2
    found = {(n.tick, n.dur, n.pitch) for track in saved_tracks(saved).values() for n in track.notes}
    assert found == original  # the pedal is for the computation only


def test_out_and_out_dir(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    assert run("render", str(source), "--targets", "vn1", "-o", str(tmp_path / "x" / "out.mid"))[0] == 0
    assert (tmp_path / "x" / "out.mid").exists() and not (tmp_path / "piece_sep.mid").exists()
    assert run("render", str(source), "--targets", "vn1", "--out-dir", str(tmp_path / "later" / "here"))[0] == 0
    assert (tmp_path / "later" / "here" / "piece_sep.mid").exists()


def test_incremental_keeps_what_is_there(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    for _ in range(2):
        assert run("render", str(source), "--targets", "vn1", "--incremental")[0] == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["piece.mid", "piece_sep_001.mid", "piece_sep_002.mid"]


def test_without_incremental_the_result_is_written_over(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    for _ in range(2):
        assert run("render", str(source), "--targets", "vn1")[0] == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["piece.mid", "piece_sep.mid"]


def test_the_source_is_never_written_over(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, _, err = run("render", str(source), "--targets", "vn1", "-o", str(source))
    assert code == 1 and "source" in err
    assert source.read_bytes() == four_part_piece()


def a_piece_of_the_user_s_own():
    """A file of the user's that happens to bear the name a result would get: no result of this program."""
    return make_midi([{"name": "Cello", "notes": [(0, 2, 48, 80), (2, 2, 50, 80)]}])


@pytest.mark.parametrize("found_by", ["names", "a pattern"])
def test_render_never_writes_over_a_file_named_in_the_same_run(tmp_path, run, found_by):
    # piece_sep.mid is where piece.mid's result would go, and a file of this run: it is read, never written over.
    source = write(tmp_path, "piece.mid", four_part_piece())
    own = write(tmp_path, "piece_sep.mid", a_piece_of_the_user_s_own())
    words = [str(source), str(own)] if found_by == "names" else [str(tmp_path / "*.mid")]
    code, out, err = run("render", *words, "--targets", "vn1")
    assert own.read_bytes() == a_piece_of_the_user_s_own() and source.read_bytes() == four_part_piece()
    assert code == 1
    refused = [line for line in err.splitlines() if line.startswith(f"strings-separator: {source}: ")]
    assert len(refused) == 1 and f"{own} is a file of this run and is not written over" in refused[0]
    # the user's file itself is rendered, as a file of the run, into a name of its own
    assert out.count(" -> ") == 1 and out.startswith("piece_sep.mid -> ")
    assert len(saved_pitches(tmp_path / "piece_sep_001.mid")) == 2


def test_a_result_a_pattern_finds_beside_its_source_is_written_over_as_before(tmp_path, run):
    # A result of this program that a pattern finds is left out, not rendered: rendering its source again
    # writes the new result over it, as without the pattern.
    source = write(tmp_path, "a.mid", four_part_piece())
    assert run("render", str(source), "--targets", "vn1")[0] == 0
    earlier = (tmp_path / "a_sep.mid").read_bytes()
    code, out, err = run("render", str(tmp_path / "*.mid"), "--targets", "vn1,vn2")
    assert code == 0 and out.count(" -> ") == 1 and out.startswith("a.mid -> ")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.mid", "a_sep.mid"]
    assert (tmp_path / "a_sep.mid").read_bytes() != earlier and "Violin 2" in saved_tracks(tmp_path / "a_sep.mid")
    assert "result of this program" in err and "not written over" not in err


def test_a_render_whose_write_fails_leaves_the_earlier_result_whole(tmp_path, run, monkeypatch):
    # A disk that fills up half-way through the write: the result that was there stays as it was.
    source = write(tmp_path, "song.mid", four_part_piece())
    assert run("render", str(source), "--targets", "vn1")[0] == 0
    earlier = (tmp_path / "song_sep.mid").read_bytes()

    def half_then_full(path, data):
        with open(path, "wb") as file:
            file.write(data[:len(data) // 2])
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", half_then_full)
    code, out, err = run("render", str(source), "--targets", "vn1,vn2")
    assert (tmp_path / "song_sep.mid").read_bytes() == earlier
    assert code == 1 and out == "" and "No space left on device" in err and str(tmp_path / "song_sep.mid") in err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["song.mid", "song_sep.mid"]  # nothing left beside it


def unlink_as_under_a_file(path, missing_ok=False):
    """Path.unlink as macOS and Linux answer it for a path under a file: NotADirectoryError, which missing_ok
    does not take."""
    raise NotADirectoryError(20, "Not a directory", str(path))


def test_an_out_dir_that_is_a_file_is_a_refusal_on_every_system(tmp_path, run, monkeypatch):
    source = write(tmp_path, "piece.mid", four_part_piece())
    taken = write(tmp_path, "taken", b"a file, not a folder")
    monkeypatch.setattr(Path, "unlink", unlink_as_under_a_file)
    code, out, err = run("render", str(source), "--targets", "vn1", "--out-dir", str(taken))
    assert code == 1 and out == "" and f"{taken / 'piece_sep.mid'} cannot be written" in err
    assert taken.read_bytes() == b"a file, not a folder"


def test_a_write_that_fails_is_a_refusal_also_when_what_it_left_cannot_be_removed(tmp_path, run, monkeypatch):
    source = write(tmp_path, "song.mid", four_part_piece())

    def full(path, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", full)
    monkeypatch.setattr(Path, "unlink", unlink_as_under_a_file)
    code, out, err = run("render", str(source), "--targets", "vn1")
    assert code == 1 and out == "" and "No space left on device" in err


def test_several_files_and_one_bad(tmp_path, run):
    one = write(tmp_path, "one.mid", four_part_piece())
    bad = write(tmp_path, "bad.mid", b"rubbish")
    two = write(tmp_path, "two.mid", four_part_piece())
    code, out, err = run("render", str(one), str(bad), str(two), "--targets", "vn1")
    assert code == 1
    assert (tmp_path / "one_sep.mid").exists() and (tmp_path / "two_sep.mid").exists()
    assert "bad.mid" in err and "bad_sep.mid" not in os.listdir(tmp_path)
    assert out.count("->") == 2


def test_a_failure_is_one_json_line_too(tmp_path, run):
    bad = write(tmp_path, "bad.mid", b"rubbish")
    code, out, err = run("render", str(bad), "--json")
    found = json.loads(out)
    assert code == 1 and found["ok"] is False and found["file"] == "bad.mid" and found["error"] in err


def test_a_pattern_is_expanded(tmp_path, run):
    write(tmp_path, "one.mid", four_part_piece())
    write(tmp_path, "two.mid", four_part_piece())
    assert run("render", str(tmp_path / "*.mid"), "--targets", "vn1")[0] == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["one.mid", "one_sep.mid", "two.mid", "two_sep.mid"]


def test_a_pattern_that_matches_nothing(tmp_path, run):
    code, _, err = run("render", str(tmp_path / "*.xyz"))
    assert code == 1 and "*.xyz" in err


def test_a_file_a_pattern_found_that_fails_is_said_by_its_own_name(tmp_path, run):
    write(tmp_path, "one.mid", four_part_piece())
    write(tmp_path, "bad.mid", b"rubbish")
    write(tmp_path, "two.mid", four_part_piece())
    code, out, err = run("render", str(tmp_path / "*.mid"), "--targets", "vn1", "--json")
    assert code == 1
    assert [(line["file"], line["ok"]) for line in map(json.loads, out.splitlines())] == [
        ("bad.mid", False), ("one.mid", True), ("two.mid", True)]
    assert err.startswith(f"strings-separator: {tmp_path / 'bad.mid'}: ") and "*" not in err


def test_two_sources_of_one_name_do_not_write_one_result_over_the_other(tmp_path, run):
    first = write(tmp_path / "dupA", "song.mid", four_part_piece())
    second = write(tmp_path / "dupB", "song.mid", make_midi([{"notes": [(0, 1, 72, 80)]}]))
    out_dir = tmp_path / "out"
    code, out, err = run("render", str(first), str(second), "--targets", "vn1", "--out-dir", str(out_dir))
    assert code == 1 and out.count(" -> ") == 1
    assert str(second) in err and "--incremental" in err
    assert sorted(p.name for p in out_dir.iterdir()) == ["song_sep.mid"]
    assert len(saved_pitches(out_dir / "song_sep.mid")) == 32           # the first file's result, kept


def test_two_sources_of_one_name_with_incremental_get_a_number_each(tmp_path, run):
    first = write(tmp_path / "dupA", "song.mid", four_part_piece())
    second = write(tmp_path / "dupB", "song.mid", make_midi([{"notes": [(0, 1, 72, 80)]}]))
    out_dir = tmp_path / "out"
    code, out, _ = run("render", str(first), str(second), "--targets", "vn1", "--out-dir", str(out_dir), "--incremental")
    assert code == 0 and out.count(" -> ") == 2
    assert sorted(p.name for p in out_dir.iterdir()) == ["song_sep_001.mid", "song_sep_002.mid"]
    assert [len(saved_pitches(out_dir / name)) for name in ("song_sep_001.mid", "song_sep_002.mid")] == [32, 1]


def test_a_pattern_run_again_leaves_out_the_results_it_finds(tmp_path, run):
    write(tmp_path, "a.mid", four_part_piece())
    pattern = str(tmp_path / "*.mid")
    assert run("render", pattern, "--targets", "vn1")[0] == 0
    once = sorted(p.name for p in tmp_path.iterdir())
    code, out, err = run("render", pattern, "--targets", "vn1")
    assert code == 0 and sorted(p.name for p in tmp_path.iterdir()) == once == ["a.mid", "a_sep.mid"]
    assert out.count(" -> ") == 1
    said = err.splitlines()
    assert len(said) == 1 and str(tmp_path / "a_sep.mid") in said[0] and "result" in said[0] and "alone" in said[0]
    assert run("render", str(tmp_path / "a_sep.mid"), "--targets", "vn1")[0] == 0     # named alone: rendered
    assert (tmp_path / "a_sep_001.mid").exists()


def test_a_pattern_in_a_folder_whose_name_has_brackets(tmp_path, run):
    folder = tmp_path / "songs [v2]"
    write(folder, "one.mid", four_part_piece())
    write(folder, "two.mid", four_part_piece())
    assert run("render", str(folder / "*.mid"), "--targets", "vn1")[0] == 0
    assert sorted(p.name for p in folder.iterdir()) == ["one.mid", "one_sep.mid", "two.mid", "two_sep.mid"]


def test_a_file_with_nothing_to_compute_fails(tmp_path, run):
    only_drums = make_midi([{"channel": 9, "notes": [(0, 1, 36, 80)]}])
    code, _, err = run("render", str(write(tmp_path, "drums.mid", only_drums)))
    assert code == 1 and "nothing to compute" in err
    assert not (tmp_path / "drums_sep.mid").exists()


def test_a_device_or_a_folder_given_as_a_file_is_refused_not_read(tmp_path, run):
    code, _, err = run("render", os.devnull)
    assert code == 1 and "is not a file" in err
    code, _, err = run("render", str(tmp_path))
    assert code == 1 and "is not a file" in err
    code, _, err = run("list", str(tmp_path))
    assert code == 1 and f"{tmp_path}: is not a file (it is a device or a folder)" in err
    code, _, err = run("serve", os.devnull, "--no-open")
    assert code == 2 and "is not a file" in err
    assert list(tmp_path.iterdir()) == []  # nothing written


def test_a_file_that_is_not_there_is_said_in_english_whatever_the_systems_language(tmp_path, run):
    missing = str(tmp_path / "none.mid")
    for command in (("list", missing), ("render", missing), ("serve", missing, "--no-open")):
        code, _, err = run(*command)
        assert code == (2 if command[0] == "serve" else 1), command
        assert f"{missing}: cannot be read (No such file or directory)" in err, command


def test_a_track_number_that_is_not_there(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, _, err = run("render", str(source), "--skip", "9")
    assert code == 1 and "9" in err and not (tmp_path / "piece_sep.mid").exists()


@pytest.mark.parametrize("words", [
    ["-o", "a.mid", "SECOND"], ["--use", "1", "--skip", "2"], ["--targets", "vn1,flute"], ["--targets", "other,other"],
    ["--inst", "1:vn1"], ["--range", "vn1=X-Y"], ["--divisi", "two"], ["--use", "one"], ["--keep-all", "x"],
    ["--range", "vn1=80-50"], ["--targets", "auto,vn1"],
])
def test_usage_errors(tmp_path, run, words):
    first = write(tmp_path, "piece.mid", four_part_piece())
    second = write(tmp_path, "second.mid", four_part_piece())
    words = [str(second) if word == "SECOND" else word for word in words]
    code, _, err = run("render", str(first), *words)
    assert code == 2 and err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["piece.mid", "second.mid"]


def test_korean_names_and_spaces(tmp_path, run):
    source = write(tmp_path / "새 폴더", "곡 하나.mid", four_part_piece())
    code, out, _ = run("render", str(source), "--targets", "vn1")
    assert code == 0 and (tmp_path / "새 폴더" / "곡 하나_sep.mid").exists()
    assert "곡 하나.mid -> " in out and "곡 하나_sep.mid" in out


def test_korean_names_through_a_pipe_in_a_cp949_console(tmp_path):
    source = write(tmp_path, "곡.mid", four_part_piece())
    environment = {key: value for key, value in os.environ.items() if key not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    done = subprocess.run(
        [sys.executable, "-c", "import sys; from strings_separator.cli import main; sys.exit(main())", "list", str(source)],
        capture_output=True, encoding="utf-8", env=environment, check=False)
    assert done.returncode == 0, done.stderr
    assert "곡.mid" in done.stdout


UPPER = (72, 74, 76, 77, 79, 77, 76, 74)  # from C5
LOWER = (48, 50, 52, 53, 55, 53, 52, 50)  # from C3: within the viola and the cello, below the violins


def two_voices():
    """Two lines of eight notes on four tracks: two of the tracks rest all through, and may play a line along."""
    return make_midi([{"notes": [(beat, 1, pitch, 80) for beat, pitch in enumerate(UPPER)]},
                      {"notes": [(beat, 1, pitch, 80) for beat, pitch in enumerate(LOWER)]}])


def test_the_program_separates_with_the_rules_unless_told_otherwise(tmp_path, run, monkeypatch):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, out, _ = run("render", str(source), "--targets", "vn1,vn2,va,vc", "--json")
    assert code == 0 and json.loads(out)["engine"] == "rules"
    # auto-arrange chooses by the rules engine's own trials (dealing a candidate is not asked for), then renders by it
    def dealt(*args, **kwargs):
        raise AssertionError("auto-arrange dealt a candidate")

    monkeypatch.setattr(auto_module, "_by_dealing", dealt)
    code, out, _ = run("render", str(source), "--json")
    assert code == 0 and json.loads(out)["engine"] == "rules" and json.loads(out)["targets"] == ["vn1", "vn2", "va", "vc"]


def test_a_render_with_doubling_on_puts_notes_on_two_tracks(tmp_path, run):
    source = write(tmp_path, "piece.mid", two_voices())
    saved = tmp_path / "piece_sep.mid"
    code, _, err = run("render", str(source), "--targets", "vn1,vn2,va,vc")
    assert code == 0 and err == "" and saved_pitches(saved, "Violin 2", "Viola") == []
    code, out, err = run("render", str(source), "--targets", "vn1,vn2,va,vc", "--doubling")
    assert code == 0 and err == "" and "16 notes in 4 tracks" in out
    assert saved_pitches(saved, "Violin 1") == saved_pitches(saved, "Violin 2") == sorted(UPPER)
    assert saved_pitches(saved, "Viola") == saved_pitches(saved, "Cello") == sorted(LOWER)
    # a target's own doubling main: the first violin's line is no longer doubled, the cello's still is
    code, _, err = run("render", str(source), "--targets", "vn1,vn2,va,vc", "--doubling", "--doubling-main", "1=off")
    assert code == 0 and err == ""
    assert saved_pitches(saved, "Violin 1") == sorted(UPPER) and saved_pitches(saved, "Violin 2") == []
    assert saved_pitches(saved, "Viola") == saved_pitches(saved, "Cello") == sorted(LOWER)
    # a target's own doubling sub: the viola, resting, no longer plays the cello's line along; the second violin
    # still plays the first's
    code, _, err = run("render", str(source), "--targets", "vn1,vn2,va,vc", "--doubling", "--doubling-sub", "3=off")
    assert code == 0 and err == ""
    assert saved_pitches(saved, "Violin 1") == saved_pitches(saved, "Violin 2") == sorted(UPPER)
    assert saved_pitches(saved, "Viola") == [] and saved_pitches(saved, "Cello") == sorted(LOWER)


def two_part_chords():
    return make_midi([{"name": "Piano", "notes": [(beat, 1, pitch, 80) for beat in range(4) for pitch in (79, 72)]}])


def test_a_target_s_own_divisi_changes_the_result(tmp_path, run):
    source = write(tmp_path, "piece.mid", two_part_chords())
    code, out, _ = run("render", str(source), "--targets", "vn1")
    assert code == 0 and len(saved_tracks(tmp_path / "piece_sep.mid")["Other"].notes) == 4
    code, out, err = run("render", str(source), "--targets", "vn1", "--target-divisi", "1=2")
    assert code == 0 and err == ""
    tracks = saved_tracks(tmp_path / "piece_sep.mid")
    assert list(tracks) == ["Violin 1"] and len(tracks["Violin 1"].notes) == 8 and "1 track (Violin 1)" in out
    # it takes the place of the piece's divisi, also below it
    code, _, _ = run("render", str(source), "--targets", "vn1", "--divisi", "2", "--target-divisi", "1=1")
    tracks = saved_tracks(tmp_path / "piece_sep.mid")
    assert code == 0 and len(tracks["Violin 1"].notes) == 4 and len(tracks["Other"].notes) == 4


def test_a_target_s_own_doubling_is_taken_without_a_word_and_doubles_nothing_where_no_track_rests(tmp_path, run):
    # Four voices on four tracks, all of them playing all through: no track rests, so none plays a phrase along.
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, _, _ = run("render", str(source), "--targets", "vn1,vn2,va,vc")
    plain = (tmp_path / "piece_sep.mid").read_bytes()
    for words in (["--doubling-main", "1=off", "--doubling-sub", "2=on"], ["--doubling-main", "1=on,3=off"], ["--doubling-sub", "4=off"],
                  ["--doubling", "--doubling-main", "1=off"]):
        code, _, err = run("render", str(source), "--targets", "vn1,vn2,va,vc", *words)
        assert code == 0 and err == "" and (tmp_path / "piece_sep.mid").read_bytes() == plain, words


@pytest.mark.parametrize("words, said", [
    (["--target-divisi", "1=2"], "--targets"),                                       # no targets written
    (["--targets", "auto", "--doubling-main", "1=off"], "--targets"),              # auto
    (["--targets", "vn1,va", "--target-divisi", "3=2"], "3"),                       # beyond the targets
    (["--targets", "vn1,other", "--doubling-sub", "2=on"], "other"),               # the other target
    (["--targets", "vn1", "--target-divisi", "1=0"], "1=0"),                        # a divisi below 1
    (["--targets", "vn1", "--target-divisi", "1=x"], "1=x"),
    (["--targets", "vn1", "--target-divisi", "1=1.5"], "1=1.5"),
    (["--targets", "vn1", "--target-divisi", "0=2"], "0=2"),
    (["--targets", "vn1", "--target-divisi", "1"], "1"),
    (["--targets", "vn1", "--doubling-main", "1=yes"], "1=yes"),                    # neither on nor off
    (["--targets", "vn1", "--doubling-sub", "one=on"], "one=on"),
])
def test_a_target_s_own_setting_written_wrong_is_a_usage_error(tmp_path, run, words, said):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, _, err = run("render", str(source), *words)
    assert code == 2 and said in err.splitlines()[-1] and "unrecognized" not in err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["piece.mid"]


# --- auto-arrange's settings: --safe, --auto-divisi-extend-to, --auto-track-extend-to

def three_lines():
    """Three lines and a fourth voice that sounds for two notes only: auto-arrange chooses three tracks, and the two
    notes go to other for lack of a seat."""
    lines = [(beat, 1, pitch, 80) for beat in range(40) for pitch in (79, 64, 48)]
    return make_midi([{"name": "Piano", "notes": lines + [(10, 1, 71, 80), (30, 1, 71, 80)]}])


def test_render_with_safe_fails_with_status_1_and_writes_no_file_when_a_note_is_sent_to_other(tmp_path, run):
    # The refusal names the divisi that would seat the two notes of the fourth voice, 2, which the engine knows.
    source = write(tmp_path, "piece.mid", three_lines())
    code, out, err = run("render", str(source), "--safe")
    assert code == 1 and out == ""
    assert sorted(p.name for p in tmp_path.iterdir()) == ["piece.mid"]
    assert err == (f"strings-separator: {source}: safe: not written, since notes would still go to Other: 2 for lack of a seat. "
                   f"Larger numbers in --auto-divisi-extend-to or --auto-track-extend-to may seat more of them. "
                   f"A divisi of 2 would seat every note that lacks a seat.\n")
    # without safe the same file is written, two notes on Other
    assert run("render", str(source))[0] == 0
    assert len(saved_tracks(tmp_path / "piece_sep.mid")["Other"].notes) == 2
    # one line of JSON too, and the other files are done all the same
    other = write(tmp_path, "four.mid", four_part_piece())
    code, out, err = run("render", str(source), str(other), "--safe", "--json")
    lines = [json.loads(line) for line in out.splitlines()]
    assert code == 1 and [(line["file"], line["ok"]) for line in lines] == [("piece.mid", False), ("four.mid", True)]
    assert lines[0]["error"].startswith("safe: ") and (tmp_path / "four_sep.mid").exists()


def test_a_refusal_by_safe_says_the_range_of_the_tracks_chosen_and_offers_the_extends_only_when_they_could_seat_more(tmp_path, run):
    # notes below the cello, the quartet chosen: out of the range of the tracks chosen (a contrabass takes them)
    chords = [(beat, 1, pitch, 80) for beat in range(40) for pitch in (76, 67, 60, 48)]
    below = write(tmp_path, "below.mid", make_midi([{"notes": chords + [(10, 1, 30, 80), (30, 1, 30, 80)]}]))
    code, _, err = run("render", str(below), "--safe")
    assert code == 1 and "Other: 2 out of range for every track chosen." in err and "every instrument" not in err
    assert "Larger numbers in --auto-divisi-extend-to or --auto-track-extend-to may seat more of them." in err
    assert "No instrument" not in err
    assert run("render", str(below), "--safe", "--auto-track-extend-to", "5")[0] == 0
    # a note above every range: how many no instrument can take, and nothing offered, also with the largest numbers
    above = write(tmp_path, "above.mid", make_midi([{"notes": [(beat, 1, pitch, 80) for beat in range(20) for pitch in (72, 48)]
                                                     + [(25, 1, 106, 80)]}]))
    for numbers in ([], ["--auto-divisi-extend-to", "6", "--auto-track-extend-to", "1000"]):
        code, _, err = run("render", str(above), "--safe", *numbers)
        assert code == 1 and err == (f"strings-separator: {above}: safe: not written, since notes would still go to Other: "
                                     f"1 out of range for every track chosen. No instrument can take 1 of them, so no setting "
                                     f"seats those.\n"), numbers
    assert sorted(p.name for p in tmp_path.iterdir()) == ["above.mid", "below.mid", "below_sep.mid"]


def test_a_refusal_by_safe_says_when_the_extends_stopped_at_their_most_steps(tmp_path, run, monkeypatch):
    # Four notes at once that only the viola may take (by the ranges given): raising its divisi to 4 seats them in
    # three steps. With room for two, safe refuses, says so, and offers no larger numbers (nor a divisi of the piece:
    # the viola's own, 3, stays as it is).
    chords = [(beat, 1, pitch, 80) for beat in range(20) for pitch in (84, 76, 59, 58, 57, 56, 45, 30)]
    source = write(tmp_path, "piece.mid", make_midi([{"notes": chords}]))
    ranges = ["--range", "vn1=60-103,vn2=60-103,vc=36-55,cb=24-50"]
    assert run("render", str(source), "--safe", "--auto-divisi-extend-to", "4", *ranges)[0] == 0
    monkeypatch.setattr(auto_module, "MOST_STEPS", 2)
    code, out, err = run("render", str(source), "--safe", "--auto-divisi-extend-to", "4", *ranges)
    assert code == 1 and out == ""
    assert err == (f"strings-separator: {source}: safe: not written, since notes would still go to Other: 20 for lack of a seat. "
                   f"Auto-arrange stopped after 2 tries at raising a divisi or adding a track.\n")


def test_render_with_safe_and_track_extend_writes_a_file_with_nothing_on_other(tmp_path, run):
    source = write(tmp_path, "piece.mid", three_lines())
    code, out, err = run("render", str(source), "--targets", "auto", "--safe", "--auto-track-extend-to", "4")
    assert code == 0 and err == ""
    tracks = saved_tracks(tmp_path / "piece_sep.mid")
    assert len(tracks) == 4 and "Other" not in tracks and sum(len(track.notes) for track in tracks.values()) == 122
    assert "122 notes in 4 tracks" in out and "Other" not in out


def test_render_with_divisi_extend_seats_the_notes_on_the_tracks_chosen(tmp_path, run):
    source = write(tmp_path, "piece.mid", three_lines())
    run("render", str(source))
    chosen = list(saved_tracks(tmp_path / "piece_sep.mid"))
    assert len(chosen) == 4 and chosen[-1] == "Other"  # (what the option is to change)
    code, out, err = run("render", str(source), "--auto-divisi-extend-to", "2")
    assert code == 0 and err == ""
    tracks = saved_tracks(tmp_path / "piece_sep.mid")
    assert list(tracks) == chosen[:-1] and sum(len(track.notes) for track in tracks.values()) == 122
    assert "122 notes in 3 tracks" in out
    # a number at or below the divisi of the piece changes nothing
    assert run("render", str(source), "--divisi", "2")[0] == 0
    plain = (tmp_path / "piece_sep.mid").read_bytes()
    assert run("render", str(source), "--divisi", "2", "--auto-divisi-extend-to", "2")[0] == 0
    assert (tmp_path / "piece_sep.mid").read_bytes() == plain
    assert run("render", str(source), "--auto-divisi-extend-to", "1")[0] == 0
    assert list(saved_tracks(tmp_path / "piece_sep.mid")) == chosen


@pytest.mark.parametrize("words", [["--safe"], ["--auto-divisi-extend-to", "2"], ["--auto-track-extend-to", "5"],
                                   ["--auto-track-extend-to", "0"]])
def test_the_three_options_with_written_targets_are_a_usage_error(tmp_path, run, words):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, _, err = run("render", str(source), "--targets", "vn1,vn2", *words)
    assert code == 2 and words[0] in err.splitlines()[-1] and "--targets" in err.splitlines()[-1]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["piece.mid"]


@pytest.mark.parametrize("words", [
    ["--auto-divisi-extend-to", "7"], ["--auto-divisi-extend-to", "-1"], ["--auto-divisi-extend-to", "1.5"],
    ["--auto-divisi-extend-to", "two"], ["--auto-track-extend-to", "-1"], ["--auto-track-extend-to", "2.5"],
    ["--auto-track-extend-to", "x"],
])
def test_the_extends_take_a_whole_number_from_zero_and_the_divisi_no_more_than_six(tmp_path, run, words):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, _, err = run("render", str(source), *words)
    assert code == 2 and err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["piece.mid"]
    assert run("render", str(source), "--auto-track-extend-to", "1000", "--auto-divisi-extend-to", "6")[0] == 0


def test_the_help_of_render_describes_the_three(run):
    code, out, _ = run("render", "--help")
    assert code == 0
    for option in ("--safe", "--auto-divisi-extend-to N", "--auto-track-extend-to N"):
        assert option in out, option


def test_the_help_of_serve_says_its_engine_is_the_one_a_piece_opens_with_and_that_of_render_the_one_that_renders(run):
    code, out, _ = run("serve", "--help")
    said = " ".join(out.split())  # (as the lines are broken wherever the terminal is narrow)
    assert code == 0 and "the engine a piece opens with on the page when none is kept for it" in said, said
    code, out, _ = run("render", "--help")
    said = " ".join(out.split())
    assert code == 0 and "the engine that renders and auto-arranges" in said and "opens with" not in said, said


def test_the_help_of_render_says_what_doubling_does(run):
    code, out, _ = run("render", "--help")
    said = " ".join(out.split())  # (as the lines are broken wherever the terminal is narrow)
    assert code == 0 and "yet" not in out
    for option, does in (("--doubling ", "a target that rests may play a whole phrase of another target along with it, at "
                                         "the same pitch"),
                         ("--doubling-main 1=off,2=on ", "whether a target's notes may be doubled onto other targets"),
                         ("--doubling-sub 1=off,2=on ", "whether other targets' notes may be doubled onto a target")):
        assert option + does in said, option


def test_unison_is_no_option_any_more(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    code, _, err = run("render", str(source), "--targets", "vn1", "--unison")
    assert code == 2 and "--unison" in err
    assert not (tmp_path / "piece_sep.mid").exists()


# Its limit (helpers.in_time), measured on 2026-12-17 in the balanced power mode (its file alone three times, all the
# tests three times): the render 6.24 to 6.47 s. R_max = 6.470 / 0.0978 = 66.2 (its slowest over the python gauge's
# fastest). H 4 (the old 30 s over the slowest 6.47 s is 4.6; at most 4). 4 × 66.2 = 264.7: 270. Tenfold:
# 270 / (6.29 / 0.1443) = 6.2.
LARGEST_TIMES = 270


def test_the_largest_piece_in_time(tmp_path, run):
    # the sample with the most notes (about 19,000), counted once by hand
    source = write(tmp_path, "big.mid", (ROOT / "samples" / "tchaikovsky-quartet-1.mid").read_bytes())
    code, _, err = in_time(lambda: run("render", str(source), "--targets", "vn1,vn2,va,vc,cb"), gauge=python_gauge,
                           times=LARGEST_TIMES)
    assert code == 0, err


def test_a_result_opened_again_does_not_pile_up(tmp_path, run):
    source = write(tmp_path, "piece.mid", four_part_piece())
    run("render", str(source), "--targets", "vn1,vn2,va,vc")
    first = tmp_path / "piece_sep.mid"
    assert run("render", str(first), "--targets", "vn1,vn2,va,vc")[0] == 0
    again = tmp_path / "piece_sep_001.mid"
    assert again.exists() and len(saved_tracks(again)) == len(saved_tracks(first)) == 4


# ---------------------------------------------------------------------------------------------
# --engine: the engine asked for, and a model that cannot be used

@pytest.fixture
def fresh_model():
    """The program's model read afresh in the test, and nothing of it left behind."""
    model.forget()
    yield
    model.forget()


@needs_runtime
def test_render_takes_the_engine_asked_for_and_names_the_one_that_ran(tmp_path, run, monkeypatch, fresh_model):
    source = write(tmp_path, "piece.mid", four_part_piece())
    for engine in ("rules", "deal"):
        code, out, err = run("render", str(source), "--targets", "vn1,vn2,va,vc", "--json", "--engine", engine)
        assert code == 0 and err == "" and json.loads(out)["engine"] == engine, engine
    # The model (the tiny one of the tests, its search weighed as the rules), also when it chooses the targets.
    monkeypatch.setenv(model.MODEL_ENV, str(copy_of_tiny(tmp_path / "model")))
    for targets in (["--targets", "vn1,vn2,va,vc"], []):
        code, out, err = run("render", str(source), *targets, "--json", "--engine", "model")
        assert code == 0 and err == "" and json.loads(out)["engine"] == "model", targets
    # Without it the program's own engine; a name that is none is a usage error.
    code, out, _ = run("render", str(source), "--json")
    assert code == 0 and json.loads(out)["engine"] == DEFAULT_ENGINE
    code, _, err = run("render", str(source), "--engine", "net")
    assert code == 2 and "--engine" in err


MODEL_SAID = {"missing": "is not there", "broken": "cannot be read", "version": "another version of the program",
              "runtime": "ONNX Runtime could not run it"}


# (that a file is no model only ONNX Runtime finds: where it cannot be imported, its absence is the problem said)
@pytest.mark.parametrize("problem", runtime_marked(sorted(MODEL_SAID), "broken"))
def test_a_model_that_cannot_be_used_is_said_once_on_stderr_and_the_rules_render(tmp_path, run, monkeypatch, fresh_model,
                                                                                 problem):
    first, second = write(tmp_path, "one.mid", four_part_piece()), write(tmp_path, "two.mid", two_voices())
    code, out, err = run("render", str(first), str(second), "--json", "--out-dir", str(tmp_path / "rules"))
    assert code == 0 and err == ""
    a_model_that(problem, tmp_path, monkeypatch)
    code, out, err = run("render", str(first), str(second), "--json", "--engine", "model", "--out-dir", str(tmp_path / "model"))
    assert code == 0 and [json.loads(line)["engine"] for line in out.splitlines()] == ["rules", "rules"]
    assert err.count("\n") == 1 and err.startswith("strings-separator: the trained model cannot be used (")
    assert MODEL_SAID[problem] in err and err.endswith("so the rules engine renders instead\n"), err
    for name in ("one_sep.mid", "two_sep.mid"):
        assert (tmp_path / "model" / name).read_bytes() == (tmp_path / "rules" / name).read_bytes(), name
    # --safe as with the rules: the same refusal, the model said once beside it
    refused = write(tmp_path, "lines.mid", three_lines())
    code, out, err = run("render", str(refused), "--safe", "--engine", "model")
    _, _, by_rules = run("render", str(refused), "--safe")
    assert code == 1 and out == "" and err.count("\n") == 2 and err.endswith(by_rules) and MODEL_SAID[problem] in err


@needs_runtime
def test_a_model_that_fails_while_scoring_a_file_is_said_once_when_it_does(tmp_path, run, monkeypatch, fresh_model):
    failing = replace(model.load(copy_of_tiny(tmp_path / "good")), session=Failing())
    monkeypatch.setattr(model, "usable", lambda: failing)
    first, second = write(tmp_path, "one.mid", four_part_piece()), write(tmp_path, "two.mid", two_voices())
    code, out, err = run("render", str(first), str(second), "--json", "--engine", "model")
    assert code == 0 and [json.loads(line)["engine"] for line in out.splitlines()] == ["rules", "rules"]
    assert err == ("strings-separator: the trained model cannot be used (ONNX Runtime could not run it), so the rules "
                   "engine renders instead\n")


@needs_runtime
def test_a_refusal_of_safe_after_the_model_failed_says_the_model_first(tmp_path, run, monkeypatch, fresh_model):
    failing = replace(model.load(copy_of_tiny(tmp_path / "good")), session=Failing())
    monkeypatch.setattr(model, "usable", lambda: failing)
    refused = write(tmp_path, "lines.mid", three_lines())
    code, out, err = run("render", str(refused), "--safe", "--engine", "model")
    _, _, by_rules = run("render", str(refused), "--safe")
    # (exactly so because pytest's logging plugin takes model.said_failed's warnings: on a real terminal a line of the
    # model's own failure comes too, one for each render auto-arrange tried and one for the hint)
    assert code == 1 and out == "" and err == ("strings-separator: the trained model cannot be used (ONNX Runtime could not "
                                              "run it), so the rules engine renders instead\n") + by_rules
    # once a run: a second refused file, and a file rendered after them, say it no more
    again = write(tmp_path, "again.mid", three_lines())
    fine = write(tmp_path, "one.mid", four_part_piece())
    code, out, err = run("render", str(refused), str(again), str(fine), "--safe", "--engine", "model", "--json")
    assert code == 1 and err.count("the trained model cannot be used") == 1 and err.startswith("strings-separator: the trained")
    assert [json.loads(line)["ok"] for line in out.splitlines()] == [False, False, True]


def test_why_the_model_cannot_be_used_reaches_the_terminal(tmp_path):
    # as a person runs it (no test's log handler): a subprocess, its model a copy with a field less
    path = copy_of_tiny(tmp_path / "a field less")
    description = json.loads(path.with_suffix(".json").read_text("utf-8"))
    del description["candidates"]
    path.with_suffix(".json").write_text(json.dumps(description), encoding="utf-8")
    source = write(tmp_path, "piece.mid", four_part_piece())
    done = subprocess.run(
        [sys.executable, "-c", "import sys; from strings_separator.cli import main; sys.exit(main())", "render", str(source),
         "--targets", "vn1,vn2,va,vc", "--engine", "model", "--out-dir", str(tmp_path / "out")],
        capture_output=True, encoding="utf-8", env={**os.environ, model.MODEL_ENV: str(path)}, timeout=120, check=False)
    assert done.returncode == 0
    lines = done.stderr.splitlines()
    assert "candidates" in lines[0] and lines[1].startswith("strings-separator: the trained model cannot be used (")
    assert len(lines) == 2 and lines[0] == (f"strings-separator: the trained model {path.resolve()} is not used (broken): "
                                            f"its description lacks candidates")
    assert (tmp_path / "out" / "piece_sep.mid").is_file()


class Served:
    """A server that ends as soon as it is started (as by Ctrl+C), with what make_server was given."""

    server_address = ("127.0.0.1", 5990)

    def __init__(self, given):
        self.given = given

    def serve_forever(self):
        raise KeyboardInterrupt

    def server_close(self):
        pass


def test_serve_takes_the_engine_and_says_once_when_its_model_cannot_be_used(tmp_path, capsys, monkeypatch, fresh_model):
    made = []
    monkeypatch.setattr(cli, "make_server", lambda port, opened, engine: made.append(engine) or Served(engine))
    assert cli.main(["serve", "--port", "5990", "--no-open"]) == 0
    assert made == [DEFAULT_ENGINE] and capsys.readouterr().err == ""
    a_model_that("missing", tmp_path, monkeypatch)
    assert cli.main(["serve", "--port", "5990", "--no-open", "--engine", "model"]) == 0
    out, err = capsys.readouterr()
    assert made[-1] == "model" and "A piece opens on the page with the rules engine when no engine is kept for it.\n" in out
    assert "renders with" not in out
    assert err == ("strings-separator: the trained model cannot be used (" + str((tmp_path / "none" / "separator.onnx")
                   .resolve()) + " is not there), so the rules engine renders instead\n")
    model.forget()
    pytest.importorskip("onnxruntime", reason=NO_RUNTIME)  # (what follows reads a model that works)
    monkeypatch.setenv(model.MODEL_ENV, str(copy_of_tiny(tmp_path / "good")))
    assert cli.main(["serve", "--port", "5990", "--no-open", "--engine", "model"]) == 0
    out, err = capsys.readouterr()
    # what --engine of serve means: the engine a piece opens with on the page when none is kept for it
    assert made[-1] == "model" and err == "" and "A piece opens on the page with the model engine when no engine is kept for it.\n" in out
