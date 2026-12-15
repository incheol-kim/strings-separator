"""Fetches the training scores into data/raw/ (which is not in git) and checks them.

    uv run python fetch_data.py                 fetch what is missing or wrong, then check
    uv run python fetch_data.py --check         check only; the exit code is 1 when anything is missing or
                                                wrong, or a file is there that no manifest names
    uv run python fetch_data.py --pin quartets  make the manifest again from what the remote holds now
                                                (orchestra, musicnet likewise); a deliberate step:
                                                it moves the commit every later run works on
"""

import argparse
import sys
from pathlib import Path

from lab.fetch import SOURCES, FetchError, check_fetched, fetch, load_manifest, pin

HERE = Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
MANIFESTS = HERE / "manifests"


def check(raw_dir: Path = RAW, manifests_dir: Path = MANIFESTS) -> int:
    _, said = check_fetched(raw_dir, manifests_dir)
    if said:
        print("\n".join(said))
        return 1
    print("All files are there and as the manifests name them, and nothing else.")
    return 0


def main(argv: list[str], *, raw_dir: Path = RAW, manifests_dir: Path = MANIFESTS) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="check only")
    parser.add_argument("--pin", choices=sorted(SOURCES), help="make one manifest again")
    args = parser.parse_args(argv)
    try:
        if args.pin:
            pin(args.pin, raw_dir / args.pin, manifests_dir / f"{args.pin}.json")
            return 0
        if args.check:
            return check(raw_dir, manifests_dir)
        manifests = sorted(manifests_dir.glob("*.json"))
        if not manifests:
            print("There are no manifests. Make them with --pin <source> first.")
            return 1
        for manifest in manifests:
            _, entries = load_manifest(manifest)
            fetch(raw_dir / manifest.stem, entries)
            print(f"{manifest.stem}: {len(entries)} files are there")
    except FetchError as error:
        print(f"Fetching failed: {error}")
        return 1
    return check(raw_dir, manifests_dir)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
