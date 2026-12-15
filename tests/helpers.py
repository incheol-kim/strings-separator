"""What the tests make up to work on: small MIDI files, and ways to look into one; copies of the tiny untrained model
of tests/fixtures/ as the program would have its own."""

import io
import json
import shutil
import sys
from pathlib import Path

import mido

ROOT = Path(__file__).resolve().parents[1]
TINY = Path(__file__).resolve().parent / "fixtures" / "tiny.onnx"
# The rules engine's weights and centres (rules.json), which a copy of the tiny model is given as those of its search.
RULES_FILE = {key: value for key, value in json.loads(
    (ROOT / "src" / "strings_separator" / "separate" / "rules.json").read_text("utf-8")).items()
    if key in ("weights", "centres")}


def copy_of_tiny(folder: Path, *, fitted: bool = True) -> Path:
    """The tiny model in a folder of its own (separator.onnx, with separator.json beside it); `fitted`: its description
    given weights for its search (the rules' with the network's terms at 0), as the fit of the weights gives a model the
    program renders with."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TINY, folder / "separator.onnx")
    shutil.copyfile(TINY.with_suffix(".json"), folder / "separator.json")
    if fitted:
        changed_description(folder / "separator.onnx", **RULES_FILE)
    return folder / "separator.onnx"


def changed_description(path: Path, **fields):
    """The description beside the model `path` with these fields set."""
    description = json.loads(path.with_suffix(".json").read_text("utf-8"))
    path.with_suffix(".json").write_text(json.dumps({**description, **fields}), encoding="utf-8")


def a_model_that(problem: str, folder: Path, monkeypatch) -> None:
    """The program's model (STRINGS_SEPARATOR_MODEL) made one it cannot use, for that reason (a ModelProblem's value):
    its file is not there, it is no model, it was made for another input, or ONNX Runtime cannot be imported (as on a
    computer it has no build for). The test reads the model afresh (`model.forget`)."""
    from strings_separator.separate.features import FEATURES_VERSION
    from strings_separator.separate.model import MODEL_ENV

    if problem == "missing":
        monkeypatch.setenv(MODEL_ENV, str(folder / "none" / "separator.onnx"))
    elif problem == "broken":
        broken = copy_of_tiny(folder / "broken")
        broken.write_bytes(b"not a model at all")
        monkeypatch.setenv(MODEL_ENV, str(broken))
    elif problem == "version":
        other = copy_of_tiny(folder / "other")
        changed_description(other, features_version=FEATURES_VERSION + 1)
        monkeypatch.setenv(MODEL_ENV, str(other))
    elif problem == "runtime":
        monkeypatch.setenv(MODEL_ENV, str(copy_of_tiny(folder / "good")))
        monkeypatch.setitem(sys.modules, "onnxruntime", None)
    else:
        raise ValueError(problem)


class Failing:
    """An ONNX Runtime session that fails while it runs (as one may: out of memory, say)."""

    def run(self, names, feeds):
        raise RuntimeError("the session failed while it ran")


def without_notes(doc, ids):
    """The document without the notes `ids` (their tracks keep every other note, in order), and the new id of each
    note that stays (a note's id is its place in its track, so the notes after one taken out move up)."""
    from dataclasses import replace

    from strings_separator.project import note_id

    tracks, names = [], {}
    for track in doc.tracks:
        kept = [i for i in range(len(track.notes)) if note_id(track.id, i) not in ids]
        names.update((note_id(track.id, i), note_id(track.id, k)) for k, i in enumerate(kept))
        tracks.append(replace(track, notes=tuple(track.notes[i] for i in kept)))
    return replace(doc, tracks=tuple(tracks)), names


def make_midi(tracks, *, ppq=480, tempos=((0, 120),), time_sigs=((0, 4, 4),), format=1, extra_meta=()):
    """A MIDI file as bytes.

    tracks: a list of dicts, each a track with notes:
      text      [text, ...]: text meta events at the start (left out: none)
      name      the track's name (left out: no name event); name_encoding says how it is written
      channel   0..15 (default: the track's place in the list)
      program   a program change at the start (left out: none)
      notes     [(start beat, length in beats, pitch, velocity), ...]; a length of None leaves the note on
      cc        {controller number: [(beat, value), ...]}
      bends     [(beat, pitch wheel value), ...]
      more      [(channel, [(start beat, length, pitch, velocity), ...])]: notes on other channels of the same track
    tempos: [(beat, bpm)], time_sigs: [(beat, numerator, denominator)], both in a conductor track
    (format 1) or in the one track (format 0). extra_meta: [(beat, mido.MetaMessage)] for the same place.
    """
    def ticks(beat):
        return round(beat * ppq)

    conductor = []
    for beat, bpm in tempos:
        conductor.append((ticks(beat), 0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm))))
    for beat, numerator, denominator in time_sigs:
        conductor.append((ticks(beat), 0, mido.MetaMessage("time_signature", numerator=numerator, denominator=denominator)))
    for beat, message in extra_meta:
        conductor.append((ticks(beat), 0, message))

    made = []
    for place, spec in enumerate(tracks):
        channel = spec.get("channel", place)
        events = []
        if "name" in spec:
            text = spec["name"].encode(spec.get("name_encoding", "utf-8")).decode("latin-1")
            events.append((0, 0, mido.MetaMessage("track_name", name=text)))
        for text in spec.get("text", ()):
            events.append((0, 0, mido.MetaMessage("text", text=text)))
        if spec.get("program") is not None:
            events.append((0, 1, mido.Message("program_change", channel=channel, program=spec["program"])))
        for number, points in spec.get("cc", {}).items():
            for beat, value in points:
                events.append((ticks(beat), 2, mido.Message("control_change", channel=channel, control=number, value=value)))
        for beat, value in spec.get("bends", ()):
            events.append((ticks(beat), 2, mido.Message("pitchwheel", channel=channel, pitch=value)))
        for ch, notes in [(channel, spec.get("notes", ())), *spec.get("more", ())]:
            for start, length, pitch, velocity in notes:
                events.append((ticks(start), 3, mido.Message("note_on", channel=ch, note=pitch, velocity=velocity)))
                if length is not None:
                    events.append((ticks(start + length), 1, mido.Message("note_off", channel=ch, note=pitch, velocity=0)))
        made.append(events)

    file = mido.MidiFile(type=format, ticks_per_beat=ppq)
    if format == 0:
        groups = [conductor + [event for events in made for event in events]]
    else:
        groups = [conductor] + made
    for events in groups:
        track = mido.MidiTrack()
        now = 0
        for tick, _, message in sorted(events, key=lambda e: (e[0], e[1])):
            track.append(message.copy(time=tick - now))
            now = tick
        track.append(mido.MetaMessage("end_of_track", time=0))
        file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


def messages(data):
    """Every message of a MIDI file as (track, tick, bytes): two files that give the same list say the same."""
    file = mido.MidiFile(file=io.BytesIO(data))
    found = []
    for place, track in enumerate(file.tracks):
        now = 0
        for message in track:
            now += message.time
            found.append((place, now, tuple(message.bytes())))
    return found
