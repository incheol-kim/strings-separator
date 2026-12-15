import json
import os
import threading
import time

import pytest

from helpers import make_midi
from strings_separator import userdata
from strings_separator.midi_io import own_chunks, parse_midi, write_midi
from strings_separator.project import default_state, state_from_json, state_to_json


def piece(*, format=1):
    return make_midi([
        {"name": "Violin 1", "notes": [(0, 4, 72, 80), (4, 4, 74, 80)]},
        {"name": "Cello", "channel": 1, "notes": [(0, 8, 48, 80)]},
    ], format=format)


def with_targets(data, *instruments):
    doc = parse_midi(data)
    state = state_from_json({"targets": [{"id": f"t{n}", "instrument": i, "auto": False}
                                         for n, i in enumerate(instruments, 1)]}, doc)
    return doc, state


def test_home_is_the_folder_the_environment_names_else_user_beside_the_program(monkeypatch, tmp_path):
    monkeypatch.setenv("STRINGS_SEPARATOR_HOME", str(tmp_path / "here"))
    assert userdata.home() == tmp_path / "here"
    monkeypatch.setenv("STRINGS_SEPARATOR_HOME", "")
    assert userdata.home() == userdata.Path(userdata.__file__).resolve().parents[2] / "user"
    monkeypatch.delenv("STRINGS_SEPARATOR_HOME")
    assert userdata.home().name == "user"


def test_a_file_and_the_result_saved_from_it_have_the_same_key():
    data = piece()
    doc, state = with_targets(data, "vn1", "vc")
    saved = write_midi(data, doc, state)
    assert saved != data
    assert userdata.session_key(saved) == userdata.session_key(data)
    # the result opened again and saved again is still the same piece
    again = parse_midi(saved)
    state = state_from_json({"targets": [{"id": "t1", "instrument": "va", "auto": False}]}, again)
    assert userdata.session_key(write_midi(saved, again, state)) == userdata.session_key(data)


def test_a_format_0_file_and_its_result_have_the_same_key():
    data = make_midi([{"name": "Strings", "notes": [(0, 4, 72, 80), (0, 4, 48, 80)]}], format=0)
    doc, state = with_targets(data, "vn1", "vc")
    saved = write_midi(data, doc, state)
    assert saved != data
    assert userdata.session_key(saved) == userdata.session_key(data)


def test_another_note_another_key():
    other = make_midi([
        {"name": "Violin 1", "notes": [(0, 4, 72, 80), (4, 4, 75, 80)]},
        {"name": "Cello", "channel": 1, "notes": [(0, 8, 48, 80)]},
    ])
    assert userdata.session_key(other) != userdata.session_key(piece())


def test_two_files_that_differ_only_in_their_division_have_two_keys():
    data = piece()
    assert data[:4] == b"MThd" and data[12:14] == (480).to_bytes(2, "big")
    # the same track chunks byte for byte, but their ticks counted 960 to a quarter note: another piece
    other = data[:12] + (960).to_bytes(2, "big") + data[14:]
    assert own_chunks(other)[1] == own_chunks(data)[1]
    assert parse_midi(other).ppq == 960
    assert userdata.session_key(other) != userdata.session_key(data)


def test_the_key_is_32_hex_digits():
    key = userdata.session_key(piece())
    assert len(key) == 32 and all(c in "0123456789abcdef" for c in key)


def test_a_session_is_read_back_as_it_was_written_and_nothing_is_there_before():
    key = userdata.session_key(piece())
    assert userdata.load_session(key) is None
    assert not userdata.home().exists()
    session = {"version": 1, "name": "곡.mid", "state": {"divisi": 2}, "page": {"mix": {}}}
    userdata.save_session(key, session)
    assert userdata.load_session(key) == session
    file = userdata.home() / "sessions" / f"{key}.json"
    assert file.is_file() and not list(file.parent.glob("*.part"))
    assert "곡" in file.read_text(encoding="utf-8")  # kept readable, not as \uXXXX


def test_a_write_that_fails_leaves_what_was_there():
    key = "a" * 32
    userdata.save_session(key, {"version": 1, "n": 1})
    with pytest.raises(TypeError):
        userdata.save_session(key, {"version": 1, "n": object()})
    assert userdata.load_session(key) == {"version": 1, "n": 1}
    other = "c" * 32  # (a folder in the file's place: the whole file cannot be put there)
    (userdata.home() / "sessions" / f"{other}.json").mkdir()
    with pytest.raises(OSError):
        userdata.save_session(other, {"version": 1})
    assert not list((userdata.home() / "sessions").glob("*.part"))


