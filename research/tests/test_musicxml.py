"""The MusicXML reader, on small scores written here: every rule of its timing, pitch and ties."""

import io
import zipfile
from fractions import Fraction as F

import pytest

from lab.musicxml import XNote, _read, read_musicxml

STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def xml(parts, *, names=None, head="", part_list=None) -> bytes:
    """A partwise MusicXML text: `parts` holds, for each part, the texts of its measures."""
    names = names or [f"Part {number}" for number in range(1, len(parts) + 1)]
    if part_list is None:
        part_list = "".join(f'<score-part id="P{number}"><part-name>{name}</part-name></score-part>'
                            for number, name in enumerate(names, 1))
    body = "".join(
        f'<part id="P{number}">'
        + "".join(f'<measure number="{bar}">{text}</measure>' for bar, text in enumerate(measures, 1))
        + "</part>"
        for number, measures in enumerate(parts, 1))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
            '"http://www.musicxml.org/dtds/partwise.dtd">\n'
            f'<score-partwise version="4.0">{head}<part-list>{part_list}</part-list>{body}</score-partwise>'
            ).encode("utf-8")


def attrs(divisions=1, *, time=None, transpose=None, extra="") -> str:
    """`time` is (beats, beat-type); `transpose` is (chromatic, octave-change)."""
    text = f"<divisions>{divisions}</divisions>" if divisions is not None else ""
    if time is not None:
        text += f"<time><beats>{time[0]}</beats><beat-type>{time[1]}</beat-type></time>"
    if transpose is not None:
        chromatic, octave = transpose
        text += (f"<transpose><diatonic>0</diatonic><chromatic>{chromatic}</chromatic>"
                 + (f"<octave-change>{octave}</octave-change>" if octave else "") + "</transpose>")
    return f"<attributes>{text}{extra}</attributes>"


def note(pitch="C4", duration=1, *, voice="1", staff=None, chord=False, tie=(), grace=False, cue=False,
         rest=False, unpitched=False, alter=None, extra="", invisible=False) -> str:
    """A <note>: `pitch` is a step and an octave ("C4", "F#3", "Bb2"), `tie` the types of its <tie>s."""
    parts = []
    if grace:
        parts.append("<grace/>")
    if cue:
        parts.append("<cue/>")
    if chord:
        parts.append("<chord/>")
    if rest:
        parts.append("<rest/>")
    elif unpitched:
        parts.append("<unpitched><display-step>C</display-step><display-octave>5</display-octave></unpitched>")
    else:
        step, octave = pitch[0], pitch[-1]
        if alter is None:
            alter = {"#": 1, "b": -1}.get(pitch[1:-1], 0)
        alter_text = f"<alter>{alter}</alter>" if alter else ""
        parts.append(f"<pitch><step>{step}</step>{alter_text}<octave>{octave}</octave></pitch>")
    if duration is not None and not grace:
        parts.append(f"<duration>{duration}</duration>")
    parts += [f'<tie type="{kind}"/>' for kind in tie]
    parts.append(f"<voice>{voice}</voice><type>quarter</type>")
    if staff is not None:
        parts.append(f"<staff>{staff}</staff>")
    if tie:
        parts.append("<notations>" + "".join(f'<tied type="{kind}"/>' for kind in tie) + "</notations>")
    shown = ' print-object="no"' if invisible else ""
    return f"<note{shown}>{''.join(parts)}{extra}</note>"


def rest(duration=1, *, voice="1", measure=False) -> str:
    whole = ' measure="yes"' if measure else ""
    return f"<note><rest{whole}/><duration>{duration}</duration><voice>{voice}</voice></note>"


def backup(duration) -> str:
    return f"<backup><duration>{duration}</duration></backup>"


def forward(duration) -> str:
    return f"<forward><duration>{duration}</duration></forward>"


def midi(name: str) -> int:
    step, octave = name[0], int(name[-1])
    return (octave + 1) * 12 + STEPS[step] + {"#": 1, "b": -1}.get(name[1:-1], 0)


def plain(part):
    """A part's notes as (onset, length, pitch) only."""
    return [(n.onset, n.length, n.pitch) for n in part.notes]


def zipped(text: bytes, inner="score.xml") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("META-INF/container.xml",
                         '<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
                         f'<rootfile full-path="{inner}"/></rootfiles></container>')
        archive.writestr(inner, text)
    return out.getvalue()


# --- time --------------------------------------------------------------------------------------------


