"""Where the bars of a file begin."""

from .midi_io import Document


def bar_ticks(doc: Document) -> tuple[int, ...]:
    """The ticks at which the bars begin, the last being the bar line at or after the file's end.
    A change of time signature begins a bar where it stands."""
    ticks = []
    for place, (tick, numerator, denominator) in enumerate(doc.time_sigs):
        last = place + 1 == len(doc.time_sigs)
        until = doc.length if last else doc.time_sigs[place + 1][0]
        bar = max(1, round(doc.ppq * 4 * numerator / denominator))
        at = tick
        while at < until:
            ticks.append(at)
            at += bar
        if last:
            ticks.append(at)
    return tuple(ticks)