@pytest.mark.parametrize("key", ["../x", "abc", "A" * 32, "a" * 31, "a" * 33, "a" * 31 + "/"])
def test_a_key_that_is_no_key_is_refused(key):
    with pytest.raises(ValueError):
        userdata.save_session(key, {"version": 1})
    with pytest.raises(ValueError):
        userdata.load_session(key)
    assert not userdata.home().exists()


@pytest.mark.parametrize("text", ["not json", "[1, 2]", "3", "", '{"broken'])
def test_a_session_file_that_is_no_json_object_reads_as_none(text):
    key = "b" * 32
    folder = userdata.home() / "sessions"
    folder.mkdir(parents=True)
    (folder / f"{key}.json").write_text(text, encoding="utf-8")
    assert userdata.load_session(key) is None


def test_the_session_state_round_trips_through_the_file():
    data = piece()
    doc, state = with_targets(data, "vn1")
    key = userdata.session_key(data)
    userdata.save_session(key, {"version": 1, "name": "p", "state": state_to_json(state), "page": {}})
    stored = userdata.load_session(key)
    assert state_to_json(state_from_json(stored["state"], doc)) == state_to_json(state)
    assert json.dumps(stored)  # plain JSON


def states(count, who):
    return [{"version": 1, "name": f"{who}-{n}", "state": {"n": n, "pad": "x" * 2000}, "page": {}} for n in range(count)]


def test_two_threads_saving_one_key_all_succeed_and_leave_a_whole_state():
    key = "d" * 32
    wrote, failed = [], []

    def save_all(who):
        for session in states(30, who):
            try:
                userdata.save_session(key, session)
                wrote.append(session)
            except Exception as error:  # (the test says what went wrong, below)
                failed.append(error)

    threads = [threading.Thread(target=save_all, args=(who,)) for who in ("a", "b")]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert failed == []
    assert userdata.load_session(key) in wrote
    assert not list((userdata.home() / "sessions").glob("*.part"))


def test_a_save_while_another_thread_reads_the_file():
    key = "e" * 32
    first, *more = states(30, "w")
    userdata.save_session(key, first)
    wrote, seen, failed, done = [first], [], [], threading.Event()

    def read_all():
        while not done.is_set():
            seen.append(userdata.load_session(key))

    reader = threading.Thread(target=read_all)
    reader.start()
    try:
        for session in more:
            try:
                userdata.save_session(key, session)
                wrote.append(session)
            except Exception as error:
                failed.append(error)
    finally:
        done.set()
        reader.join()
    assert failed == []
    assert seen and all(found in wrote or found in more for found in seen)  # never None, never a cut one
    assert not list((userdata.home() / "sessions").glob("*.part"))


def test_a_file_nested_too_deep_reads_as_none():
    key = "f" * 32
    folder = userdata.home() / "sessions"
    folder.mkdir(parents=True)
    (folder / f"{key}.json").write_text("[" * 100000, encoding="utf-8")
    assert userdata.load_session(key) is None


def test_a_file_that_is_locked_for_a_moment_is_read_after_all(monkeypatch):
    key = "1" * 32
    userdata.save_session(key, {"version": 1, "n": 1})
    real, tries = userdata.Path.read_text, []

    def locked(self, *args, **kw):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError(13, "in use")
        return real(self, *args, **kw)

    monkeypatch.setattr(userdata.Path, "read_text", locked)
    monkeypatch.setattr(userdata.time, "sleep", lambda seconds: None)
    assert userdata.load_session(key) == {"version": 1, "n": 1}


def test_a_file_that_stays_locked_is_an_error_not_none(monkeypatch):
    key = "2" * 32
    userdata.save_session(key, {"version": 1, "n": 1})

    def locked(self, *args, **kw):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(userdata.Path, "read_text", locked)
    monkeypatch.setattr(userdata.time, "sleep", lambda seconds: None)
    with pytest.raises(OSError):
        userdata.load_session(key)


def test_a_replace_that_is_refused_for_a_moment_is_tried_again(monkeypatch):
    key = "3" * 32
    real, tries = os.replace, []

    def refused(source, target):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError(5, "in use")
        return real(source, target)

    monkeypatch.setattr(userdata.os, "replace", refused)
    monkeypatch.setattr(userdata.time, "sleep", lambda seconds: None)
    userdata.save_session(key, {"version": 1})
    assert userdata.load_session(key) == {"version": 1} and len(tries) == 3


