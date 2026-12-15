"""Reading a MusicXML score into the notes of each part: when each begins, how long it sounds and at which
sounding pitch, with the tempos and time signatures of the first part.

Times are quarter notes from the start of the score, as exact fractions: a note's <duration> divided by the
<divisions> of its part at that moment. The duration is already the sounding length (tuplets included), so a
triplet keeps its third exactly. The measures of the parts are matched by their order, and the n-th measure
begins in every part at the same time: where the part that went furthest in the measure before ended. So a
pickup, a part that overfills one measure or a part whose tuplet was rounded never moves the parts apart.
Where each measure begins is kept (`measures`: bar lines that agree with the score after pickups), and the
measures whose parts end apart by more than a rounding are counted (`uneven`). Repeats are not unfolded: every
measure is read once, in the order of the file.

What is not a note its part plays is left out and counted in its part's `left_out`: grace notes (they have no
duration), cue notes (another part's music printed small), unpitched notes (percussion) and invisible notes
(print-object="no", or a notehead of "none": MuseScore's devices for placing an ornament's sign, anchoring a
slur or playing an ornament back; the visible note already carries what they mean). They still take their
time, as rests do.
"""

import io
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction

_STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_LEFT_OUT = ("grace", "cue", "unpitched", "invisible")  # the kinds a part's left_out counts, in this order
# Parts that end a measure further apart than this do so on purpose, not by a tuplet rounded to whole divisions
# (which leaves at most a few 480ths): MuseScore's local time signatures, whose staff it exports unstretched.
_UNEVEN = Fraction(1, 16)


@dataclass(frozen=True)
class XNote:
    onset: Fraction  # quarter notes from the start of the score
    length: Fraction  # quarter notes
    pitch: int  # the sounding pitch, as a MIDI note number
    voice: str
    staff: int


@dataclass(frozen=True)
class XPart:
    id: str
    name: str
    notes: tuple[XNote, ...]  # in the order of onset, pitch, length
    left_out: dict[str, int]  # the notes not read, by kind (grace, cue, unpitched, invisible: not printed or no
    # notehead); a kind with none is absent


@dataclass(frozen=True)
class XScore:
    parts: tuple[XPart, ...]
    tempos: tuple[tuple[Fraction, float], ...]  # (time, quarter notes per minute), of the first part
    meters: tuple[tuple[Fraction, int, int], ...]  # (time, beats, beat type), of the first part
    measures: tuple[Fraction, ...]  # where each measure begins, in order: one for every measure of the file
    length: Fraction  # where the last measure ends
    uneven: int  # measures whose parts end more than 1/16 of a quarter note apart (see _UNEVEN)
    title: str
    composer: str


def read_musicxml(data: bytes) -> XScore:
    """The score in a MusicXML file's bytes, compressed (.mxl) or not. Raises ValueError, with the reason,
    for what is no MusicXML or what cannot be read exactly."""
    return _read(data)[0]


@dataclass
class _Played:
    """A note as written, before the ties join it to the notes before and after."""

    onset: Fraction
    length: Fraction
    pitch: int
    voice: str
    staff: int
    starts: bool  # a <tie type="start">: it sounds on into the next note of its pitch
    stops: bool  # a <tie type="stop">: it goes on sounding the note before


