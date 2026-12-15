"""The fetching code, without a network: the tests hand it a function of their own."""

import hashlib
import json
from pathlib import Path

import pytest

import fetch_data
from lab.fetch import (Entry, FetchError, check_fetched, fetch, load_manifest, pin, problems, select_files,
                       strays, write_manifest)

MANIFESTS = Path(__file__).resolve().parents[1] / "manifests"


def entry_for(path: str, data: bytes) -> Entry:
    return Entry(path, f"https://example.org/{path}", len(data), hashlib.sha256(data).hexdigest())


def giving(data: bytes, calls: list | None = None):
    def get(url: str):
        if calls is not None:
            calls.append(url)
        yield data[: len(data) // 2]
        yield data[len(data) // 2 :]

    return get


def test_a_file_that_is_right_is_left_alone(tmp_path):
    data = b"hello strings"
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.mxl").write_bytes(data)
    calls = []
    fetch(tmp_path, [entry_for("a/x.mxl", data)], get=giving(b"other", calls))
    assert calls == []
    assert (tmp_path / "a" / "x.mxl").read_bytes() == data


def test_a_missing_file_is_fetched_and_checked(tmp_path):
    data = b"hello strings" * 100
    entries = [entry_for("a/x.mxl", data)]
    fetch(tmp_path, entries, get=giving(data))
    assert problems(tmp_path, entries) == []
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["x.mxl"]


def test_a_file_with_another_hash_is_not_kept(tmp_path):
    data = b"hello strings"
    entries = [entry_for("a/x.mxl", data)]
    with pytest.raises(FetchError, match=r"a/x\.mxl"):
        fetch(tmp_path, entries, get=giving(b"hello STRINGS"))  # same size, other bytes
    assert list(tmp_path.rglob("x.mxl*")) == []


def test_a_file_that_is_wrong_on_disk_is_fetched_again(tmp_path):
    data = b"hello strings"
    (tmp_path / "x.mxl").write_bytes(b"damaged")
    fetch(tmp_path, [entry_for("x.mxl", data)], get=giving(data))
    assert (tmp_path / "x.mxl").read_bytes() == data


def test_a_file_of_another_size_is_a_problem(tmp_path):
    entries = [entry_for("x.mxl", b"hello strings")]
    (tmp_path / "x.mxl").write_bytes(b"short")
    found = problems(tmp_path, entries)
    assert len(found) == 1 and "x.mxl" in found[0] and "size" in found[0]


def test_a_missing_file_and_a_file_with_another_hash_are_problems(tmp_path):
    data = b"hello strings"
    entries = [entry_for("gone.mxl", data), entry_for("bad.mxl", data)]
    (tmp_path / "bad.mxl").write_bytes(b"hello STRINGS")
    found = problems(tmp_path, entries)
    assert any("gone.mxl" in line and "missing" in line for line in found)
    assert any("bad.mxl" in line and "sha256" in line for line in found)


def test_a_request_that_breaks_is_tried_again(tmp_path):
    data = b"hello strings"
    entries = [entry_for("x.mxl", data)]
    tries = []

    def flaky(url: str):
        tries.append(url)
        if len(tries) == 1:
            raise OSError("connection reset")
        yield data

    fetch(tmp_path, entries, get=flaky)
    assert len(tries) == 2 and problems(tmp_path, entries) == []

    tries.clear()

    def always_breaks(url: str):
        tries.append(url)
        raise OSError("connection reset")
        yield b""  # pragma: no cover

    with pytest.raises(FetchError, match=r"y\.mxl"):
        fetch(tmp_path, [entry_for("y.mxl", data)], get=always_breaks)
    assert len(tries) == 3  # the first try and two more
    assert list(tmp_path.glob("y.mxl*")) == []


def test_the_manifests_in_the_repository_are_well_formed():
    files = sorted(MANIFESTS.glob("*.json"))
    assert [f.stem for f in files] == ["musicnet", "orchestra", "quartets"]
    for file in files:
        head, entries = load_manifest(file)
        assert {"source", "licence", "origin"} <= head.keys()
        assert head["source"] == file.stem
        if file.stem == "musicnet":
            assert head["record"] == "5120004"
        else:
            assert len(head["commit"]) == 40 and set(head["commit"]) <= set("0123456789abcdef")
        assert entries
        paths = [e.path for e in entries]
        assert paths == sorted(paths) and len(set(paths)) == len(paths)
        for e in entries:
            assert e.url.startswith("https://")
            assert len(e.sha256) == 64 and set(e.sha256) <= set("0123456789abcdef")
            assert e.bytes > 0
            if file.stem != "musicnet":
                assert head["commit"] in e.url
        if file.stem == "orchestra":
            assert not [p for p in paths if "_melody" in p or "_part_relations" in p]


def test_no_path_leaves_its_folder(tmp_path):
    for bad in ("../x.mxl", "a/../../x.mxl", "/x.mxl", "C:/x.mxl", "a\\x.mxl", "a//x.mxl"):
        manifest = {"source": "s", "licence": "CC0-1.0", "origin": "https://example.org",
                    "commit": "0" * 40,
                    "files": [{"path": bad, "url": "https://example.org/x", "bytes": 1, "sha256": "0" * 64}]}
        file = tmp_path / "s.json"
        file.write_text(json.dumps(manifest), "utf-8")
        with pytest.raises(ValueError, match="path"):
            load_manifest(file)


TREE = [
    {"path": "README.md", "type": "blob", "size": 5},
    {"path": "LICENSE", "type": "blob", "size": 5},
    {"path": "data", "type": "tree"},
    {"path": "data/scores.tsv", "type": "blob", "size": 5},
    {"path": "data/composers.tsv", "type": "blob", "size": 5},
    {"path": "data/sets.tsv", "type": "blob", "size": 5},
    {"path": "data/Bach/01/Bach_01.mxl", "type": "blob", "size": 5},
    {"path": "data/Bach/01/Bach_01_melody.mxl", "type": "blob", "size": 5},
    {"path": "data/Bach/01/Bach_01_part_relations.csv", "type": "blob", "size": 5},
    {"path": "data/Bach/01/Bach_01_annotations.csv", "type": "blob", "size": 5},
    {"path": "data/Bach/01/Bach_01.mscz", "type": "blob", "size": 5},
]


def test_the_orchestra_takes_scores_and_not_annotations():
    chosen = [item["path"] for item in select_files("orchestra", TREE)]
    assert chosen == [
        "LICENSE", "README.md", "data/Bach/01/Bach_01.mxl", "data/composers.tsv", "data/scores.tsv",
        "data/sets.tsv"]


def test_the_quartets_take_mxl_and_the_tables_and_nothing_else():
    tree = [
        {"path": "LICENSE.txt", "type": "blob", "size": 1},
        {"path": "README.md", "type": "blob", "size": 1},
        {"path": "data/corpus.tsv", "type": "blob", "size": 1},
        {"path": "data/scores.tsv", "type": "blob", "size": 1},
        {"path": "scores/A/1/1.mxl", "type": "blob", "size": 1},
        {"path": "scores/A/1/1.mscx", "type": "blob", "size": 1},
        {"path": "scores/A/1/1.pdf", "type": "blob", "size": 1},
    ]
    assert [i["path"] for i in select_files("quartets", tree)] == [
        "LICENSE.txt", "README.md", "data/corpus.tsv", "data/scores.tsv", "scores/A/1/1.mxl"]


def test_a_wanted_file_that_is_not_in_the_tree_is_an_error():
    with pytest.raises(FetchError, match="LICENSE.txt"):
        select_files("quartets", [{"path": "README.md", "type": "blob", "size": 1}])


# --- the fetched data against the manifests -----------------------------------------------------------------------


def fetched(tmp_path, files: dict[str, dict[str, bytes]]):
    """A raw folder holding `files` ({source: {path: data}}) and the manifests that name them: (raw, manifests)."""
    raw, manifests = tmp_path / "raw", tmp_path / "manifests"
    manifests.mkdir()
    for source, named in files.items():
        for path, data in named.items():
            (raw / source / path).parent.mkdir(parents=True, exist_ok=True)
            (raw / source / path).write_bytes(data)
        write_manifest(manifests / f"{source}.json", {"source": source, "licence": "CC0-1.0",
                                                      "origin": "https://example.org"},
                       [entry_for(path, data) for path, data in named.items()])
    return raw, manifests


FILES = {"quartets": {"scores/A/1/sq1.mxl": b"one", "data/scores.tsv": b"table"},
         "musicnet": {"musicnet_metadata.csv": b"rows"}}


def test_files_that_no_manifest_names_are_strays(tmp_path):
    raw, manifests = fetched(tmp_path, FILES)
    _, entries = load_manifest(manifests / "quartets.json")
    assert strays(raw / "quartets", entries) == []
    (raw / "quartets" / "scores" / "A" / "1" / "sq2.mxl").write_bytes(b"left by an old pin")
    (raw / "quartets" / "x_melody.mxl").write_bytes(b"copied in by hand")
    assert strays(raw / "quartets", entries) == ["scores/A/1/sq2.mxl", "x_melody.mxl"]
    assert strays(raw / "orchestra", entries) == []  # nothing fetched there


def test_the_check_says_what_is_missing_wrong_or_stray_and_what_to_do(tmp_path):
    raw, manifests = fetched(tmp_path, FILES)
    entries, said = check_fetched(raw, manifests)
    assert said == [] and sorted(entries) == ["musicnet", "quartets"]
    assert [entry.path for entry in entries["quartets"]] == ["data/scores.tsv", "scores/A/1/sq1.mxl"]
    (raw / "quartets" / "data" / "scores.tsv").unlink()
    (raw / "musicnet" / "musicnet_metadata.csv").write_bytes(b"ROWS")
    (raw / "quartets" / "scores" / "A" / "1" / "sq2.mxl").write_bytes(b"stray")
    _, said = check_fetched(raw, manifests)
    assert said[0].startswith("The data is not there, or it is not what the manifests name.")
    assert "fetch_data.py" in said[0] and "no manifest names" in said[1] and "remove" in said[1]
    assert said[2:] == ["  musicnet: sha256 differs: musicnet_metadata.csv", "  quartets: missing: data/scores.tsv",
                        "  quartets: no manifest names: scores/A/1/sq2.mxl"]
    _, said = check_fetched(raw, manifests, ("musicnet",))  # the manifests of these sources only
    assert said[1:] == ["  musicnet: sha256 differs: musicnet_metadata.csv"]
    _, said = check_fetched(raw, manifests, ("orchestra",))
    assert said[1:] == ["  orchestra: there is no manifest"]


def test_fetch_data_check_lists_the_strays_and_ends_with_one(tmp_path, capsys):
    raw, manifests = fetched(tmp_path, FILES)
    assert fetch_data.main(["--check"], raw_dir=raw, manifests_dir=manifests) == 0
    assert "All files are there" in capsys.readouterr().out
    (raw / "musicnet" / "old.csv").write_bytes(b"stray")
    assert fetch_data.main(["--check"], raw_dir=raw, manifests_dir=manifests) == 1
    assert "  musicnet: no manifest names: old.csv" in capsys.readouterr().out.splitlines()


def test_pin_refuses_a_path_from_the_remote_that_leaves_its_folder_before_fetching_anything(tmp_path):
    # The remote's tree is data from elsewhere: a path in it must not write outside the source's folder.
    data = b"data"
    blob = hashlib.sha1(b"blob 4\0" + data).hexdigest()
    tree = [{"path": path, "type": "blob", "size": len(data), "sha": blob}
            for path in ("LICENSE.txt", "README.md", "data/corpus.tsv", "data/scores.tsv", "scores/../../../evil.mxl")]
    asked = []

    def remote(url: str):
        asked.append(url)
        if url.endswith("/OpenScore/StringQuartets"):
            yield json.dumps({"default_branch": "main"}).encode("utf-8")
        elif url.endswith("/commits/main"):
            yield json.dumps({"sha": "0" * 40}).encode("utf-8")
        elif "/git/trees/" in url:
            yield json.dumps({"tree": tree, "truncated": False}).encode("utf-8")
        else:
            yield data

    root = tmp_path / "raw" / "quartets"
    with pytest.raises(ValueError, match=r"path leaves its folder.*evil\.mxl"):
        pin("quartets", root, tmp_path / "quartets.json", get=remote, log=lambda line: None)
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []
    assert len(asked) == 3  # the repository, its commit and its tree: no file