def test_notes_follow_one_another():
    score = read_musicxml(xml([[attrs(2) + note("C4", 2) + note("D4", 1) + note("E4", 1)]]))
    assert plain(score.parts[0]) == [(F(0), F(1), 60), (F(1), F(1, 2), 62), (F(3, 2), F(1, 2), 64)]


def test_a_chord_begins_with_the_note_before_it():
    score = read_musicxml(xml([[attrs(1) + note("C4", 2) + note("E4", 2, chord=True) + note("G4", 2, chord=True)
                                + note("C5", 1)]]))
    assert plain(score.parts[0]) == [(F(0), F(2), 60), (F(0), F(2), 64), (F(0), F(2), 67), (F(2), F(1), 72)]


def test_backup_and_forward_move_the_place():
    measure = (attrs(1) + note("C5", 2) + note("D5", 2)
               + backup(4) + note("C4", 1, voice="2") + forward(2) + note("E4", 1, voice="2"))
    score = read_musicxml(xml([[measure]]))
    assert [(n.onset, n.pitch, n.voice) for n in score.parts[0].notes] == [
        (F(0), 60, "2"), (F(0), 72, "1"), (F(2), 74, "1"), (F(3), 64, "2")]


def test_every_part_begins_a_measure_together():
    # The first part's first measure is a pickup of one beat; the second part has only a rest in it.
    first = [attrs(1, time=(4, 4)) + note("G4", 1), note("C5", 4), note("D5", 4), note("F5", 4)]
    second = [attrs(1, time=(4, 4)) + rest(1, measure=True), note("C3", 4), note("D3", 1) + note("E3", 4), note("F3", 4)]
    score = read_musicxml(xml([first, second]))
    one, two = score.parts
    assert plain(one) == [(F(0), F(1), 67), (F(1), F(4), 72), (F(5), F(4), 74), (F(10), F(4), 77)]
    # Only the second part fills five beats in the third measure: the fourth begins after them in both.
    assert plain(two) == [(F(1), F(4), 48), (F(5), F(1), 50), (F(6), F(4), 52), (F(10), F(4), 53)]
    assert score.length == F(14)


def test_the_beginning_of_every_measure_is_kept():
    score = read_musicxml(xml([[attrs(1, time=(4, 4)) + note("G4", 1), note("C5", 4), note("D5", 4)]]))
    assert score.measures == (F(0), F(1), F(5))
    assert score.length == F(9)
    # One part reaches further in the third measure: the fourth begins where it ended.
    first = [attrs(1, time=(4, 4)) + note("G4", 1), note("C5", 4), note("D5", 4), note("F5", 4)]
    second = [attrs(1, time=(4, 4)) + rest(1, measure=True), note("C3", 4), note("D3", 1) + note("E3", 4), note("F3", 4)]
    score = read_musicxml(xml([first, second]))
    assert score.measures == (F(0), F(1), F(5), F(10))
    assert score.length == F(14)


def test_measures_that_do_not_end_together_are_counted():
    # A part with a time signature of its own: three quarter notes where the other part has two.
    first = [attrs(1, time=(2, 4)) + note("C5", 1) + note("D5", 1), note("E5", 2)]
    second = [attrs(1, time=(3, 4)) + note("C3", 1) + note("D3", 1) + note("E3", 1), note("F3", 2)]
    assert read_musicxml(xml([first, second])).uneven == 1
    # A tuplet rounded to whole divisions in one part leaves it 1/480 of a quarter longer: not counted.
    first = [attrs(480) + note("C5", 721) + note("D5", 720), note("E5", 480)]
    second = [attrs(480) + note("C3", 1440), note("F3", 480)]
    score = read_musicxml(xml([first, second]))
    assert score.uneven == 0
    assert score.measures == (F(0), F(1441, 480))
    assert read_musicxml(xml([[attrs(1) + note("C5", 2)], [attrs(1) + note("C3", 2)]])).uneven == 0


def test_a_triplet_keeps_its_exact_length():
    triplet = "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>"
    score = read_musicxml(xml([[attrs(3) + "".join(note(p, 1, extra=triplet) for p in ("C4", "D4", "E4"))]]))
    assert plain(score.parts[0]) == [(F(0), F(1, 3), 60), (F(1, 3), F(1, 3), 62), (F(2, 3), F(1, 3), 64)]


def test_divisions_may_change_within_a_part():
    score = read_musicxml(xml([[attrs(1) + note("C4", 1), attrs(4) + note("D4", 2) + note("E4", 4)]]))
    assert plain(score.parts[0]) == [(F(0), F(1), 60), (F(1), F(1, 2), 62), (F(3, 2), F(1), 64)]