class _Part:
    """One part, read measure by measure: its divisions and transposition carry from one measure to the next."""

    def __init__(self, element: ET.Element, first: bool):
        self.id = element.get("id", "")
        self.first = first  # the first part's tempos and time signatures are the score's
        self.divisions: Fraction | None = None
        self.transpose = 0  # semitones from the written pitch to the sounding one
        self.played: list[_Played] = []
        self.left_out = dict.fromkeys(_LEFT_OUT, 0)
        self.tempos: list[tuple[Fraction, float]] = []
        self.meters: list[tuple[Fraction, int, int]] = []

    def read(self, measure: ET.Element, number: str, start: Fraction) -> Fraction:
        """Reads a measure that begins at `start`; returns how far into it the part went."""
        place = furthest = Fraction(0)
        chord_onset = Fraction(0)  # where the last note that was no chord note began

        def where() -> str:
            return f"part {self.id}, measure {number}"

        for child in measure:
            tag = child.tag
            if tag == "note":
                if child.find("grace") is not None:  # no duration: it takes no time
                    if child.find("rest") is None:
                        self.left_out["grace"] += 1
                    continue
                if child.find("duration") is None:
                    raise ValueError(f"{where()}: a note that is no grace note has no <duration>")
                length = self._quarters(child.findtext("duration"), where)
                if child.find("chord") is not None:
                    onset = chord_onset
                else:
                    onset = chord_onset = place
                    place += length
                    furthest = max(furthest, place)
                if child.find("rest") is not None:
                    continue
                kind = ("cue" if child.find("cue") is not None
                        else "unpitched" if child.find("unpitched") is not None
                        else "invisible" if child.get("print-object") == "no"
                        or (child.findtext("notehead") or "").strip() == "none" else None)
                if kind is not None:
                    self.left_out[kind] += 1
                    continue
                ties = {tie.get("type") for tie in child.findall("tie")}  # <tied> is only the drawing
                self.played.append(_Played(
                    start + onset, length, self._pitch(child, where), (child.findtext("voice") or "1").strip(),
                    int(child.findtext("staff") or 1), "start" in ties, "stop" in ties))
            elif tag == "backup":
                place -= self._quarters(child.findtext("duration"), where)
                if place < 0:
                    raise ValueError(f"{where()}: a <backup> goes back past the start of the measure")
            elif tag == "forward":
                place += self._quarters(child.findtext("duration"), where)
                furthest = max(furthest, place)
            elif tag == "attributes":
                self._attributes(child, start + place)
            elif tag in ("direction", "sound") and self.first:
                sound = child if tag == "sound" else child.find("sound")
                if sound is not None and sound.get("tempo") is not None:
                    # MuseScore writes a direction before the next note of the part and puts by <offset> where it
                    # really stands (MuseScore 4 adds sound="yes", MuseScore 3 means the same without it).
                    offset = child.findtext("offset") if tag == "direction" else None
                    shift = self._quarters(offset, where) if offset is not None else Fraction(0)
                    self.tempos.append((max(Fraction(0), start + place + shift), float(sound.get("tempo"))))
        return furthest

    def _quarters(self, amount: str | None, where) -> Fraction:
        """An amount in divisions (a duration, an offset) in quarter notes."""
        if amount is None:
            raise ValueError(f"{where()}: a <backup> or <forward> has no <duration>")
        if self.divisions is None:
            raise ValueError(f"{where()}: a duration comes before the part's <divisions>")
        return Fraction(amount.strip()) / self.divisions

    def _pitch(self, note: ET.Element, where) -> int:
        pitch = note.find("pitch")
        if pitch is None:
            raise ValueError(f"{where()}: a note has neither <pitch>, <unpitched> nor <rest>")
        step, octave, alter = (pitch.findtext(tag) for tag in ("step", "octave", "alter"))
        if (step or "").strip() not in _STEPS or not (octave or "").strip().isdigit():
            raise ValueError(f"{where()}: a pitch without a step from A to G or without an octave")
        # A quarter tone (an <alter> of 0.5) goes to the nearest semitone, a half upward.
        semitones = math.floor(Fraction(alter.strip()) + Fraction(1, 2)) if alter else 0
        sounding = (int(octave) + 1) * 12 + _STEPS[step.strip()] + semitones + self.transpose
        if not 0 <= sounding <= 127:
            raise ValueError(f"{where()}: a sounding pitch out of MIDI's range ({sounding})")
        return sounding

    def _attributes(self, attributes: ET.Element, at: Fraction) -> None:
        divisions = attributes.findtext("divisions")
        if divisions is not None:
            self.divisions = Fraction(divisions.strip())
        transpose = attributes.find("transpose")
        if transpose is not None:
            self.transpose = (int(transpose.findtext("chromatic") or 0)
                              + 12 * int(transpose.findtext("octave-change") or 0))
        if self.first:
            for time in attributes.findall("time"):
                beats, beat_type = time.findtext("beats") or "", time.findtext("beat-type") or ""
                # "3+2" is five beats; what a MIDI time signature cannot hold (senza misura, 3/8+2/4) is skipped.
                if len(time.findall("beats")) == 1 and re.fullmatch(r"\d+(\+\d+)*", beats.strip()) \
                        and beat_type.strip().isdigit():
                    self.meters.append((at, sum(int(n) for n in beats.split("+")), int(beat_type)))

    def notes(self) -> tuple[tuple[XNote, ...], dict[str, int]]:
        """The part's notes with their ties joined, and the ties that found no partner."""
        notes, unpaired = _tied(self.played)
        return tuple(sorted(notes, key=lambda n: (n.onset, n.pitch, n.length, n.voice, n.staff))), unpaired


