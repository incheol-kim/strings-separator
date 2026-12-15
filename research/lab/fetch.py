"""Fetching the training scores, and knowing they are the very same files every time.

A manifest (manifests/<source>.json) lists every file to fetch with its address, its size and its
SHA-256, and names the commit (or the Zenodo record) the addresses belong to. `fetch` brings what is
missing or wrong, `problems` says what is missing or wrong, and `pin` makes a manifest from what the
remote holds now. Nothing else in the research uses the network.
"""

import hashlib
import http.client
import json
import re
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

USER_AGENT = "data-fetch/1.0"  # says nothing of the project, the owner or this computer
CHUNK = 1 << 20
TRIES = 3  # the first try and two more

HEAD_KEYS = ("source", "licence", "origin")


class FetchError(RuntimeError):
    """A file could not be fetched, or what came is not the file the manifest names."""


@dataclass(frozen=True)
class Entry:
    path: str  # under data/raw/<source>/
    url: str
    bytes: int
    sha256: str


def http_get(url: str) -> Iterator[bytes]:
    """The answer to `url` in chunks, so that a file is never held in memory whole."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as answer:
        while chunk := answer.read(CHUNK):
            yield chunk


def _check_path(path: str) -> None:
    """A manifest is data from the repository, but a path that leaves its folder would write elsewhere."""
    parts = path.split("/")
    if (not path or path.startswith("/") or "\\" in path or re.match(r"^[A-Za-z]:", path)
            or any(part in ("", ".", "..") for part in parts)):
        raise ValueError(f"path leaves its folder or is not a plain relative path: {path!r}")


def load_manifest(file: Path) -> tuple[dict, tuple[Entry, ...]]:
    data = json.loads(file.read_text("utf-8"))
    head = {key: value for key, value in data.items() if key != "files"}
    entries = tuple(Entry(f["path"], f["url"], f["bytes"], f["sha256"]) for f in data["files"])
    for entry in entries:
        _check_path(entry.path)
    return head, entries


def write_manifest(file: Path, head: dict, entries: Iterable[Entry]) -> None:
    """Fixed order of keys, UTF-8, `\\n`: the same fetch gives the same bytes."""
    files = [{"path": e.path, "url": e.url, "bytes": e.bytes, "sha256": e.sha256}
             for e in sorted(entries, key=lambda e: e.path)]
    text = json.dumps({**head, "files": files}, ensure_ascii=False, indent=1) + "\n"
    file.write_bytes(text.encode("utf-8"))


def _sha256_of(file: Path) -> str:
    digest = hashlib.sha256()
    with file.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _problem(root: Path, entry: Entry) -> str | None:
    file = root / entry.path
    if not file.is_file():
        return f"missing: {entry.path}"
    size = file.stat().st_size
    if size != entry.bytes:
        return f"size differs: {entry.path} ({size} bytes, the manifest says {entry.bytes})"
    if _sha256_of(file) != entry.sha256:
        return f"sha256 differs: {entry.path}"
    return None


def problems(root: Path, entries: Iterable[Entry]) -> list[str]:
    """What is missing or wrong under `root`; empty when everything is as the manifest says."""
    return [line for entry in entries if (line := _problem(root, entry))]


def strays(root: Path, entries: Iterable[Entry]) -> list[str]:
    """The files under `root` that no entry names, sorted: a file left by an earlier pin, or one copied in by
    hand (an annotation file, say). Whatever reads the fetched data would take it for data."""
    named = {entry.path for entry in entries}
    if not root.is_dir():
        return []
    found = (file.relative_to(root).as_posix() for file in root.rglob("*") if file.is_file())
    return sorted(path for path in found if path not in named)


FETCH_IT = ("The data is not there, or it is not what the manifests name. Fetch it with: uv run python fetch_data.py "
            "(in the research folder).")
REMOVE_THEM = ("There are files under data/raw that no manifest names (left by an earlier pin, or copied in by "
               "hand): remove them, or they would be read as data. `uv run python fetch_data.py --check` lists them "
               "(in the research folder).")
SHOWN = 10  # the most problems listed


def check_fetched(raw_dir: Path, manifests_dir: Path, names: Iterable[str] | None = None
                  ) -> tuple[dict[str, tuple[Entry, ...]], list[str]]:
    """The fetched data of the sources `names` (every manifest of `manifests_dir` when None) against their
    manifests: the entries of each manifest, and what `fetch_data.py --check` says when anything is missing,
    wrong or not named (a sentence for each kind, then the problems by source); nothing when the data is exactly
    what the manifests name."""
    if names is None:
        names = sorted(file.stem for file in manifests_dir.glob("*.json"))
        wrong = [] if names else ["manifests: there are none"]
    else:
        names, wrong = sorted(names), []
    entries, unnamed = {}, []
    for name in names:
        file = manifests_dir / f"{name}.json"
        if not file.exists():
            wrong.append(f"{name}: there is no manifest")
            continue
        _, entries[name] = load_manifest(file)
        wrong += [f"{name}: {line}" for line in problems(raw_dir / name, entries[name])]
        unnamed += [f"{name}: no manifest names: {path}" for path in strays(raw_dir / name, entries[name])]
    if not wrong and not unnamed:
        return entries, []
    found = sorted(wrong + unnamed)
    return entries, [*([FETCH_IT] if wrong else []), *([REMOVE_THEM] if unnamed else []),
                     *(f"  {line}" for line in found[:SHOWN]),
                     *([f"  ... and {len(found) - SHOWN} more"] if len(found) > SHOWN else [])]


def _download(url: str, part: Path, get: Callable[[str], Iterable[bytes]]) -> tuple[int, str]:
    """Streams `url` into `part`; returns (size, SHA-256) of what came. Retries a broken request."""
    for attempt in range(TRIES):
        digest, size = hashlib.sha256(), 0
        try:
            with part.open("wb") as handle:
                for chunk in get(url):
                    handle.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
            return size, digest.hexdigest()
        except (OSError, http.client.HTTPException) as error:
            part.unlink(missing_ok=True)
            if attempt == TRIES - 1:
                raise FetchError(f"{url}: the request broke {TRIES} times ({error})") from error
    raise AssertionError("unreachable")  # pragma: no cover


def fetch(root: Path, entries: Iterable[Entry], *,
          get: Callable[[str], Iterable[bytes]] = http_get) -> None:
    """Fetches what is missing or wrong. A file is kept only when its size and SHA-256 are the manifest's."""
    for entry in entries:
        if _problem(root, entry) is None:
            continue
        target = root / entry.path
        part = target.with_name(target.name + ".part")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            size, digest = _download(entry.url, part, get)
            if size != entry.bytes or digest != entry.sha256:
                raise FetchError(
                    f"{entry.path}: what came is not the file the manifest names "
                    f"({size} bytes, sha256 {digest[:12]}...): not kept")
            part.replace(target)
        except BaseException:
            part.unlink(missing_ok=True)
            raise