def test_repeats_are_not_unfolded():
    repeat_start = '<barline location="left"><repeat direction="forward"/></barline>'
    ending_1 = ('<barline location="left"><ending number="1" type="start"/></barline>'
                + note("E4", 4)
                + '<barline location="right"><ending number="1" type="stop"/><repeat direction="backward"/></barline>')
    ending_2 = ('<barline location="left"><ending number="2" type="start"/></barline>' + note("F4", 4)
                + '<barline location="right"><ending number="2" type="discontinue"/></barline>')
    score = read_musicxml(xml([[attrs(1, time=(4, 4)) + repeat_start + note("C4", 4), note("D4", 4), ending_1,
                                ending_2]]))
    assert plain(score.parts[0]) == [(F(0), F(4), 60), (F(4), F(4), 62), (F(8), F(4), 64), (F(12), F(4), 65)]
    assert score.length == F(16)


# --- pitch -------------------------------------------------------------------------------------------


def test_the_contrabass_sounds_an_octave_lower():
    score = read_musicxml(xml([[attrs(1, transpose=(0, -1)) + note("C3", 1)]]))
    assert plain(score.parts[0]) == [(F(0), F(1), 36)]


def test_a_transposing_part_is_read_at_sounding_pitch():
    score = read_musicxml(xml([[attrs(1, transpose=(-2, 0)) + note("D4", 1)]]))
    assert plain(score.parts[0]) == [(F(0), F(1), 60)]
    # A <transpose> that comes in the second measure applies from there on.
    score = read_musicxml(xml([[attrs(1) + note("D4", 1), attrs(None, transpose=(-2, 0)) + note("D4", 1)]]))
    assert plain(score.parts[0]) == [(F(0), F(1), 62), (F(1), F(1), 60)]


def test_alterations_are_read_and_quarter_tones_rounded_halves_upward():
    measure = attrs(1) + "".join(note("B4", 1, alter=alter) for alter in ("-1", "2", "-0.5", "0.5", "1.5", "-1.5"))
    score = read_musicxml(xml([[measure]]))
    assert [n.pitch for n in score.parts[0].notes] == [70, 73, 71, 72, 73, 70]


# --- ties --------------------------------------------------------------------------------------------


def test_a_tie_makes_one_note():
    # Three ties over two bar lines: one note as long as the four.
    first = attrs(1, time=(2, 4)) + note("C4", 1) + note("G4", 1, tie=("start",))
    score = read_musicxml(xml([[first, note("G4", 2, tie=("stop", "start")), note("G4", 1, tie=("stop", "start"))
                                + note("G4", 1, tie=("stop",))]]))
    assert plain(score.parts[0]) == [(F(0), F(1), 60), (F(1), F(5), 67)]


def test_a_tie_in_a_chord_joins_only_its_own_pitch():
    first = attrs(1) + note("C4", 2, tie=("start",)) + note("E4", 2, chord=True)
    second = note("C4", 1, tie=("stop",)) + note("E4", 1, chord=True) + note("D4", 1)
    score = read_musicxml(xml([[first, second]]))
    assert plain(score.parts[0]) == [(F(0), F(3), 60), (F(0), F(2), 64), (F(2), F(1), 64), (F(3), F(1), 62)]


def test_a_tie_without_its_partner_stays_as_it_is():
    # A start whose next note is another pitch, and a stop with nothing before it.
    measure = attrs(1) + note("C4", 2, tie=("start",)) + note("D4", 1, tie=("stop",)) + note("E4", 1)
    score, unpaired = _read(xml([[measure]]))
    assert plain(score.parts[0]) == [(F(0), F(2), 60), (F(2), F(1), 62), (F(3), F(1), 64)]
    assert unpaired == {"start": 1, "stop": 1}
    # A stop that begins later than the start ends does not join either.
    score, unpaired = _read(xml([[attrs(1) + note("C4", 1, tie=("start",)) + rest(1) + note("C4", 1, tie=("stop",))]]))
    assert plain(score.parts[0]) == [(F(0), F(1), 60), (F(2), F(1), 60)]
    assert unpaired == {"start": 1, "stop": 1}


