"""Makes the sketches of the test pieces: for each entry of samples/sketches.json the files
samples/sketches/<piece>.one.mid, .two.mid and .human.mid, each with its <...>.truth.json.

    uv run python tools/dev/make_sketches.py

What the three are is `strings_separator.sketch.sketches_of`; tests/test_samples.py makes them
again there and compares them with the files.
"""

import json
from pathlib import Path

from strings_separator.midi_io import parse_midi
from strings_separator.sketch import sketches_of, truth_to_json

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def main() -> None:
    entries = json.loads((SAMPLES / "sketches.json").read_text("utf-8"))
    folder = SAMPLES / "sketches"
    folder.mkdir(exist_ok=True)
    for name, entry in entries.items():
        doc = parse_midi((SAMPLES / name).read_bytes())
        for kind, sketch in sketches_of(doc, entry).items():
            stem = f"{Path(name).stem}.{kind}"
            (folder / f"{stem}.mid").write_bytes(sketch.midi)
            truth = json.dumps(truth_to_json(sketch, entry["parts"]), ensure_ascii=False) + "\n"
            (folder / f"{stem}.truth.json").write_text(truth, encoding="utf-8", newline="\n")
            print(f"{stem}.mid: {len(sketch.truth)} notes")


if __name__ == "__main__":
    main()