def test_a_replace_that_stays_refused_leaves_the_old_file_and_no_part(monkeypatch):
    key = "4" * 32
    userdata.save_session(key, {"version": 1, "n": "old"})
    real = os.replace

    def refused(source, target):
        raise PermissionError(5, "in use")

    monkeypatch.setattr(userdata.os, "replace", refused)
    monkeypatch.setattr(userdata.time, "sleep", lambda seconds: None)
    with pytest.raises(OSError):
        userdata.save_session(key, {"version": 1, "n": "new"})
    monkeypatch.setattr(userdata.os, "replace", real)
    assert userdata.load_session(key) == {"version": 1, "n": "old"}
    assert not list((userdata.home() / "sessions").glob("*.part"))


def test_a_stored_file_is_compact():
    key = "5" * 32
    userdata.save_session(key, {"a": 1, "b": [1, 2]})
    assert (userdata.home() / "sessions" / f"{key}.json").read_text(encoding="utf-8") == '{"a":1,"b":[1,2]}'


# ---------------------------------------------------------------------------------------------
# the count a save builds on

WORK = {"name": "q.mid", "state": {"divisi": 2}, "page": {}}


def stored_bytes(key):
    return (userdata.home() / "sessions" / f"{key}.json").read_bytes()


def test_the_first_save_builds_on_0_and_is_kept_as_1_the_next_on_1_as_2():
    key = "6" * 32
    assert userdata.keep_session(key, WORK, 0) == 1
    assert userdata.load_session(key) == {"version": userdata.SESSION_VERSION, "count": 1, **WORK}
    assert userdata.keep_session(key, {**WORK, "name": "r.mid"}, 1) == 2
    assert userdata.load_session(key) == {"version": userdata.SESSION_VERSION, "count": 2, **WORK, "name": "r.mid"}


@pytest.mark.parametrize("count", [0, 1, 3])
def test_a_save_on_a_count_that_is_not_what_is_kept_is_refused_and_changes_nothing(count):
    key = "7" * 32
    userdata.keep_session(key, WORK, 0)
    userdata.keep_session(key, WORK, 1)
    before = stored_bytes(key)
    with pytest.raises(userdata.Refused) as refused:
        userdata.keep_session(key, {**WORK, "name": "stale.mid"}, count)
    assert refused.value.kind == "elsewhere"
    assert stored_bytes(key) == before
    assert sorted(path.name for path in (userdata.home() / "sessions").iterdir()) == [f"{key}.json"]


def test_a_save_on_a_count_when_nothing_is_kept_is_refused_and_writes_nothing():
    with pytest.raises(userdata.Refused):
        userdata.keep_session("8" * 32, WORK, 1)
    assert not userdata.home().exists()


@pytest.mark.parametrize("stored, count", [
    ({"version": 1, "name": "q.mid", "state": {}, "page": {}}, 1),
    ({"count": 4}, 4), ({"count": 0}, 1), ({"count": -2}, 1), ({"count": "3"}, 1), ({"count": True}, 1),
    ({"count": 2.0}, 2), ({"count": 2.5}, 1),
], ids=["none: written before counts were kept", "4", "0", "below 0", "a string", "true", "2.0", "2.5"])
def test_the_count_of_a_stored_file(stored, count):
    assert userdata.count_of(stored) == count


def test_a_stored_file_without_a_count_is_built_on_as_1():
    key = "9" * 32
    userdata.save_session(key, {"version": 1, **WORK})
    with pytest.raises(userdata.Refused):
        userdata.keep_session(key, WORK, 0)
    assert userdata.keep_session(key, WORK, 1) == 2


def test_two_threads_saving_on_the_same_count_one_is_kept_and_one_refused(monkeypatch):
    """Each reads what is kept, then waits a little before it compares: without one lock around the
    comparison and the write, both would find the count they build on and both would write."""
    key = "ab" * 16
    userdata.keep_session(key, WORK, 0)
    real, meet = userdata.load_session, threading.Barrier(2)

    def slow(key):
        found = real(key)
        time.sleep(0.1)
        return found

    monkeypatch.setattr(userdata, "load_session", slow)
    kept, refused = [], []

    def save(who):
        meet.wait()
        try:
            kept.append((who, userdata.keep_session(key, {**WORK, "name": who}, 1)))
        except userdata.Refused as error:
            refused.append((who, error.kind))

    threads = [threading.Thread(target=save, args=(who,)) for who in ("a", "b")]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert len(kept) == 1 and len(refused) == 1 and refused[0][1] == "elsewhere"
    assert real(key)["name"] == kept[0][0] and real(key)["count"] == 2