def test_a_tie_joins_across_voices_and_prefers_its_own_voice():
    # Two voices hold C4 tied over the bar line; each stop finds the start of its own voice.
    first = attrs(1) + note("C4", 1, voice="1", tie=("start",)) + backup(1) + note("C4", 1, voice="2", tie=("start",))
    second = note("C4", 2, voice="2", tie=("stop",)) + backup(2) + note("C4", 1, voice="1", tie=("stop",))
    score = read_musicxml(xml([[first, second]]))
    assert [(n.onset, n.length, n.voice) for n in score.parts[0].notes] == [(F(0), F(2), "1"), (F(0), F(3), "2")]
    # With no start in its own voice, a stop takes the one of another voice (as when a part's voices cross).
    first = attrs(1) + note("C4", 1, voice="1", tie=("start",))
    score, unpaired = _read(xml([[first, note("C4", 1, voice="2", tie=("stop",))]]))
    assert [(n.onset, n.length, n.voice) for n in score.parts[0].notes] == [(F(0), F(2), "1")]
    assert unpaired == {"start": 0, "stop": 0}
    # Within one measure the first voice is written whole before the second: here the stop comes first in the file.
    measure = (attrs(1) + rest(1) + note("C4", 1, voice="1", tie=("stop",)) + backup(2)
               + note("C4", 1, voice="2", tie=("start",)) + rest(1, voice="2"))
    score, unpaired = _read(xml([[measure]]))
    assert [(n.onset, n.length, n.voice) for n in score.parts[0].notes] == [(F(0), F(2), "2")]
    assert unpaired == {"start": 0, "stop": 0}


def test_two_voices_may_sound_the_same_pitch_at_once():
    measure = attrs(1) + note("C4", 2, voice="1") + backup(2) + note("C4", 2, voice="2")
    score = read_musicxml(xml([[measure]]))
    assert [(n.onset, n.length, n.pitch, n.voice) for n in score.parts[0].notes] == [
        (F(0), F(2), 60, "1"), (F(0), F(2), 60, "2")]


# --- what is left out --------------------------------------------------------------------------------


def test_grace_cue_and_unpitched_are_left_out_and_counted():
    measure = (attrs(1) + note("B3", grace=True) + note("C4", 1) + note("D4", 1, cue=True)
               + note(duration=1, unpitched=True) + rest(1))
    score = read_musicxml(xml([[measure, note("E4", 1)]]))
    part = score.parts[0]
    # The cue note and the unpitched note still take their time: the next measure begins after them.
    assert plain(part) == [(F(0), F(1), 60), (F(4), F(1), 64)]
    assert part.left_out == {"grace": 1, "cue": 1, "unpitched": 1}
    assert read_musicxml(xml([[attrs(1) + note("C4", 1)]])).parts[0].left_out == {}  # a kind with none is absent


def test_invisible_notes_are_left_out_and_counted():
    # MuseScore's device for a turn between two beats: an invisible note under the visible one, carrying the sign.
    measure = (attrs(1) + note("F5", 2) + note("A5", 2) + backup(4) + rest(1, voice="2")
               + note("F5", 1, voice="2", invisible=True, extra="<notations><ornaments><turn/></ornaments></notations>")
               + note("G5", 1, voice="2", invisible=True) + note("E5", 1, voice="2"))
    part = read_musicxml(xml([[measure]])).parts[0]
    assert plain(part) == [(F(0), F(2), 77), (F(2), F(2), 81), (F(3), F(1), 76)]  # they still take their time
    assert part.left_out == {"invisible": 2}


NO_HEAD = "<notehead>none</notehead>"


def test_notes_without_a_notehead_are_invisible_too():
    # The same device written another way: a note with no head (and no stem) in a second voice, carrying the turn.
    measure = (attrs(1) + note("F5", 2) + note("A5", 2) + backup(4) + rest(1, voice="2")
               + note("C5", 1, voice="2", extra=NO_HEAD + "<notations><ornaments><turn/></ornaments></notations>")
               + rest(1, voice="2") + note("E5", 1, voice="2"))
    part = read_musicxml(xml([[measure, note("D5", 4)]])).parts[0]
    assert plain(part) == [(F(0), F(2), 77), (F(2), F(2), 81), (F(3), F(1), 76), (F(4), F(4), 74)]
    assert part.left_out == {"invisible": 1}


def test_a_chord_member_without_a_notehead_is_left_out_and_the_chord_keeps_its_time():
    measure = (attrs(1) + note("C4", 2) + note("E4", 2, chord=True, extra=NO_HEAD) + note("G4", 2, chord=True)
               + note("D4", 1, extra=NO_HEAD) + note("F4", 1, chord=True) + note("A4", 1))
    part = read_musicxml(xml([[measure]])).parts[0]
    # A chord whose first note has no head: its other notes still begin with it, and the time after it is right.
    assert plain(part) == [(F(0), F(2), 60), (F(0), F(2), 67), (F(2), F(1), 65), (F(3), F(1), 69)]
    assert part.left_out == {"invisible": 2}