# --- pinning: making a manifest from what the remote holds now -------------------------------------

GITHUB_API = "https://api.github.com/repos"
RAW = "https://raw.githubusercontent.com"
ZENODO_RECORD = "5120004"
MUSICNET_FILES = ("musicnet_metadata.csv", "musicnet_midis.tar.gz")

SOURCES = {
    "quartets": {"repo": "OpenScore/StringQuartets", "licence": "CC0-1.0",
                 "extras": ("LICENSE.txt", "README.md", "data/corpus.tsv", "data/scores.tsv")},
    "orchestra": {"repo": "MarkGotham/Hauptstimme", "licence": "CC0-1.0",
                  "extras": ("LICENSE", "README.md", "data/composers.tsv", "data/scores.tsv", "data/sets.tsv")},
    "musicnet": {"licence": "CC-BY-4.0", "origin": f"https://zenodo.org/records/{ZENODO_RECORD}"},
}

# The annotations of the Hauptstimme repository are CC BY-SA: they are never fetched.
ANNOTATION_MARKS = ("_melody", "_part_relations", "_annotations", "_alignment")


def select_files(source: str, tree: Sequence[dict]) -> list[dict]:
    """The entries of a repository's tree to fetch: every .mxl score (not an annotation) and the named extras."""
    spec = SOURCES[source]
    blobs = {item["path"]: item for item in tree if item["type"] == "blob"}
    missing = [path for path in spec["extras"] if path not in blobs]
    if missing:
        raise FetchError(f"{source}: not in the repository's tree: {', '.join(missing)}")
    chosen = {path for path in blobs
              if path.endswith(".mxl") and not any(mark in path for mark in ANNOTATION_MARKS)}
    chosen.update(spec["extras"])
    return [blobs[path] for path in sorted(chosen)]


