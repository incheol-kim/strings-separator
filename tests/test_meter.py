from helpers import make_midi
from strings_separator.meter import bar_ticks
from strings_separator.midi_io import parse_midi


def test_bars_of_a_file_in_four_four():
    doc = parse_midi(make_midi([{"notes": [(0, 8.5, 60, 80)]}]))          # 4080 ticks long
    assert bar_ticks(doc) == (0, 1920, 3840, 5760)


def test_a_change_of_time_signature_begins_a_bar_where_it_stands():
    doc = parse_midi(make_midi([{"notes": [(0, 9, 60, 80)]}], time_sigs=((0, 4, 4), (4, 3, 4))))   # 4320 ticks
    assert bar_ticks(doc) == (0, 1920, 3360, 4800)