def _tied(played: list[_Played]) -> tuple[list[XNote], dict[str, int]]:
    """Joins each note a tie stops to the note the tie started: the one of the same pitch that ends where it
    begins, whatever its voice or staff (the voice of its own when there are two). A tie that finds no partner
    leaves its note as it is written."""
    waiting: dict[tuple[Fraction, int], list[_Played]] = defaultdict(list)  # (end, pitch) -> notes tied onward
    joined: list[_Played] = []
    stops_alone = 0
    for note in sorted(played, key=lambda n: n.onset):  # stable: at one time in the order written
        held = None
        if note.stops:
            candidates = waiting.get((note.onset, note.pitch))
            if candidates:
                held = next((c for c in candidates if c.voice == note.voice), candidates[0])
                candidates.remove(held)
                held.length += note.length
            else:
                stops_alone += 1
        if held is None:
            held = note
            joined.append(note)
        if note.starts:
            waiting[(held.onset + held.length, held.pitch)].append(held)
    starts_alone = sum(len(notes) for notes in waiting.values())
    return ([XNote(n.onset, n.length, n.pitch, n.voice, n.staff) for n in joined],
            {"start": starts_alone, "stop": stops_alone})


def _root(data: bytes) -> ET.Element:
    """The <score-partwise> of a file, read from the zip (.mxl) when it is one."""
    if zipfile.is_zipfile(io.BytesIO(data)):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                try:
                    container = ET.fromstring(archive.read("META-INF/container.xml"))
                except KeyError:
                    raise ValueError("a compressed MusicXML file must hold META-INF/container.xml") from None
                rootfile = next((e for e in container.iter() if e.tag.rpartition("}")[2] == "rootfile"), None)
                if rootfile is None or not rootfile.get("full-path"):
                    raise ValueError("META-INF/container.xml names no score")
                data = archive.read(rootfile.get("full-path"))
        except (zipfile.BadZipFile, KeyError, ET.ParseError) as error:
            raise ValueError(f"not MusicXML: a broken compressed file ({error})") from None
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError(f"not MusicXML: {error}") from None
    if root.tag != "score-partwise":
        raise ValueError(f"not MusicXML this reader reads: <{root.tag}>, where <score-partwise> was expected")
    return root


def _plain(text: str | None) -> str:
    """Runs of white space made one blank, the ends trimmed."""
    return " ".join((text or "").split())


def _last_at_each_time(changes):
    """Changes as (time, ...) in the order written: by time, of those at one time the last written (as a later
    tempo or time signature at one tick of a MIDI file holds)."""
    at = {}
    for change in sorted(changes, key=lambda c: c[0]):
        at[change[0]] = change
    return tuple(at.values())


def _read(data: bytes) -> tuple[XScore, dict[str, int]]:
    """The score, and how many ties found no partner: {"start": ..., "stop": ...} over all its parts."""
    root = _root(data)
    names = {}
    for score_part in root.findall("part-list/score-part"):
        name = _plain(score_part.findtext("part-name"))
        names[score_part.get("id")] = name or _plain(score_part.findtext("score-instrument/instrument-name"))
    elements = root.findall("part")
    if not elements:
        raise ValueError("the score has no parts")
    measures = [element.findall("measure") for element in elements]
    if len({len(of_part) for of_part in measures}) > 1:
        counts = ", ".join(f"{element.get('id')} {len(of_part)}" for element, of_part in zip(elements, measures))
        raise ValueError(f"the parts have different numbers of measures ({counts})")
    parts = [_Part(element, first=index == 0) for index, element in enumerate(elements)]
    start, starts, uneven = Fraction(0), [], 0
    for index in range(len(measures[0])):
        starts.append(start)
        reached = [part.read(of_part[index], of_part[index].get("number") or str(index + 1), start)
                   for part, of_part in zip(parts, measures)]
        if max(reached) - min(reached) > _UNEVEN:
            uneven += 1
        start += max(reached)

    read_parts, unpaired = [], {"start": 0, "stop": 0}
    for part in parts:
        notes, alone = part.notes()
        unpaired = {kind: unpaired[kind] + alone[kind] for kind in unpaired}
        left_out = {kind: count for kind, count in part.left_out.items() if count}
        read_parts.append(XPart(part.id, names.get(part.id, ""), notes, left_out))
    composer = next((_plain(creator.text) for creator in root.findall("identification/creator")
                     if creator.get("type") == "composer"), "")
    score = XScore(tuple(read_parts), _last_at_each_time(parts[0].tempos), _last_at_each_time(parts[0].meters),
                   tuple(starts), start, uneven,
                   _plain(root.findtext("work/work-title")) or _plain(root.findtext("movement-title")), composer)
    return score, unpaired