def _get_json(url: str, get: Callable[[str], Iterable[bytes]]) -> dict:
    return json.loads(b"".join(get(url)).decode("utf-8"))


def _git_blob_sha1(file: Path) -> str:
    digest = hashlib.sha1(f"blob {file.stat().st_size}\0".encode())
    with file.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def pin(source: str, root: Path, manifest: Path, *,
        get: Callable[[str], Iterable[bytes]] = http_get, log: Callable[[str], None] = print) -> None:
    """Resolves the remote's newest commit once, fetches the files at that commit into `root`, writes `manifest`."""
    if source == "musicnet":
        head, items = _pin_musicnet_list(get)
    else:
        spec = SOURCES[source]
        repo = spec["repo"]
        commit = _get_json(f"{GITHUB_API}/{repo}", get)["default_branch"]
        commit = _get_json(f"{GITHUB_API}/{repo}/commits/{commit}", get)["sha"]
        tree = _get_json(f"{GITHUB_API}/{repo}/git/trees/{commit}?recursive=1", get)
        if tree.get("truncated"):
            raise FetchError(f"{source}: the repository's tree is too big for one answer")
        head = {"source": source, "licence": spec["licence"],
                "origin": f"https://github.com/{repo}", "commit": commit}
        items = [(item["path"], f"{RAW}/{repo}/{commit}/{urllib.parse.quote(item['path'])}",
                  item["size"], item["sha"]) for item in select_files(source, tree["tree"])]
    for path, *_ in items:  # the remote's names, checked as a manifest's are, before anything is written
        _check_path(path)
    entries = []
    for number, (path, url, size, expected) in enumerate(items, 1):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        try:
            got_size, digest = _download(url, part, get)
            if got_size != size:
                raise FetchError(f"{path}: {got_size} bytes came, the remote lists {size}")
            if source == "musicnet":
                if hashlib.md5(part.read_bytes()).hexdigest() != expected:
                    raise FetchError(f"{path}: its md5 is not the one Zenodo lists")
            elif _git_blob_sha1(part) != expected:
                raise FetchError(f"{path}: its git blob hash is not the one the tree lists")
            part.replace(target)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        entries.append(Entry(path, url, got_size, digest))
        if number % 25 == 0 or number == len(items):
            log(f"{source}: {number}/{len(items)} files")
    write_manifest(manifest, head, entries)
    log(f"{source}: {len(entries)} files, {sum(e.bytes for e in entries)} bytes -> {manifest.name}")


def _pin_musicnet_list(get: Callable[[str], Iterable[bytes]]) -> tuple[dict, list]:
    record = _get_json(f"https://zenodo.org/api/records/{ZENODO_RECORD}", get)
    listed = {f["key"]: f for f in record["files"]}
    spec = SOURCES["musicnet"]
    head = {"source": "musicnet", "licence": spec["licence"], "origin": spec["origin"], "record": ZENODO_RECORD}
    items = []
    for name in MUSICNET_FILES:
        checksum = listed[name]["checksum"]
        if not checksum.startswith("md5:"):
            raise FetchError(f"{name}: Zenodo lists no md5")
        items.append((name, f"https://zenodo.org/records/{ZENODO_RECORD}/files/{name}?download=1",
                      listed[name]["size"], checksum[4:]))
    return head, items