# ---------------------------------------------------------------------------------------------
# the version, and what does not fit


@pytest.mark.parametrize("version, newer", [
    (None, False), (1, False), (1.0, False), (2, False), (2.0, False), (3, False), (3.0, False), (0, False), ("4", False), (4.5, False), (True, False),
    (4, True), (4.0, True), (17, True),
], ids=["none", "1", "1.0", "2", "2.0", "3", "3.0", "0", "a string", "4.5", "true", "4", "4.0", "17"])
def test_a_stored_file_is_newer_when_its_version_is_a_whole_number_above_the_programs(version, newer):
    # 3: the page's part of what is kept holds the clefs of the targets (work kept by 2 has none)
    assert userdata.SESSION_VERSION == 3
    assert userdata.is_newer({} if version is None else {"version": version}) is newer


def test_what_a_newer_version_kept_is_never_written_over():
    key = "c1" * 16
    userdata.save_session(key, {"version": 4, "count": 4, **WORK})
    before = stored_bytes(key)
    for count, fits in ((4, None), (0, None), (0, lambda stored: False)):
        with pytest.raises(userdata.Refused) as refused:
            userdata.keep_session(key, WORK, count, fits)
        assert refused.value.kind == "newer"
    assert stored_bytes(key) == before and not userdata.unfit_file(key).exists()


@pytest.mark.parametrize("unfit", ['{"version":1,"count":3,"state":"what no piece has"}', "not json"], ids=["a count of its own", "not JSON"])
def test_what_does_not_fit_counts_as_0_and_is_set_aside_as_the_new_work_takes_its_place(unfit):
    key = "c2" * 16
    folder = userdata.home() / "sessions"
    folder.mkdir(parents=True)
    (folder / f"{key}.json").write_text(unfit, encoding="utf-8")
    userdata.unfit_file(key).write_text("set aside earlier", encoding="utf-8")
    assert userdata.keep_session(key, WORK, 0, lambda stored: False) == 1
    assert userdata.unfit_file(key).read_text(encoding="utf-8") == unfit
    assert userdata.load_session(key) == {"version": userdata.SESSION_VERSION, "count": 1, **WORK}
    assert sorted(path.name for path in folder.iterdir()) == [f"{key}.json", f"{key}.unfit.json"]


def test_what_fits_when_the_save_says_it_did_not_was_kept_since_and_counts_as_its_count():
    key = "c3" * 16
    userdata.keep_session(key, WORK, 0)
    before = stored_bytes(key)
    with pytest.raises(userdata.Refused) as refused:
        userdata.keep_session(key, WORK, 0, lambda stored: True)
    assert refused.value.kind == "elsewhere"
    assert stored_bytes(key) == before and not userdata.unfit_file(key).exists()


def test_a_save_that_says_what_was_kept_did_not_fit_when_nothing_is_kept_simply_stores():
    key = "c4" * 16
    assert userdata.keep_session(key, WORK, 0, lambda stored: False) == 1
    assert not userdata.unfit_file(key).exists()


def test_a_file_that_is_no_json_object_is_built_on_by_no_save_but_one_that_sets_it_aside():
    key = "c5" * 16
    folder = userdata.home() / "sessions"
    folder.mkdir(parents=True)
    (folder / f"{key}.json").write_text("not json", encoding="utf-8")
    for count in (0, 1):
        with pytest.raises(userdata.Refused):
            userdata.keep_session(key, WORK, count)
    assert stored_bytes(key) == b"not json"


def test_a_save_that_cannot_be_written_sets_nothing_aside():
    key = "c6" * 16
    folder = userdata.home() / "sessions"
    folder.mkdir(parents=True)
    (folder / f"{key}.json").write_text("not json", encoding="utf-8")
    with pytest.raises(TypeError):  # (work that cannot be written as JSON)
        userdata.keep_session(key, {**WORK, "page": object()}, 0, lambda stored: False)
    assert stored_bytes(key) == b"not json" and not userdata.unfit_file(key).exists()
    assert not list(folder.glob("*.part"))