def test_a_note_tied_into_one_without_a_notehead_is_not_lengthened():
    # As with print-object="no": the hidden continuation is left out, and the visible note stays as it is written.
    measure = attrs(1) + note("C4", 2, tie=("start",)) + note("C4", 2, tie=("stop",), extra=NO_HEAD)
    score, unpaired = _read(xml([[measure]]))
    assert plain(score.parts[0]) == [(F(0), F(2), 60)]
    assert score.parts[0].left_out == {"invisible": 1}
    assert unpaired == {"start": 1, "stop": 0}


def test_a_notehead_of_another_shape_is_a_note():
    for shape in ("diamond", "x", "slash"):
        part = read_musicxml(xml([[attrs(1) + note("C4", 1, extra=f"<notehead>{shape}</notehead>")]])).parts[0]
        assert plain(part) == [(F(0), F(1), 60)] and part.left_out == {}, shape


def test_voice_and_staff_are_kept():
    measure = attrs(1, extra="<staves>2</staves>") + note("C5", 1, staff=1) + backup(1) + note("C3", 1, voice="5", staff=2)
    notes = read_musicxml(xml([[measure]])).parts[0].notes
    assert notes == (XNote(F(0), F(1), 48, "5", 2), XNote(F(0), F(1), 72, "1", 1))
    assert read_musicxml(xml([[attrs(1) + note("C4", 1)]])).parts[0].notes[0].staff == 1


def test_notes_are_in_the_order_of_onset_pitch_and_length():
    measure = attrs(1) + note("G4", 2) + note("C4", 1, chord=True) + backup(2) + note("C4", 2, voice="2") + backup(2) \
        + note("E4", 1, voice="3")
    notes = read_musicxml(xml([[measure]])).parts[0].notes
    assert [(n.onset, n.pitch, n.length) for n in notes] == [(F(0), 60, F(1)), (F(0), 60, F(2)), (F(0), 64, F(1)),
                                                              (F(0), 67, F(2))]


# --- the score ---------------------------------------------------------------------------------------


def test_tempo_and_meter_are_read():
    direction = '<direction><direction-type><words>Adagio</words></direction-type><sound tempo="72"/></direction>'
    first = [attrs(1, time=(4, 4)) + note("C4", 4), direction + note("D4", 4), attrs(None, time=(3, 4)) + note("E4", 3)]
    second = [attrs(1, time=(4, 4)) + note("C3", 4), '<sound tempo="50"/>' + note("D3", 4), note("E3", 3)]
    score = read_musicxml(xml([first, second]))
    assert score.tempos == ((F(4), 72.0),)  # the second part's tempo is not read
    assert score.meters == ((F(0), 4, 4), (F(8), 3, 4))


def test_time_signatures_a_midi_file_cannot_hold_are_skipped():
    composite = "<attributes><time><beats>3+2</beats><beat-type>8</beat-type></time></attributes>"
    senza_misura = "<attributes><time><senza-misura/></time></attributes>"
    two_kinds = ("<attributes><time><beats>3</beats><beat-type>8</beat-type><beats>2</beats><beat-type>4</beat-type>"
                 "</time></attributes>")
    measures = [attrs(2, time=(4, 4)) + note("C4", 8), composite + note("D4", 5), senza_misura + note("E4", 2),
                two_kinds + note("F4", 7)]
    score = read_musicxml(xml([measures]))
    assert score.meters == ((F(0), 4, 4), (F(4), 5, 8))  # "3+2" is five beats; the last two are skipped


def test_a_tempo_stands_where_it_is_written_in_its_measure():
    measure = attrs(2) + note("C4", 2) + '<sound tempo="90.5"/>' + note("D4", 1) + backup(3) + note("E4", 1, voice="2") \
        + '<direction><direction-type><words>x</words></direction-type><sound tempo="60"/></direction>'
    score = read_musicxml(xml([[measure]]))
    assert score.tempos == ((F(1, 2), 60.0), (F(1), 90.5))
    # Of two tempos at one time the one written later holds, as in a MIDI file.
    score = read_musicxml(xml([[attrs(1) + '<sound tempo="60"/><sound tempo="61"/>' + note("C4", 1)]]))
    assert score.tempos == ((F(0), 61.0),)


def test_the_offset_of_a_tempo_moves_it():
    # MuseScore writes a direction before the next note of the part and says by <offset> where it really is: with
    # sound="yes" (MuseScore 4) and without it (MuseScore 3, for the very same thing).
    def direction(tempo, offset, sound):
        shown = ' sound="yes"' if sound else ""
        return (f'<direction><direction-type><words>rit.</words></direction-type><offset{shown}>{offset}</offset>'
                f'<sound tempo="{tempo}"/></direction>')

    measure = attrs(4) + note("C4", 24) + direction(70, -16, False) + direction(60, -8, True) + note("D4", 4)
    score = read_musicxml(xml([[measure]]))
    assert score.tempos == ((F(2), 70.0), (F(4), 60.0))
    # One that would go back past the start of the score begins with it.
    score = read_musicxml(xml([[attrs(4) + note("C4", 4) + direction(50, -8, True) + note("D4", 4)]]))
    assert score.tempos == ((F(0), 50.0),)


def test_title_composer_and_length():
    head = ('<work><work-title>Quartet\n   in G</work-title></work><movement-title>Allegro</movement-title>'
            '<identification><creator type="lyricist">Someone</creator>'
            '<creator type="composer"> A. Composer </creator></identification>')
    score = read_musicxml(xml([[attrs(1) + note("C4", 3)]], head=head))
    assert (score.title, score.composer, score.length) == ("Quartet in G", "A. Composer", F(3))
    score = read_musicxml(xml([[attrs(1) + note("C4", 3)]], head="<movement-title>Allegro</movement-title>"))
    assert (score.title, score.composer) == ("Allegro", "")
    assert read_musicxml(xml([[attrs(1) + note("C4", 3)]])).title == ""


def test_part_names_and_ids_are_kept():
    part_list = ('<score-part id="P1"><part-name>  Violin\n      1  </part-name></score-part>'
                 '<score-part id="P2"><part-name/><score-instrument id="P2-I1">'
                 '<instrument-name>Viola</instrument-name></score-instrument></score-part>')
    score = read_musicxml(xml([[attrs(1) + note("C4", 1)], [attrs(1) + note("C3", 1)]], part_list=part_list))
    assert [(part.id, part.name) for part in score.parts] == [("P1", "Violin 1"), ("P2", "Viola")]


def test_a_compressed_file_is_read():
    text = xml([[attrs(2, time=(3, 4)) + note("C4", 2) + note("D4", 4)], [attrs(1) + note("C3", 3)]])
    assert read_musicxml(zipped(text, "inner/score.musicxml")) == read_musicxml(text)


# --- refusals ----------------------------------------------------------------------------------------


def test_a_file_that_is_no_musicxml_is_refused():
    with pytest.raises(ValueError, match="not MusicXML"):
        read_musicxml(b"MThd\x00\x00\x00\x06")
    with pytest.raises(ValueError, match="score-partwise"):
        read_musicxml(b'<?xml version="1.0"?><score-timewise version="4.0"></score-timewise>')
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("score.xml", xml([[attrs(1) + note("C4", 1)]]))
    with pytest.raises(ValueError, match="container.xml"):
        read_musicxml(archive.getvalue())


def test_a_note_without_a_duration_is_refused_with_its_place():
    with pytest.raises(ValueError, match=r"measure 2.*P1|P1.*measure 2"):
        read_musicxml(xml([[attrs(1) + note("C4", 1), note("D4", None)]]))


def test_parts_of_different_lengths_are_refused():
    with pytest.raises(ValueError, match="measures"):
        read_musicxml(xml([[attrs(1) + note("C4", 1), note("D4", 1)], [attrs(1) + note("C3", 1)]]))


def test_broken_timing_and_impossible_pitches_are_refused():
    with pytest.raises(ValueError, match="divisions"):
        read_musicxml(xml([[note("C4", 1)]]))
    with pytest.raises(ValueError, match="backup"):
        read_musicxml(xml([[attrs(1) + note("C4", 1) + backup(2) + note("D4", 1)]]))
    with pytest.raises(ValueError, match="pitch"):
        read_musicxml(xml([[attrs(1, transpose=(0, -2)) + note("C0", 1)]]))
    for broken in ("<step>H</step><octave>4</octave>", "<step>C</step>"):
        with pytest.raises(ValueError, match="pitch"):
            read_musicxml(xml([[attrs(1) + f"<note><pitch>{broken}</pitch><duration>1</duration></note>"]]))
