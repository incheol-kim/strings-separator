import base64
import errno
import http.client
import json
import os
import select
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path

import mido
import pytest

from helpers import Failing, a_model_that, copy_of_tiny, make_midi, needs_runtime, runtime_marked
from strings_separator import __version__
from strings_separator.instruments import DEFAULT_RANGES
from strings_separator.messages import say
from strings_separator import midi_io
from strings_separator import server as server_module
from strings_separator.midi_io import parse_midi
from strings_separator.project import state_from_json, state_to_json
import strings_separator.separate.auto as auto_module
from strings_separator.separate import ENGINES, model, progress
from strings_separator.separate.report import Overflow
from strings_separator.server import PORTS, WEB, make_server, page_file


def piece():
    return make_midi([
        {"name": "Violin 1", "notes": [(0, 4, 72, 80), (4, 4, 74, 80)], "cc": {64: [(0, 127), (2, 0)]}},
        {"name": "Cello", "channel": 1, "program": 42, "notes": [(0, 8, 48, 80)]},
        {"name": "Markers"},
    ])


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def serve(**kw):
    server = make_server(free_port(), **kw)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def stop(server):
    server.shutdown()
    server.server_close()


@pytest.fixture
def served(tmp_path):
    server = serve()
    yield f"http://127.0.0.1:{server.server_address[1]}", tmp_path
    stop(server)


def call(base, path, body=None, headers=None, raw=None, content_type="application/json"):
    data = raw if raw is not None else None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base + path, data=data, headers={"Content-Type": content_type, **(headers or {})})
    try:
        with urllib.request.urlopen(request) as answer:
            body = answer.read()
            return answer.status, (json.loads(body) if answer.headers.get_content_type() == "application/json" else body), answer.headers
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}"), error.headers


def b64(data):
    return base64.b64encode(data).decode()


def test_status_says_the_version_and_the_ranges(served):
    base, _ = served
    status, said, _ = call(base, "/api/status")
    assert status == 200 and said["version"] == __version__
    assert said["ranges"] == {key: list(pair) for key, pair in DEFAULT_RANGES.items()}
    assert said["opened"] is None and said["path"] is None
    assert Path(said["downloads"]).is_dir()


def test_status_says_the_file_it_was_started_with(tmp_path):
    source = tmp_path / "piece.mid"
    source.write_bytes(piece())
    server = serve(opened=source)
    try:
        _, said, _ = call(f"http://127.0.0.1:{server.server_address[1]}", "/api/status")
    finally:
        stop(server)
    assert said["opened"] == {"name": "piece.mid", "folder": str(tmp_path.resolve())}
    assert said["path"] == str(source.resolve())


@pytest.mark.parametrize("ask", [
    lambda base: call(base, "/api/status"),
    lambda base: call(base, "/nothing.js"),
    lambda base: call(base, "/api/status", headers={"Host": "evil.example"}),
    lambda base: call(base, "/api/aside", raw=b"not json"),
], ids=["status", "no such address", "other host", "bad body"])
def test_every_answer_names_the_server(served, ask):
    base, _ = served
    assert ask(base)[2]["Server"].startswith(f"strings-separator/{__version__}")


@pytest.mark.parametrize("path", ["/api/status", "/", "/api/soundfont", "/no-such-file", "/api/progress?job=x"])
def test_every_answer_says_it_is_not_to_be_kept_nor_framed(served, path):
    # Nothing the server answers is kept by the browser (the page and its files change with the program), and no page
    # may show it in a frame: a page of another site that framed the program's page could have the person press its
    # buttons unawares.
    _, _, headers = call(served[0], path)
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Content-Security-Policy"] == "frame-ancestors 'none'"


def test_the_standard_librarys_own_refusals_say_it_too(served):
    # A method the server does not answer is refused by the standard library itself (501): its head says the same.
    port = int(served[0].rsplit(":", 1)[1])
    with socket.create_connection(("127.0.0.1", port), timeout=3) as connection:
        connection.sendall(f"OPTIONS /api/status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        got = b""
        while b"\r\n\r\n" not in got and (chunk := connection.recv(65536)):
            got += chunk
    head = got.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
    headers = dict(line.split(": ", 1) for line in head[1:])
    assert head[0].split(" ", 2)[1] == "501"
    assert (headers["Cache-Control"], headers["X-Frame-Options"], headers["Content-Security-Policy"]) == (
        "no-store", "DENY", "frame-ancestors 'none'")


def test_open_a_dropped_file(served):
    base, _ = served
    status, opened, _ = call(base, "/api/open", {"name": "dropped.mid", "midi": b64(piece())})
    assert status == 200
    assert [t["name"] for t in opened["doc"]["tracks"]] == ["Violin 1", "Cello"]
    assert opened["state"]["targets"] == []
    assert opened["folder"] is None and opened["source"] is None and opened["name"] == "dropped.mid"
    assert opened["saveName"] == "dropped_sep.mid"
    assert opened["midi"] == b64(piece())


def test_open_by_path(served):
    base, folder = served
    where = folder / "빈칸 있는 폴더"
    where.mkdir()
    path = where / "곡 하나.mid"
    path.write_bytes(piece())
    status, opened, _ = call(base, "/api/open", {"path": str(path)})
    assert status == 200 and opened["name"] == "곡 하나.mid"
    assert opened["folder"] == str(where.resolve()) and opened["source"] == str(path.resolve())
    assert opened["saveName"] == "곡 하나_sep.mid"


def test_the_document_as_the_page_gets_it(served):
    base, _ = served
    _, opened, _ = call(base, "/api/open", {"name": "p.mid", "midi": b64(piece())})
    doc = opened["doc"]
    assert (doc["ppq"], doc["length"], doc["tempo"], doc["timeSigs"], doc["keySigs"]) == (480, 3840, [[0, 500000]], [[0, 4, 4]], [])
    assert doc["seconds"] == pytest.approx(4.0)
    first, second = doc["tracks"]
    assert first == {"id": "1", "number": 1, "name": "Violin 1", "program": None, "channels": [0], "madeHere": False,
                     "notes": [[0, 1920, 72, 80], [1920, 1920, 74, 80]], "pedal": [[0, 127], [960, 0]]}
    assert second["program"] == 42 and second["pedal"] == [] and second["notes"] == [[0, 3840, 48, 80]]


def test_open_tells_the_notes_that_are_no_music(served):
    base, _ = served
    data = make_midi([{"notes": [(0, 0.1, 12, 80), (1, 0.1, 14, 80), (2, 8, 70, 80)]}])
    _, opened, _ = call(base, "/api/open", {"name": "k.mid", "midi": b64(data)})
    assert opened["aside"] == {"1": [0, 1]}


def test_aside_follows_the_state(served):
    base, _ = served
    data = make_midi([{"notes": [(0, 0.1, 12, 80), (1, 0.1, 14, 80), (2, 8, 70, 80)]}])
    _, opened, _ = call(base, "/api/open", {"name": "k.mid", "midi": b64(data)})
    state = opened["state"]
    state["sources"]["1"]["sift"] = False
    status, said, _ = call(base, "/api/aside", {"midi": opened["midi"], "state": state})
    assert status == 200 and said == {"aside": {"1": []}}


def format_2():
    file = mido.MidiFile(type=2, ticks_per_beat=480)
    file.tracks.append(mido.MidiTrack([mido.Message("note_on", note=60, velocity=80, time=0),
                                       mido.Message("note_off", note=60, velocity=0, time=480)]))
    import io
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


@pytest.mark.parametrize("body, key", [
    (lambda folder: {"name": "x.mid", "midi": b64(b"hello")}, "midi.unreadable"),
    (lambda folder: {"name": "x.mid", "midi": b64(format_2())}, "midi.format2"),
    (lambda folder: {"name": "x.mid", "midi": b64(make_midi([{"name": "Empty"}]))}, "midi.no_notes"),
    (lambda folder: {"path": str(folder / "missing.mid")}, "file.cannot_read"),
], ids=["rubbish", "format 2", "no notes", "no file"])
def test_what_cannot_be_opened(served, body, key):
    base, folder = served
    ask = body(folder)
    status, said, _ = call(base, "/api/open", ask)
    assert status == 400
    name = Path(ask["path"]).name if "path" in ask else ask["name"]
    if key == "file.cannot_read":
        assert said["error"].startswith(say(key, "ko", name=name, why="").split("(")[0])
    else:
        assert said["error"] == say(key, "ko", name=name)


@pytest.mark.parametrize("language, expected", [("en", "en"), ("ja", "ja"), (None, "ko"), ("fr", "ko")])
def test_errors_come_in_the_language_asked_for(served, language, expected):
    base, _ = served
    headers = {"X-Language": language} if language else {}
    _, said, _ = call(base, "/api/open", {"name": "x.mid", "midi": b64(b"hello")}, headers=headers)
    assert said["error"] == say("midi.unreadable", expected, name="x.mid")


def test_a_state_that_is_wrong_is_refused_with_a_sentence(served):
    base, _ = served
    _, opened, _ = call(base, "/api/open", {"name": "p.mid", "midi": b64(piece())})
    status, said, _ = call(base, "/api/aside", {"midi": opened["midi"], "state": {"divisi": "2"}}, headers={"X-Language": "en"})
    assert status == 400 and said["error"] == say("state.shape", "en")


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Origin": "http://evil.example"}, {"Sec-Fetch-Site": "cross-site"}],
                         ids=["host", "origin", "cross-site"])
def test_requests_from_elsewhere_are_refused(served, headers):
    base, _ = served
    assert call(base, "/api/status", headers=headers)[0] == 403
    assert call(base, "/api/aside", {"midi": "", "state": {}}, headers=headers)[0] == 403
    assert call(base, "/", headers=headers)[0] == 403


@pytest.mark.parametrize("ask", [
    dict(raw=b"{}", content_type="text/plain"),
    dict(raw=b"[1, 2]"),
    dict(raw=b"{broken"),
], ids=["content type", "a list", "broken json"])
def test_a_post_must_be_json(served, ask):
    base, _ = served
    status, said, _ = call(base, "/api/aside", **ask)
    assert status == 400 and said["error"]


def test_a_post_that_is_too_large_is_refused(served):
    base, _ = served
    request = urllib.request.Request(base + "/api/aside", data=b"{}", headers={"Content-Type": "application/json", "Content-Length": str(65 * 1024 * 1024)})
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(request)
    assert refused.value.code == 400


def test_status_says_the_largest_file_the_page_may_send(served):
    """The page refuses a larger file before reading it (a request larger than the server reads is
    not read at all: the browser would see the connection reset). A file of that size, with the
    longest name, is read whole: it is refused as no MIDI, not as too large."""
    base, _ = served
    largest = call(base, "/api/status")[1]["largestFile"]
    assert largest > 40 * 1024 * 1024
    name = "곡" * 255  # (the longest name, three bytes a letter as the page sends it, six as \uXXXX)
    status, said, _ = call(base, "/api/open", {"name": name, "midi": b64(bytes(largest))})
    assert status == 400 and said["error"] == say("midi.unreadable", "ko", name=name)


def test_the_largest_file_is_the_one_the_page_may_send():
    assert midi_io.LARGEST_FILE == server_module._LARGEST_FILE == (64 * 1024 * 1024 - 64 * 1024) // 4 * 3 == 50_282_496


@pytest.mark.parametrize("kind", ["not_a_file", "too_large"])
def test_open_by_path_refuses_what_is_no_file_or_too_large(served, monkeypatch, kind):
    base, folder = served
    if kind == "not_a_file":
        paths = [Path(os.devnull), folder]  # a device (NUL on Windows, /dev/null elsewhere) and a folder
    else:
        paths = [folder / "q.mid"]
        paths[0].write_bytes(quartet())
        monkeypatch.setattr(midi_io, "LARGEST_FILE", len(quartet()) - 1)
    for path in paths:
        status, said, _ = call(base, "/api/open", {"path": str(path)}, headers={"X-Language": "en"})
        assert status == 400 and said["error"] == say(f"midi.{kind}", "en", name=path.name), path


@pytest.mark.parametrize("language", ["en", "ja"])
def test_a_path_that_is_not_there_is_said_in_the_c_runtimes_words_whatever_the_systems_language(served, language):
    base, folder = served
    status, said, _ = call(base, "/api/open", {"path": str(folder / "none.mid")}, headers={"X-Language": language})
    assert status == 400 and said["error"] == say("file.cannot_read", language, name="none.mid", why="No such file or directory")


@pytest.mark.parametrize("odd", [mido.MetaMessage("time_signature", numerator=0, denominator=4),
                                 mido.UnknownMetaMessage(0x58, data=(3, 255, 24, 8))], ids=["0/4", "3/2**255"])
def test_the_page_gets_the_time_signatures_the_server_reads(served, odd):
    # 3/4 at 0, the odd one at beat 3, 2/4 at beat 6: the page's bars (barLines, barsOf) are worked out from this list
    base, _ = served
    data = make_midi([{"notes": [(0, 8.5, 60, 80)]}], time_sigs=[(0, 3, 4), (6, 2, 4)], extra_meta=[(3, odd)])
    status, opened, _ = call(base, "/api/open", {"name": "odd.mid", "midi": b64(data)})
    assert status == 200 and opened["doc"]["timeSigs"] == [[0, 3, 4], [2880, 2, 4]]


@pytest.mark.parametrize("path, status", [
    ("/", 200), ("/index.html", 200),
    ("/..%2Fpyproject.toml", 404), ("/../pyproject.toml", 404), ("//host/share", 404), ("/a\\b", 404), ("/no-such.js", 404),
])
def test_page_files_and_nothing_else(served, path, status):
    base, _ = served
    code, body, _ = call(base, path)
    assert code == status
    if status == 200:
        assert body == (WEB / "index.html").read_bytes()


def test_the_page_names_the_program_and_links_to_its_repository_in_a_new_tab(served):
    base, _ = served
    _, body, _ = call(base, "/")
    page = body.decode("utf-8")
    assert '<span id="brand">Strings Separator</span>' in page
    start = page.index('<a id="github" href="https://github.com/incheol-kim/strings-separator"')
    link = page[start:page.index(">", start) + 1]
    assert ' target="_blank"' in link and ' rel="noopener noreferrer"' in link
    assert "title=" not in link


def test_the_music_font_of_the_score_is_a_page_file_in_its_folder(served):
    base, _ = served
    code, body, headers = call(base, "/fonts/Bravura.woff2")
    assert code == 200 and headers.get_content_type() == "font/woff2"
    assert body == (WEB / "fonts" / "Bravura.woff2").read_bytes()
    code, body, headers = call(base, "/fonts/Bravura-OFL.txt")
    assert code == 200 and headers.get_content_type() == "text/plain"


def test_page_file_is_only_inside_web():
    assert page_file("index.html") == WEB / "index.html"
    assert page_file("../pyproject.toml") is None and page_file("") is None


def test_the_port_that_is_free():
    held = []
    servers = []
    try:
        # hold the first free ports of PORTS but one: the server steps past them
        for port in PORTS:
            probe = socket.socket()
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                probe.close()
                continue
            held.append(probe)
            if len(held) == 1:
                break
        assert held, "no port of PORTS is free here"
        blocked = held[0].getsockname()[1]
        first = make_server()
        servers.append(first)
        second = make_server()
        servers.append(second)
        ports = [server.server_address[1] for server in servers]
        assert all(port in PORTS and port != blocked for port in ports) and ports[0] != ports[1]
    finally:
        for server in servers:
            server.server_close()
        for probe in held:
            probe.close()


def test_a_page_s_burst_of_connections_can_wait_while_the_server_is_busy():
    # A page asks for its scripts over six connections at once, a new connection a file; while the
    # server is busy for a moment they wait in its queue. With the usual queue of five the sixth was
    # refused now and then, a script did not load and the page never came up.
    server = make_server(free_port())  # listening; nobody takes the connections yet
    waiting = []
    try:
        for _ in range(32):
            one = socket.socket()
            one.settimeout(2)
            one.connect(("127.0.0.1", server.server_address[1]))
            waiting.append(one)
    finally:
        for one in waiting:
            one.close()
        server.server_close()
    assert len(waiting) == 32


def test_a_port_that_is_taken_is_refused():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        with pytest.raises(OSError):
            make_server(probe.getsockname()[1])
    server = serve()
    try:
        with pytest.raises(OSError):
            make_server(server.server_address[1])
    finally:
        stop(server)


@pytest.mark.parametrize("platform, reused", [("win32", False), ("darwin", True), ("linux", True)])
def test_a_port_is_shared_on_windows_by_no_one_and_taken_again_at_once_elsewhere(platform, reused):
    # SO_REUSEADDR: on Windows it would let a second server share a port that is taken, so it is off there. On macOS
    # and Linux it lets a server take again at once a port whose old connections wait out their TIME_WAIT (half a
    # minute or more), and a second server on 127.0.0.1 and a port another one listens on is still refused (on macOS
    # it may also bind 127.0.0.1 beside another program that listens on that port of every address).
    assert server_module._reuse_address(platform) is reused
    assert server_module._Server.allow_reuse_address is server_module._reuse_address(sys.platform)


@pytest.mark.skipif(sys.platform == "win32", reason="on Windows the port is never reused (SO_REUSEADDR would share it)")
def test_a_server_started_again_at_once_takes_the_port_its_last_one_had_connections_on():
    server = serve()
    port = server.server_address[1]
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
            # the server closes the connection after its answer: its side of it waits in TIME_WAIT on the port
            client.sendall(f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode())
            while client.recv(65536):
                pass
    finally:
        stop(server)
    again = make_server(port)
    again.server_close()


# ---------------------------------------------------------------------------------------------
# render, auto, save, soundfont

def quartet():
    """Four voices that stay in their own range: a violin, a second violin, a viola and a cello part."""
    return make_midi([
        {"name": "Violin 1", "notes": [(0, 2, 84, 80), (2, 2, 86, 80)]},
        {"name": "Violin 2", "notes": [(0, 2, 76, 80), (2, 2, 77, 80)]},
        {"name": "Viola", "notes": [(0, 2, 64, 80), (2, 2, 62, 80)]},
        {"name": "Cello", "notes": [(0, 2, 45, 80), (2, 2, 43, 80)]},
    ])


def opened_state(base, data, targets=()):
    _, opened, _ = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})
    state = opened["state"]
    state["targets"] = [{"id": f"t{place}", "instrument": instrument, "auto": False} for place, instrument in enumerate(targets, 1)]
    return state


def rendered_state(base, data, targets=("vn1", "vn2", "va", "vc")):
    state = opened_state(base, data, targets)
    _, answer, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    return {**state, "targets": answer["targets"], "placement": answer["placement"]}


# A target's own settings as the server writes them when it has none: it follows the piece's.
NONE_OF_ITS_OWN = {"divisi": None, "doublingMain": None, "doublingSub": None}


def test_render_gives_the_placement(served):
    base, _ = served
    data = quartet()
    state = opened_state(base, data, ("vn1", "vn2", "va", "vc"))
    status, answer, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert status == 200
    assert sorted(answer["placement"]) == sorted(f"{track}:{place}" for track in "1234" for place in (0, 1))
    assert all(len(ids) == 1 for ids in answer["placement"].values())
    assert set(answer["overflow"]) == {"short", "missing", "outOfRange", "pinned", "divisiHint"}
    assert answer["engine"] == "rules"
    # (the targets were sent without settings of their own: they come back following the piece's)
    assert answer["targets"] == [{**target, **NONE_OF_ITS_OWN} for target in state["targets"]]


def test_the_program_separates_with_the_rules_unless_told_otherwise(served, monkeypatch):
    base, _ = served
    data = quartet()
    _, rendered, _ = call(base, "/api/render", {"midi": b64(data), "state": opened_state(base, data, ("vn1", "vn2", "va", "vc"))})
    assert rendered["engine"] == "rules"
    # auto-arrange chooses by the rules engine's own trials (dealing a candidate is not asked for), then renders by it
    def dealt(*args, **kwargs):
        raise AssertionError("auto-arrange dealt a candidate")

    monkeypatch.setattr(auto_module, "_by_dealing", dealt)
    status, arranged_now, _ = call(base, "/api/auto", {"midi": b64(data), "state": opened_state(base, data)})
    assert status == 200 and arranged_now["engine"] == "rules"
    assert [target["instrument"] for target in arranged_now["targets"]] == ["vn1", "vn2", "va", "vc"]


def test_status_names_the_engine_the_program_renders_with(served):
    base, _ = served
    _, said, _ = call(base, "/api/status")
    assert said["engine"] == "rules"
    # (a server that was not asked for the model names no problem of it, whatever the model)
    assert said["modelProblem"] is None


@pytest.fixture
def fresh_model():
    """The program's model read afresh in the test, and nothing of it left behind."""
    model.forget()
    yield
    model.forget()


def asked_of(server, data, targets=("vn1", "vn2", "va", "vc")):
    """What a server says of itself and of a piece: (its status, a render's answer, auto-arrange's answer)."""
    base = f"http://127.0.0.1:{server.server_address[1]}"
    _, said, _ = call(base, "/api/status")
    _, rendered, _ = call(base, "/api/render", {"midi": b64(data), "state": opened_state(base, data, targets)})
    status, arranged_now, _ = call(base, "/api/auto", {"midi": b64(data), "state": opened_state(base, data)})
    assert status == 200, arranged_now
    return said, rendered, arranged_now


@needs_runtime
def test_a_server_renders_and_arranges_with_the_engine_it_was_started_with(tmp_path, monkeypatch, fresh_model):
    monkeypatch.setenv(model.MODEL_ENV, str(copy_of_tiny(tmp_path / "model")))
    for engine in ("model", "deal", "rules"):
        server = serve(engine=engine)
        try:
            said, rendered, arranged_now = asked_of(server, quartet())
        finally:
            stop(server)
        assert said["engine"] == rendered["engine"] == arranged_now["engine"] == engine, engine
        assert said["modelProblem"] is rendered["modelProblem"] is arranged_now["modelProblem"] is None, engine
    with pytest.raises(ValueError):
        make_server(free_port(), engine="net")


# (that a file is no model only ONNX Runtime finds: where it cannot be imported, its absence is the problem said)
@pytest.mark.parametrize("problem", runtime_marked(["missing", "broken", "version", "runtime"], "broken"))
def test_a_server_asked_for_a_model_it_cannot_use_says_why_and_renders_with_the_rules(tmp_path, monkeypatch, fresh_model,
                                                                                    problem):
    server = serve()
    try:
        by_rules = asked_of(server, quartet())
    finally:
        stop(server)
    a_model_that(problem, tmp_path, monkeypatch)
    server = serve(engine="model")
    try:
        said, rendered, arranged_now = asked_of(server, quartet())
    finally:
        stop(server)
    assert said["engine"] == rendered["engine"] == arranged_now["engine"] == "rules"
    assert said["modelProblem"] == rendered["modelProblem"] == arranged_now["modelProblem"] == problem
    assert {**rendered, "modelProblem": None} == by_rules[1] and {**arranged_now, "modelProblem": None} == by_rules[2]


def test_the_status_says_why_not_the_model_when_its_description_is_not_utf_8(tmp_path, monkeypatch, fresh_model):
    # a description of the program's model that cannot be decoded: the page still starts, with the rules, and says why
    undecodable = copy_of_tiny(tmp_path / "not utf-8")
    undecodable.with_suffix(".json").write_bytes(b'{"features_version": 1, "name": "\xff\xfe"}')
    monkeypatch.setenv(model.MODEL_ENV, str(undecodable))
    offered = [{"name": "rules", "problem": None}, {"name": "model", "problem": "broken"}]
    for engine, problem in (("rules", None), ("model", "broken")):
        server = serve(engine=engine)
        try:
            status, said, _ = call(f"http://127.0.0.1:{server.server_address[1]}", "/api/status")
        finally:
            stop(server)
        assert status == 200 and said["engine"] == "rules" and said["modelProblem"] == problem, (engine, said)
        assert said["engines"] == offered, engine


@needs_runtime
def test_a_render_the_model_fails_while_scoring_answers_with_the_rules_and_says_so(tmp_path, monkeypatch, fresh_model):
    failing = replace(model.load(copy_of_tiny(tmp_path / "good")), session=Failing())
    monkeypatch.setattr(model, "usable", lambda: failing)
    server = serve(engine="model")
    try:
        said, rendered, arranged_now = asked_of(server, quartet())
    finally:
        stop(server)
    # the model could be used when the server was asked; it failed while it scored the piece
    assert said["engine"] == "model" and said["modelProblem"] is None
    assert rendered["engine"] == arranged_now["engine"] == "rules"
    assert rendered["modelProblem"] == arranged_now["modelProblem"] == "runtime"


@needs_runtime
def test_a_refusal_of_safe_says_why_not_the_model_when_the_model_failed(tmp_path, monkeypatch, fresh_model):
    # a server whose model fails while it scores; auto-arrange with safe on three_lines() is refused
    good = model.load(copy_of_tiny(tmp_path / "good"))
    failing = replace(good, session=Failing())
    monkeypatch.setattr(model, "usable", lambda: failing)
    server = serve()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        state = opened_state(base, three_lines())
        status, said, _ = call(base, "/api/auto", {"midi": b64(three_lines()), "state": state, "engine": "model", "safe": True})
        assert status == 400 and said["modelProblem"] == "runtime"
        status, by_rules, _ = call(base, "/api/auto", {"midi": b64(three_lines()), "state": state, "engine": "rules", "safe": True})
        assert status == 400 and by_rules["modelProblem"] is None and said["error"] == by_rules["error"]
        # the model that ran: refused as the rules are (its search weighed as theirs), and nothing said of the model
        monkeypatch.setattr(model, "usable", lambda: good)
        status, by_model, _ = call(base, "/api/auto", {"midi": b64(three_lines()), "state": state, "engine": "model", "safe": True})
        assert status == 400 and by_model == by_rules
    finally:
        stop(server)


@pytest.mark.parametrize("problem", runtime_marked(["missing", "broken", "version", "runtime"], "broken"))
def test_a_refusal_of_safe_says_why_not_the_model_when_the_model_cannot_be_used(tmp_path, monkeypatch, fresh_model,
                                                                                problem):
    a_model_that(problem, tmp_path, monkeypatch)
    server = serve(engine="model")
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        state = opened_state(base, three_lines())
        status, said, _ = call(base, "/api/auto", {"midi": b64(three_lines()), "state": state, "safe": True})
        assert status == 400 and said["modelProblem"] == problem
        status, by_rules, _ = call(base, "/api/auto", {"midi": b64(three_lines()), "state": state, "engine": "rules", "safe": True})
        assert status == 400 and by_rules == {**said, "modelProblem": None}
    finally:
        stop(server)


# ---------------------------------------------------------------------------------------------
# the engine a request names (the page's select), and the engines the status offers

def named(server, data, engine=None, targets=("vn1", "vn2", "va", "vc")):
    """A render's answer and auto-arrange's, both asked with that engine (None: no `engine` in the request)."""
    base = f"http://127.0.0.1:{server.server_address[1]}"
    asked = {} if engine is None else {"engine": engine}
    status, rendered, _ = call(base, "/api/render", {"midi": b64(data), "state": opened_state(base, data, targets), **asked})
    assert status == 200, rendered
    status, arranged_now, _ = call(base, "/api/auto", {"midi": b64(data), "state": opened_state(base, data), **asked})
    assert status == 200, arranged_now
    return rendered, arranged_now


@needs_runtime
def test_a_render_and_auto_arrange_run_with_the_engine_the_request_names_whatever_the_server_was_started_with(
        tmp_path, monkeypatch, fresh_model):
    monkeypatch.setenv(model.MODEL_ENV, str(copy_of_tiny(tmp_path / "model")))
    data = quartet()
    by_own = {}
    for own in ENGINES:
        server = serve(engine=own)
        try:
            by_own[own] = named(server, data)
        finally:
            stop(server)
    for own in ("rules", "model"):
        server = serve(engine=own)
        try:
            for engine in ENGINES:
                rendered, arranged_now = named(server, data, engine)
                assert rendered["engine"] == arranged_now["engine"] == engine, (own, engine)
                assert rendered["modelProblem"] is arranged_now["modelProblem"] is None, (own, engine)
                # what a server started with that engine answers when the request names none
                assert (rendered, arranged_now) == by_own[engine], (own, engine)
            # a request that names none: the server's own
            assert named(server, data) == by_own[own], own
        finally:
            stop(server)


@pytest.mark.parametrize("engine", ["net", "", "Rules", 3, None, True, ["rules"], {"name": "rules"}],
                         ids=["a name of no engine", "empty", "another case", "a number", "null", "true", "a list", "an object"])
def test_an_engine_that_is_none_is_a_request_that_cannot_be_handled_said_before_anything_is_computed(served, monkeypatch, engine):
    base, _ = served
    data = quartet()
    state = opened_state(base, data, ("vn1", "vn2", "va", "vc"))

    def computed(*args, **kwargs):
        raise AssertionError("something was computed")

    for name in ("parse_midi", "state_from_json", "separate", "auto_targets"):
        monkeypatch.setattr(server_module, name, computed)
    for path in ("/api/render", "/api/auto"):
        status, said, _ = call(base, path, {"midi": b64(data), "state": state, "engine": engine}, headers={"X-Language": "en"})
        assert (status, said) == (400, {"error": say("request.bad", "en")}), path


def test_a_request_for_the_model_on_a_server_of_the_rules_whose_model_is_missing_is_answered_by_the_rules_and_says_why(
        tmp_path, monkeypatch, fresh_model):
    a_model_that("missing", tmp_path, monkeypatch)
    server = serve()
    try:
        by_rules = named(server, quartet())
        rendered, arranged_now = named(server, quartet(), "model")
    finally:
        stop(server)
    assert rendered["engine"] == arranged_now["engine"] == "rules"
    assert rendered["modelProblem"] == arranged_now["modelProblem"] == "missing"
    assert ({**rendered, "modelProblem": None}, {**arranged_now, "modelProblem": None}) == by_rules
    assert by_rules[0]["modelProblem"] is by_rules[1]["modelProblem"] is None


@pytest.mark.parametrize("problem", [None, "missing"], ids=["a model it can use", "a model that is missing"])
def test_a_request_for_the_rules_on_a_server_started_for_the_model_names_no_problem_of_the_model(tmp_path, monkeypatch, fresh_model,
                                                                                                  problem):
    if problem is None:
        monkeypatch.setenv(model.MODEL_ENV, str(copy_of_tiny(tmp_path / "model")))
    else:
        a_model_that(problem, tmp_path, monkeypatch)
    server = serve(engine="model")
    try:
        rendered, arranged_now = named(server, quartet(), "rules")
    finally:
        stop(server)
    assert rendered["engine"] == arranged_now["engine"] == "rules"
    assert rendered["modelProblem"] is arranged_now["modelProblem"] is None


def engines_said(engine):
    server = serve(engine=engine)
    try:
        return call(f"http://127.0.0.1:{server.server_address[1]}", "/api/status")[1]
    finally:
        stop(server)


@needs_runtime
def test_status_lists_the_engines_the_page_offers_each_with_why_it_cannot_be_used(tmp_path, monkeypatch, fresh_model):
    monkeypatch.setenv(model.MODEL_ENV, str(copy_of_tiny(tmp_path / "model")))
    both = [{"name": "rules", "problem": None}, {"name": "model", "problem": None}]
    for engine in ("rules", "model"):
        said = engines_said(engine)
        assert said["engines"] == both and said["engine"] == engine and said["modelProblem"] is None, engine
    # deal is offered only by a server started with it, after the two
    said = engines_said("deal")
    assert said["engines"] == [*both, {"name": "deal", "problem": None}] and said["engine"] == "deal"


# (that a file is no model only ONNX Runtime finds: where it cannot be imported, its absence is the problem said)
@pytest.mark.parametrize("problem", runtime_marked(["missing", "broken", "version", "runtime"], "broken"))
def test_status_says_why_the_model_cannot_be_used_whatever_the_server_was_started_with(tmp_path, monkeypatch, fresh_model, problem):
    a_model_that(problem, tmp_path, monkeypatch)
    engines = [{"name": "rules", "problem": None}, {"name": "model", "problem": problem}]
    said = engines_said("rules")
    # (the server was not asked for the model: its own engine, the rules, has no problem)
    assert said["engines"] == engines and said["engine"] == "rules" and said["modelProblem"] is None
    said = engines_said("model")
    assert said["engines"] == engines and said["engine"] == "rules" and said["modelProblem"] == problem


UPPER = (72, 74, 76, 77, 79, 77, 76, 74)  # from C5
LOWER = (48, 50, 52, 53, 55, 53, 52, 50)  # from C3: within the viola and the cello, below the violins


def two_voices():
    """Two lines of eight notes on four tracks: two of the tracks rest all through, and may play a line along."""
    return make_midi([{"notes": [(beat, 1, pitch, 80) for beat, pitch in enumerate(UPPER)]},
                      {"notes": [(beat, 1, pitch, 80) for beat, pitch in enumerate(LOWER)]}])


def test_a_render_with_doubling_on_puts_notes_on_two_tracks(served):
    base, _ = served
    data = two_voices()
    state = opened_state(base, data, ("vn1", "vn2", "va", "vc"))
    _, plain, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert all(len(where) == 1 for where in plain["placement"].values())
    state["doubling"] = True
    status, doubled, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert status == 200 and len(doubled["placement"]) == 16
    assert {tuple(where) for where in doubled["placement"].values()} == {("t1", "t2"), ("t4", "t3")}


def test_render_makes_an_other_track_when_it_is_needed(served):
    base, _ = served
    data = quartet()
    state = opened_state(base, data, ("vn1",))
    _, answer, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert answer["targets"][-1] == {"id": "t2", "instrument": "other", "auto": True, **NONE_OF_ITS_OWN}


def test_a_render_answers_with_the_targets_own_settings(served):
    base, _ = served
    data = quartet()
    state = opened_state(base, data, ("vn1", "vn2", "va", "vc"))
    state["targets"][0].update(divisi=2, doublingMain=False)
    state["targets"][3].update(doublingSub=True, divisi=None)
    _, answer, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert answer["targets"][0] == {"id": "t1", "instrument": "vn1", "auto": False, "divisi": 2, "doublingMain": False, "doublingSub": None}
    assert answer["targets"][3] == {"id": "t4", "instrument": "vc", "auto": False, "divisi": None, "doublingMain": None, "doublingSub": True}
    assert all(set(target) == {"id", "instrument", "auto", "divisi", "doublingMain", "doublingSub"} for target in answer["targets"])
    # auto-arrange keeps them on a target it uses again
    _, arranged, _ = call(base, "/api/auto", {"midi": b64(data), "state": state})
    assert arranged["targets"][0] == answer["targets"][0] and arranged["targets"][3] == answer["targets"][3]


def test_a_target_s_own_divisi_changes_the_render(served):
    base, _ = served
    data = make_midi([{"notes": [(0, 2, 84, 80), (0, 2, 76, 80), (0, 2, 67, 80), (2, 2, 86, 80), (2, 2, 77, 80)]}])
    state = opened_state(base, data, ("vn1",))
    _, plain, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert [target["instrument"] for target in plain["targets"]] == ["vn1", "other"]
    state["targets"][0]["divisi"] = 3
    _, own, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert [target["instrument"] for target in own["targets"]] == ["vn1"]
    assert all(where == ["t1"] for where in own["placement"].values()) and len(own["placement"]) == 5


@pytest.mark.parametrize("setting", [{"divisi": "2"}, {"divisi": True}, {"doublingMain": "on"}, {"doublingSub": 1}])
def test_a_target_s_setting_of_another_kind_is_refused_with_a_sentence(served, setting):
    base, _ = served
    data = quartet()
    state = opened_state(base, data, ("vn1",))
    state["targets"][0].update(setting)
    status, said, _ = call(base, "/api/render", {"midi": b64(data), "state": state}, headers={"X-Language": "ja"})
    assert status == 400 and said["error"] == say("state.shape", "ja")


def test_render_with_nothing_to_compute_is_no_error(served):
    base, _ = served
    data = quartet()
    state = opened_state(base, data, ("vn1",))
    for source in state["sources"].values():
        source["use"] = False
    status, answer, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert status == 200 and answer["placement"] == {}


def test_auto_chooses_the_tracks_and_renders(served):
    base, _ = served
    data = quartet()
    state = opened_state(base, data)
    status, answer, _ = call(base, "/api/auto", {"midi": b64(data), "state": state})
    assert status == 200
    assert [target["instrument"] for target in answer["targets"]] == ["vn1", "vn2", "va", "vc"]
    ids = {target["id"] for target in answer["targets"]}
    assert len(answer["placement"]) == 8
    assert all(set(where) <= ids for where in answer["placement"].values())


# --- auto-arrange's settings: safe, divisi extend to, track extend to

def three_lines():
    """Three lines and a fourth voice that sounds for two notes only: auto-arrange chooses three tracks (the two
    notes are within what it allows to go to other), and the two go to other for lack of a seat."""
    lines = [(beat, 1, pitch, 80) for beat in range(40) for pitch in (79, 64, 48)]
    return make_midi([{"notes": lines + [(10, 1, 71, 80), (30, 1, 71, 80)]}])


def arranged(base, data, headers=None, **settings):
    """POST /api/auto on the piece as it opens, with the settings given: (status, answer)."""
    state = opened_state(base, data)
    status, answer, _ = call(base, "/api/auto", {"midi": b64(data), "state": state, **settings}, headers=headers)
    return status, answer


def strings_of(answer):
    return [target["instrument"] for target in answer["targets"] if target["instrument"] != "other"]


def on_other(answer):
    other = {target["id"] for target in answer["targets"] if target["instrument"] == "other"}
    return sum(1 for where in answer["placement"].values() if set(where) & other)


def test_auto_with_safe_is_refused_with_its_reasons_when_the_engine_sends_a_note_to_other(served):
    # 400, the sentence counts the notes by reason in the page's language; nothing about the state changes (the answer holds no state)
    base, _ = served
    status, said = arranged(base, three_lines(), headers={"X-Language": "ja"}, safe=True)
    assert status == 400 and set(said) == {"error", "modelProblem"} and said["modelProblem"] is None
    assert said["error"] == (say("auto.unsafe", "ja", reasons=say("auto.unsafe.short", "ja", count="2"))
                             + say("auto.unsafe.extend", "ja") + say("auto.unsafe.hint", "ja", divisi=2))
    # by every reason at once, in the order short, out of range, pinned: the three lines with a note above every
    # range, and a source named as a viola whose notes lie above the viola's range; four of them no instrument may take
    lines = [(beat, 1, pitch, 80) for beat in range(40) for pitch in (79, 64, 48)]
    data = make_midi([{"notes": lines + [(10, 1, 71, 80), (30, 1, 71, 80), (33.5, 0.5, 106, 80)]},
                      {"name": "Viola", "notes": [(beat, 1, 100, 80) for beat in range(20, 23)]}])
    status, said = arranged(base, data, headers={"X-Language": "ko"}, safe=True)
    reasons = [say(f"auto.unsafe.{reason}", "ko", count=count) for reason, count in
               (("short", "2"), ("out_of_range", "1"), ("pinned", "3"))]
    assert status == 400 and said["error"] == (say("auto.unsafe", "ko", reasons=say("auto.unsafe.and", "ko").join(reasons))
                                               + say("auto.unsafe.hopeless", "ko", count="4") + say("auto.unsafe.extend", "ko")
                                               + say("auto.unsafe.hint", "ko", divisi=2))


def test_the_refusal_says_the_range_of_the_tracks_chosen_and_offers_the_extends_only_when_larger_numbers_could_seat_more(served):
    base, _ = served
    # notes below the cello, the quartet chosen: out of the range of the tracks chosen, not of every instrument (a
    # contrabass takes them), and the extends offered
    below = make_midi([{"notes": [(beat, 1, pitch, 80) for beat in range(40) for pitch in (76, 67, 60, 48)]
                        + [(10, 1, 30, 80), (30, 1, 30, 80)]}])
    status, said = arranged(base, below, headers={"X-Language": "en"}, safe=True)
    assert status == 400 and said["error"] == (say("auto.unsafe", "en", reasons=say("auto.unsafe.out_of_range", "en", count="2"))
                                               + say("auto.unsafe.extend", "en"))
    assert "every track chosen" in said["error"] and "every instrument" not in said["error"] and "outside" not in said["error"]
    assert arranged(base, below, safe=True, tracks_to=5)[0] == 200
    # a note above every range: the count no instrument may take, and nothing offered, whatever the numbers
    above = make_midi([{"notes": [(beat, 1, pitch, 80) for beat in range(20) for pitch in (72, 48)] + [(25, 1, 106, 80)]}])
    for numbers in ({}, {"divisi_to": 6, "tracks_to": 1000}):
        status, said = arranged(base, above, headers={"X-Language": "en"}, safe=True, **numbers)
        assert status == 400 and said["error"] == (say("auto.unsafe", "en", reasons=say("auto.unsafe.out_of_range", "en", count="1"))
                                                   + say("auto.unsafe.hopeless", "en", count="1")), numbers
    # the largest numbers sent, a step tried and taken back and a track added, a note still left: nothing offered
    twice = make_midi([{"notes": [(beat, 1, 72, 80) for beat in range(60)] + [(45, 1, 106, 80)]}, {"notes": [(30, 1, 72, 80)]}])
    status, said = arranged(base, twice, headers={"X-Language": "ja"}, safe=True, divisi_to=6, tracks_to=1000)
    assert status == 400 and said["error"] == (say("auto.unsafe", "ja", reasons=say("auto.unsafe.out_of_range", "ja", count="1"))
                                               + say("auto.unsafe.hopeless", "ja", count="1"))


def test_the_offer_follows_whether_larger_numbers_could_try_more_not_the_reasons(served, monkeypatch):
    base, _ = served
    raised = {}

    def refused(doc, state, **settings):
        raise server_module.NoSafeEnsemble(raised["overflow"], hopeless=raised["hopeless"], more=raised["more"], stopped=0,
                                           engine="rules")

    monkeypatch.setattr(server_module, "auto_targets", refused)
    for overflow, hopeless, more, extend in ((Overflow(short=3, missing=1), 0, False, False), (Overflow(out_of_range=2), 0, True, True),
                                             (Overflow(pinned=2), 2, False, False)):
        raised.update(overflow=overflow, hopeless=hopeless, more=more)
        _, said = arranged(base, quartet(), headers={"X-Language": "en"}, safe=True)
        assert (say("auto.unsafe.extend", "en") in said["error"]) is extend, said
        assert (say("auto.unsafe.hopeless", "en", count=str(hopeless)) in said["error"]) is bool(hopeless), said
        assert say("auto.unsafe.stopped", "en", count="0") not in said["error"], said


def test_a_refusal_after_the_steps_stopped_at_their_most_says_so_and_offers_no_larger_numbers(served, monkeypatch):
    base, _ = served

    def refused(doc, state, **settings):
        raise server_module.NoSafeEnsemble(Overflow(short=1234, missing=2, divisi_hint=3), hopeless=5, more=False, stopped=1200,
                                           engine="rules")

    monkeypatch.setattr(server_module, "auto_targets", refused)
    for language in ("ko", "en", "ja"):
        status, said = arranged(base, quartet(), headers={"X-Language": language}, safe=True)
        assert status == 400 and said["error"] == (say("auto.unsafe", language, reasons=say("auto.unsafe.short", language, count="1,234"))
                                                   + say("auto.unsafe.hopeless", language, count="5")
                                                   + say("auto.unsafe.stopped", language, count="1,200")
                                                   + say("auto.unsafe.hint", language, divisi=3)), language
        assert say("auto.unsafe.extend", language) not in said["error"]


def test_the_refusal_names_the_divisi_that_would_seat_the_notes_when_it_is_known(served, monkeypatch):
    base, _ = served

    def refused(doc, state, **settings):
        raise server_module.NoSafeEnsemble(Overflow(short=1234, missing=2, divisi_hint=3), hopeless=0, more=True, stopped=0,
                                           engine="rules")

    monkeypatch.setattr(server_module, "auto_targets", refused)
    status, said = arranged(base, quartet(), headers={"X-Language": "en"}, safe=True)
    assert status == 400 and said["error"] == (say("auto.unsafe", "en", reasons=say("auto.unsafe.short", "en", count="1,234"))
                                               + say("auto.unsafe.extend", "en") + say("auto.unsafe.hint", "en", divisi=3))


def test_the_refusal_of_a_real_piece_names_the_divisi_when_the_engine_knows_it(served):
    # Of the three lines and the fourth voice of two notes, the two find a seat with divisi 2.
    base, _ = served
    status, said = arranged(base, three_lines(), headers={"X-Language": "en"}, safe=True)
    assert status == 400 and said["error"] == (say("auto.unsafe", "en", reasons=say("auto.unsafe.short", "en", count="2"))
                                               + say("auto.unsafe.extend", "en") + say("auto.unsafe.hint", "en", divisi=2))


def test_auto_with_safe_answers_as_ever_when_nothing_is_sent_to_other(served):
    base, _ = served
    status, safe = arranged(base, quartet(), safe=True)
    assert status == 200 and strings_of(safe) == ["vn1", "vn2", "va", "vc"] and on_other(safe) == 0
    assert safe == arranged(base, quartet())[1]


def test_auto_with_tracks_to_adds_tracks_and_with_divisi_to_writes_an_own_divisi(served):
    base, _ = served
    _, usual = arranged(base, three_lines())
    assert len(strings_of(usual)) == 3 and on_other(usual) == 2
    status, four = arranged(base, three_lines(), tracks_to=4)
    assert status == 200 and len(strings_of(four)) == 4 and on_other(four) == 0
    assert all(target["divisi"] is None for target in four["targets"])
    status, raised = arranged(base, three_lines(), divisi_to=2)
    assert status == 200 and strings_of(raised) == strings_of(usual) and on_other(raised) == 0
    assert sorted(target["divisi"] for target in raised["targets"] if target["divisi"] is not None) == [2]
    # both at once, and safe: it is done
    status, both = arranged(base, three_lines(), safe=True, divisi_to=2, tracks_to=4)
    assert status == 200 and on_other(both) == 0


def test_auto_without_the_three_is_as_before(served):
    base, _ = served
    status, plain = arranged(base, three_lines())
    assert status == 200 and len(strings_of(plain)) == 3 and on_other(plain) == 2
    assert arranged(base, three_lines(), safe=False, divisi_to=0, tracks_to=0) == (200, plain)


@pytest.mark.parametrize("settings", [
    {"safe": "yes"}, {"safe": 1}, {"safe": None},
    {"divisi_to": -1}, {"divisi_to": 7}, {"divisi_to": 1.5}, {"divisi_to": "2"}, {"divisi_to": True}, {"divisi_to": None},
    {"tracks_to": -1}, {"tracks_to": 2.5}, {"tracks_to": "5"}, {"tracks_to": True}, {"tracks_to": None},
])
def test_safe_must_be_a_boolean_and_the_numbers_whole_not_below_zero_and_the_divisi_within_its_limit(served, settings, monkeypatch):
    # 400 each, said before the engine is asked anything; tracks_to 1000 is taken
    base, _ = served
    asked, real = [], server_module.auto_targets

    def watched(doc, state, **numbers):
        asked.append(numbers)
        return real(doc, state, **numbers)

    monkeypatch.setattr(server_module, "auto_targets", watched)
    status, said = arranged(base, quartet(), headers={"X-Language": "en"}, **settings)
    assert status == 400 and said == {"error": say("request.bad", "en")}
    assert asked == []
    status, taken = arranged(base, quartet(), tracks_to=1000, divisi_to=6)
    assert status == 200 and strings_of(taken) == ["vn1", "vn2", "va", "vc"] and len(asked) == 1


@pytest.mark.parametrize("fault", (ValueError, RuntimeError))
def test_a_fault_inside_the_engine_is_answered_alike_when_auto_arranging_and_when_rendering(served, monkeypatch, fault):
    base, _ = served
    data = quartet()
    state = opened_state(base, data, ("vn1", "vn2", "va", "vc"))

    def broken(*args, **kwargs):
        raise fault("a fault inside the engine")

    monkeypatch.setattr(server_module, "auto_targets", broken)
    monkeypatch.setattr(server_module, "separate", broken)
    auto = call(base, "/api/auto", {"midi": b64(data), "state": state}, headers={"X-Language": "en"})[:2]
    render = call(base, "/api/render", {"midi": b64(data), "state": state}, headers={"X-Language": "en"})[:2]
    assert auto == render


@pytest.mark.parametrize("fault", (ValueError, KeyError, TypeError, RuntimeError))
def test_a_fault_inside_the_engine_is_a_fault_of_the_server_not_a_bad_request(served, monkeypatch, fault):
    # What the engine raises is the program's own fault (its weights, the shape of its scores), never something the
    # request got wrong: it is answered 500 with what it was, not 400 "cannot be handled".
    base, _ = served
    data = quartet()
    state = opened_state(base, data, ("vn1", "vn2", "va", "vc"))

    def broken(*args, **kwargs):
        raise fault("a fault inside the engine")

    monkeypatch.setattr(server_module, "auto_targets", broken)
    monkeypatch.setattr(server_module, "separate", broken)
    for path in ("/api/render", "/api/auto"):
        status, said, _ = call(base, path, {"midi": b64(data), "state": state}, headers={"X-Language": "en"})
        assert status == 500 and f"{fault.__name__}: " in said["error"] and "a fault inside the engine" in said["error"], path
    # what the request itself got wrong is still its own: a state of another kind
    assert call(base, "/api/render", {"midi": b64(data), "state": "no state"})[0] == 400


@pytest.mark.parametrize("value, kind", [(float("nan"), "ValueError"), (object(), "TypeError")], ids=["NaN", "no JSON"])
def test_an_answer_that_json_cannot_write_is_a_fault_and_is_answered(served, monkeypatch, value, kind):
    # What a handler answers is written as JSON before anything is sent: a value JSON has no form for is the program's
    # fault, answered 500 with what it was, so that the page can say it.
    base, _ = served
    monkeypatch.setitem(server_module._POST, "/api/stop", lambda body: {"value": value})
    status, said, _ = call(base, "/api/stop", {"job": "no-such-job-1"}, headers={"X-Language": "en"})
    assert status == 500 and said["error"].startswith(say("server.error", "en", why=f"{kind}: ")[:-1])


def results(data):
    """The result tracks of a saved file: {track name: [(pitch, tick), ...]}."""
    return {name: sorted((pitch, tick) for pitch, tick, *_ in notes) for name, notes in result_notes(data).items()}


def result_notes(data):
    file = mido.MidiFile(file=__import__("io").BytesIO(data))
    found = {}
    for track in file.tracks[5:]:
        now, started = 0, {}
        name = next((m.name for m in track if m.type == "track_name"), "")
        notes = found.setdefault(name, [])
        for message in track:
            now += message.time
            if message.type == "note_on" and message.velocity:
                started[message.note] = now
                notes.append((message.note, now))
    return found


def test_save_writes_what_the_state_places(served):
    base, folder = served
    data = quartet()
    state = rendered_state(base, data)
    status, said, _ = call(base, "/api/save", {"midi": b64(data), "state": state, "folder": str(folder), "name": "out.mid",
                                               "incremental": False, "source": None})
    assert status == 200
    assert said == {"path": str((folder / "out.mid")), "name": "out.mid", "next": "out.mid"}
    written = (folder / "out.mid").read_bytes()
    assert not (folder / "out.mid.part").exists()
    original = mido.MidiFile(file=__import__("io").BytesIO(data))
    after = mido.MidiFile(file=__import__("io").BytesIO(written))
    assert len(after.tracks) == len(original.tracks) + 4
    assert after.tracks[:len(original.tracks)] == original.tracks
    notes = sorted(pitch for track in result_notes(written).values() for pitch, _ in track)
    assert notes == sorted([84, 86, 76, 77, 64, 62, 45, 43])
    assert sorted(pitch for pitch, _ in result_notes(written)["Violin 1"]) == [84, 86]


def test_incremental_saving_counts_on(served):
    base, folder = served
    data = quartet()
    state = rendered_state(base, data)
    ask = {"midi": b64(data), "state": state, "folder": str(folder), "name": "out.mid", "incremental": True, "source": None}
    first = call(base, "/api/save", ask)[1]
    second = call(base, "/api/save", ask)[1]
    assert (first["name"], first["next"]) == ("out_001.mid", "out_002.mid")
    assert (second["name"], second["next"]) == ("out_002.mid", "out_003.mid")
    assert (folder / "out_001.mid").is_file() and (folder / "out_002.mid").is_file()


def test_the_source_is_never_written_over(served):
    base, folder = served
    data = quartet()
    source = folder / "q.mid"
    source.write_bytes(data)
    state = rendered_state(base, data)
    status, said, _ = call(base, "/api/save", {"midi": b64(data), "state": state, "folder": str(folder), "name": "q.mid",
                                               "incremental": False, "source": str(source)})
    assert status == 400 and said["error"] == say("save.source")
    assert source.read_bytes() == data


def test_a_dropped_file_is_not_written_over_either(served):
    base, folder = served
    data = quartet()
    (folder / "q.mid").write_bytes(data)
    state = rendered_state(base, data)
    status, said, _ = call(base, "/api/save", {"midi": b64(data), "state": state, "folder": str(folder), "name": "q.mid",
                                               "incremental": False, "source": None})
    assert status == 400 and said["error"] == say("save.source")
    assert (folder / "q.mid").read_bytes() == data


def test_a_save_with_notes_that_were_never_placed_is_refused(served):
    base, folder = served
    data = quartet()
    state = opened_state(base, data, ("vn1", "vn2", "va", "vc"))
    status, said, _ = call(base, "/api/save", {"midi": b64(data), "state": state, "folder": str(folder), "name": "o.mid",
                                               "incremental": False, "source": None})
    assert status == 400 and said["error"] == say("save.unplaced")
    assert not (folder / "o.mid").exists()


def test_a_deleted_note_counts_as_placed(served):
    base, folder = served
    data = quartet()
    state = rendered_state(base, data)
    state["placement"]["1:0"] = []
    status, _, _ = call(base, "/api/save", {"midi": b64(data), "state": state, "folder": str(folder), "name": "o.mid",
                                            "incremental": False, "source": None})
    assert status == 200


@pytest.mark.parametrize("name, folder, key", [
    ("", None, "save.empty"),
    ("a/b.mid", None, "save.characters"),
    ("o.mid", "missing", "save.no_folder"),
], ids=["empty name", "a slash in the name", "no folder"])
def test_what_cannot_be_saved(served, name, folder, key):
    base, where = served
    data = quartet()
    state = rendered_state(base, data)
    ask = {"midi": b64(data), "state": state, "folder": str(where / folder) if folder else str(where), "name": name,
           "incremental": False, "source": None}
    status, said, _ = call(base, "/api/save", ask)
    assert status == 400
    expected = say(key, "ko", characters="/") if key == "save.characters" else say(key)
    assert said["error"] == expected


def test_a_folder_pasted_with_its_quotes_is_the_folder(served):
    # Explorer's "Copy as path" puts double quotes around the path; one pair around the folder or the name is
    # taken off, not read as part of it.
    base, folder = served
    data = quartet()
    state = rendered_state(base, data)
    for pasted, name in ((f' "{folder}" ', "out.mid"), (str(folder), '"again.mid"')):
        status, said, _ = call(base, "/api/save", {"midi": b64(data), "state": state, "folder": pasted, "name": name,
                                                   "incremental": False, "source": None})
        plain = name.strip('"')
        assert (status, said) == (200, {"path": str(folder / plain), "name": plain, "next": plain})
    assert (folder / "out.mid").is_file() and (folder / "again.mid").is_file()


def test_a_name_that_is_a_folder_cannot_be_written(served):
    base, folder = served
    data = quartet()
    (folder / "o.mid").mkdir()
    state = rendered_state(base, data)
    status, said, _ = call(base, "/api/save", {"midi": b64(data), "state": state, "folder": str(folder), "name": "o.mid",
                                               "incremental": False, "source": None})
    assert status == 400 and said["error"].startswith(say("save.cannot_write", "ko", name="o.mid", why="").split("(")[0])
    assert not (folder / "o.mid.part").exists()


def test_the_soundfont_is_served(served):
    base, _ = served
    status, body, headers = call(base, "/api/soundfont")
    assert status == 200 and headers["Content-Type"] == "application/octet-stream"
    file = WEB.parent / "soundfonts" / "MuseScore_General.sf3"
    assert int(headers["Content-Length"]) == len(body) == file.stat().st_size
    assert body[:4] == b"RIFF"


def test_status_says_whether_there_is_a_soundfont(served, monkeypatch):
    """The page plays with the SoundFont unless there is none: the status tells it so without a
    request that fails."""
    base, tmp_path = served
    assert call(base, "/api/status")[1]["soundfont"] is True
    monkeypatch.setattr(server_module, "SOUNDFONT", tmp_path / "none.sf3")
    assert call(base, "/api/status")[1]["soundfont"] is False
    assert call(base, "/api/soundfont")[0] == 404


# ---------------------------------------------------------------------------------------------
# the work on a file, kept and given back

def keep(base, data, name="q.mid", targets=("vn1", "vc"), page=None, **changes):
    """The state of some work on `data`, sent to be kept on the count the open answers; returns (the
    key, the state as sent)."""
    state = opened_state(base, data, targets)
    state["placement"] = {"1:0": ["t1"], "1:1": ["t1"]}
    state["manual"] = {"1:0": ["t1"]}
    state.update(changes)
    opened = call(base, "/api/open", {"name": name, "midi": b64(data)})[1]
    status, said, _ = call(base, "/api/session", {"key": opened["key"], "name": name, "state": state, "count": opened["kept"],
                                                  "page": page if page is not None else {"mix": {"t:t1": {"mute": True}}}})
    assert (status, said) == (200, {"saved": True, "count": opened["kept"] + 1})
    return opened["key"], state


def kept_file(folder, key, unfit=False):
    return folder / "home" / "sessions" / f"{key}{'.unfit' if unfit else ''}.json"


def test_open_gives_the_key_and_no_session_at_first(served):
    base, _ = served
    status, opened, _ = call(base, "/api/open", {"name": "q.mid", "midi": b64(quartet())})
    assert status == 200 and len(opened["key"]) == 32
    assert opened["session"] is None and opened["sessionLost"] is False and opened["kept"] == 0
    assert opened["sessionNewer"] is False
    assert not (served[1] / "home").exists()  # opening writes nothing


def test_a_save_names_the_count_it_builds_on_and_is_answered_the_next(served):
    base, folder = served
    data = quartet()
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    work = {"key": opened["key"], "name": "q.mid", "state": opened["state"], "page": {}}
    assert call(base, "/api/session", {**work, "count": 0})[:2] == (200, {"saved": True, "count": 1})
    assert json.loads(kept_file(folder, opened["key"]).read_text(encoding="utf-8"))["count"] == 1
    assert call(base, "/api/session", {**work, "count": 1})[:2] == (200, {"saved": True, "count": 2})
    stored = json.loads(kept_file(folder, opened["key"]).read_text(encoding="utf-8"))
    assert stored["count"] == 2 and stored["version"] == 3
    for fresh in (False, True):
        assert call(base, "/api/open", {"name": "q.mid", "midi": b64(data), "fresh": fresh})[1]["kept"] == 2


def test_a_save_on_a_count_that_is_no_longer_what_is_kept_is_refused_and_stores_nothing(served):
    """Two pages opened the piece (count 1); one of them keeps its work (count 2): the other's next
    save, still on 1, would replace that work with what it never saw."""
    base, folder = served
    data = quartet()
    key, _ = keep(base, data)
    first = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert first["kept"] == 1
    call(base, "/api/session", {"key": key, "name": "q.mid", "state": first["session"]["state"], "page": {"mix": {}}, "count": 1})
    before = kept_file(folder, key).read_bytes()
    status, said, _ = call(base, "/api/session", {"key": key, "name": "q.mid", "state": first["state"], "page": {}, "count": 1},
                           headers={"X-Language": "en"})
    assert status == 409 and said["error"] == say("session.elsewhere", "en")
    assert kept_file(folder, key).read_bytes() == before
    assert sorted(path.name for path in kept_file(folder, key).parent.iterdir()) == [f"{key}.json"]


def test_a_stored_file_without_a_count_counts_as_1(served):
    base, folder = served
    data = quartet()
    key = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]["key"]
    kept_file(folder, key).parent.mkdir(parents=True)
    kept_file(folder, key).write_text(json.dumps({"version": 1, "name": "q.mid", "state": {"divisi": 2}, "page": {}}), encoding="utf-8")
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert opened["kept"] == 1 and opened["session"]["state"]["divisi"] == 2
    work = {"key": key, "name": "q.mid", "state": opened["state"], "page": {}}
    assert call(base, "/api/session", {**work, "count": 0})[0] == 409
    assert call(base, "/api/session", {**work, "count": 1})[:2] == (200, {"saved": True, "count": 2})


REFUSED_SAVES = ["session.elsewhere", "session.newer"]


@pytest.mark.parametrize("key", REFUSED_SAVES)
def test_the_sentence_of_a_refused_save_speaks_of_the_piece_never_of_this_file(key):
    for language, piece, never in (("ko", "이 곡", "이 파일"), ("en", "this piece", "this file"), ("ja", "この曲", "このファイル")):
        said = say(key, language)
        assert piece in said and never not in said and "MIDI" not in said, f"{language}: {said}"


@pytest.mark.parametrize("count", [-1, 1.5, "1", None, True, [1]])
def test_a_count_that_is_no_whole_number_of_0_or_more_is_refused(served, count):
    base, folder = served
    ask = {"key": "c" * 32, "name": "q.mid", "state": {}, "page": {}, "count": count}
    status, said, _ = call(base, "/api/session", ask, headers={"X-Language": "en"})
    assert status == 400 and said["error"] == say("request.bad", "en")
    assert not (folder / "home").exists()


def test_two_saves_on_the_same_count_at_once_one_is_kept_and_one_refused(served, monkeypatch):
    base, folder = served
    data = quartet()
    key, _ = keep(base, data)
    real, meet = server_module.userdata.load_session, threading.Barrier(2)

    def slow(key):  # (each reads what is kept, then waits a little before it compares)
        found = real(key)
        time.sleep(0.1)
        return found

    monkeypatch.setattr(server_module.userdata, "load_session", slow)
    answers = []

    def save(who):
        meet.wait()
        answers.append((who, call(base, "/api/session", {"key": key, "name": who, "state": {}, "page": {}, "count": 1})))

    threads = [threading.Thread(target=save, args=(who,)) for who in ("a.mid", "b.mid")]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    statuses = sorted(answer[1][0] for answer in answers)
    assert statuses == [200, 409]
    kept_by = next(who for who, answer in answers if answer[0] == 200)
    stored = json.loads(kept_file(folder, key).read_text(encoding="utf-8"))
    assert stored["name"] == kept_by and stored["count"] == 2


def test_a_session_posted_is_given_back_when_the_file_opens_again_on_any_server(served):
    base, _ = served
    data = quartet()
    key, state = keep(base, data)
    other = serve()
    try:
        status, opened, _ = call(f"http://127.0.0.1:{other.server_address[1]}", "/api/open", {"name": "again.mid", "midi": b64(data)})
    finally:
        stop(other)
    assert status == 200 and opened["key"] == key and opened["sessionLost"] is False
    session = opened["session"]
    assert session["state"] == state_to_json(state_from_json(state, parse_midi(data)))
    assert session["state"]["manual"] == {"1:0": ["t1"]} and len(session["state"]["targets"]) == 2
    assert session["page"] == {"mix": {"t:t1": {"mute": True}}}
    assert set(session["aside"]) == {"1", "2", "3", "4"}
    assert opened["state"]["targets"] == []
    stored = json.loads((served[1] / "home" / "sessions" / f"{key}.json").read_text(encoding="utf-8"))
    assert stored["version"] == 3 and stored["name"] == "q.mid"


def test_the_result_file_opens_with_the_session_of_its_original(served):
    base, folder = served
    data = quartet()
    key, state = keep(base, data)
    state = rendered_state(base, data)
    call(base, "/api/session", {"key": key, "name": "q.mid", "state": state, "page": {}, "count": 1})
    saved = call(base, "/api/save", {"midi": b64(data), "state": state, "folder": str(folder), "name": "out.mid",
                                     "incremental": False, "source": None})[1]
    status, opened, _ = call(base, "/api/open", {"path": saved["path"]})
    assert status == 200 and opened["key"] == key
    session = opened["session"]
    assert [t["id"] for t in session["state"]["targets"]] == [t["id"] for t in state["targets"]]
    assert session["state"]["placement"] == state["placement"]
    made = [id for id, source in session["state"]["sources"].items() if id not in state["sources"]]
    assert len(made) == 4 and all(session["state"]["sources"][id]["removed"] for id in made)


def test_fresh_opens_without_the_session(served):
    base, folder = served
    data = quartet()
    key, _ = keep(base, data)
    path = folder / "q.mid"
    path.write_bytes(data)
    status, opened, _ = call(base, "/api/open", {"path": str(path), "fresh": True})
    assert status == 200 and opened["key"] == key and opened["session"] is None and opened["sessionLost"] is False
    assert call(base, "/api/open", {"path": str(path)})[1]["session"] is not None


def stored_file(base, folder, data, text):
    """A file put where the work on `data` is kept, as `text` (or that as JSON): its key."""
    key = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]["key"]
    where = folder / "home" / "sessions"
    where.mkdir(parents=True, exist_ok=True)
    (where / f"{key}.json").write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
    return key


@pytest.mark.parametrize("stored, lost", [
    ({"version": 1, "state": {"manual": {"1:0": ["nothing"]}}, "page": {}}, True),
    ({"version": 1, "state": {"sources": {"99": {}}}, "page": {}}, True),
    ({"version": 1, "state": [1], "page": {}}, True),
    ("this is not json", True),
    ({"version": 1, "page": {}}, True),
    ({"state": {"divisi": 2}}, False),
], ids=["manual at a target that is not there", "a source that is not there", "a state that is a list", "not JSON",
        "no state", "an older shape without a version"])
def test_a_session_that_does_not_fit_the_file_is_dropped_and_said(served, stored, lost):
    base, folder = served
    data = quartet()
    stored_file(base, folder, data, stored)
    status, opened, _ = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})
    assert status == 200 and opened["sessionLost"] is lost
    if lost:
        assert opened["session"] is None and opened["kept"] == 0
    else:
        assert opened["session"]["state"]["divisi"] == 2 and opened["session"]["page"] == {} and opened["kept"] == 1


# ---------------------------------------------------------------------------------------------
# kept work of another version, and kept work that does not fit

def test_the_version_written_is_the_programs_own(served):
    base, folder = served
    key, _ = keep(base, quartet())
    # 3: the page's part holds the clefs of the targets (work kept by 2 has none)
    assert server_module.userdata.SESSION_VERSION == 3
    assert json.loads(kept_file(folder, key).read_text(encoding="utf-8"))["version"] == 3


def test_work_kept_by_version_1_is_taken_up_as_it_is_and_not_written_by_being_opened(served):
    base, folder = served
    data = quartet()
    page = {"mix": {"t:t1": {"mute": True}}, "rendered": {"key": "k", "overflow": None}}
    key = stored_file(base, folder, data, {"version": 1, "count": 4, "name": "q.mid", "state": {"divisi": 2}, "page": page})
    before = kept_file(folder, key).read_bytes()
    for fresh in (False, True):
        status, opened, _ = call(base, "/api/open", {"name": "q.mid", "midi": b64(data), "fresh": fresh})
        assert status == 200 and opened["sessionNewer"] is False and opened["sessionLost"] is False and opened["kept"] == 4
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert opened["session"]["state"]["divisi"] == 2 and opened["session"]["page"] == page
    assert kept_file(folder, key).read_bytes() == before
    # the next save writes it as version 3, with the engine in the page's part
    work = {"key": key, "name": "q.mid", "state": opened["session"]["state"], "page": {**page, "engine": "model"}, "count": 4}
    assert call(base, "/api/session", work)[:2] == (200, {"saved": True, "count": 5})
    stored = json.loads(kept_file(folder, key).read_text(encoding="utf-8"))
    assert stored["version"] == 3 and stored["page"]["engine"] == "model"


NEWER = {"version": 4, "count": 5, "name": "q.mid", "state": {"divisi": 2, "what": "a field of a later version"}, "page": {"more": 1}}


def test_kept_work_of_a_newer_version_is_not_taken_up_and_no_save_writes_over_it(served):
    base, folder = served
    data = quartet()
    key = stored_file(base, folder, data, NEWER)
    before = kept_file(folder, key).read_bytes()
    for fresh in (False, True):
        status, opened, _ = call(base, "/api/open", {"name": "q.mid", "midi": b64(data), "fresh": fresh})
        assert status == 200 and opened["session"] is None and opened["sessionLost"] is False
        assert opened["sessionNewer"] is True and opened["kept"] == 0
    for count, lost in ((0, False), (5, False), (0, True)):
        ask = {"key": key, "name": "q.mid", "state": opened["state"], "page": {}, "count": count, "lost": lost, "midi": b64(data)}
        status, said, _ = call(base, "/api/session", ask, headers={"X-Language": "en"})
        assert status == 409 and said["error"] == say("session.newer", "en"), (count, lost)
    assert kept_file(folder, key).read_bytes() == before
    assert sorted(path.name for path in kept_file(folder, key).parent.iterdir()) == [f"{key}.json"]


@pytest.mark.parametrize("version", ["none", "4", 3.5, None, True, 1, 1.0, 2, 2.0, 3, 3.0, 0, -3],
                         ids=["no version", "a string", "3.5", "null", "true", "1", "1.0", "2", "2.0", "3", "3.0", "0", "below 0"])
def test_a_stored_file_without_a_version_or_with_one_that_is_no_whole_number_above_3_is_read(served, version):
    base, folder = served
    data = quartet()
    stored = {"count": 3, "state": {"divisi": 2}, "page": {}}
    if version != "none":
        stored["version"] = version
    stored_file(base, folder, data, stored)
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert opened["sessionNewer"] is False and opened["session"]["state"]["divisi"] == 2 and opened["kept"] == 3


def test_a_version_of_4_written_as_4_0_is_newer(served):
    base, folder = served
    data = quartet()
    stored_file(base, folder, data, {**NEWER, "version": 4.0})
    assert call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]["sessionNewer"] is True


UNFIT = [
    {"version": 1, "count": 3, "name": "q.mid", "state": {"manual": {"1:0": ["nothing"]}}, "page": {}},
    {"version": 1, "name": "q.mid", "state": {"sources": {"99": {}}}, "page": {}},
    "this is not json",
]
UNFIT_IDS = ["with a count of its own", "without a count", "not JSON"]


def lost_save(base, key, data, state, count=0, name="q.mid", **more):
    ask = {"key": key, "name": name, "state": state, "page": {}, "count": count, "lost": True, "midi": b64(data), **more}
    return call(base, "/api/session", ask, headers={"X-Language": "en"})


@pytest.mark.parametrize("unfit", UNFIT, ids=UNFIT_IDS)
def test_the_save_that_follows_an_unfit_state_sets_it_aside_and_is_kept_as_1(served, unfit):
    base, folder = served
    data = quartet()
    key = stored_file(base, folder, data, unfit)
    before = kept_file(folder, key).read_bytes()
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert opened["sessionLost"] is True and opened["kept"] == 0
    assert lost_save(base, key, data, opened["state"])[:2] == (200, {"saved": True, "count": 1})
    assert kept_file(folder, key, unfit=True).read_bytes() == before
    stored = json.loads(kept_file(folder, key).read_text(encoding="utf-8"))
    assert stored["count"] == 1 and stored["state"] == opened["state"]
    again = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert again["sessionLost"] is False and again["kept"] == 1


def test_an_older_unfit_file_is_replaced_by_the_newer_one(served):
    base, folder = served
    data = quartet()
    key = stored_file(base, folder, data, UNFIT[0])
    kept_file(folder, key, unfit=True).write_text("set aside earlier", encoding="utf-8")
    before = kept_file(folder, key).read_bytes()
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert lost_save(base, key, data, opened["state"])[0] == 200
    assert kept_file(folder, key, unfit=True).read_bytes() == before


def test_a_save_that_says_lost_when_nothing_is_kept_simply_stores(served):
    base, folder = served
    data = quartet()
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert lost_save(base, opened["key"], data, opened["state"])[:2] == (200, {"saved": True, "count": 1})
    assert sorted(path.name for path in kept_file(folder, opened["key"]).parent.iterdir()) == [f"{opened['key']}.json"]


def test_a_save_that_says_lost_after_another_page_kept_work_that_fits_is_refused(served):
    """Two pages opened the piece while what was kept did not fit; one of them set it aside and kept its
    own work: the other's save, which says lost too, would set that work aside."""
    base, folder = served
    data = quartet()
    key = stored_file(base, folder, data, UNFIT[0])
    unfit = kept_file(folder, key).read_bytes()
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert lost_save(base, key, data, opened["state"], name="first.mid")[0] == 200
    before = kept_file(folder, key).read_bytes()
    status, said, _ = lost_save(base, key, data, opened["state"], name="second.mid")
    assert status == 409 and said["error"] == say("session.elsewhere", "en")
    assert kept_file(folder, key).read_bytes() == before and kept_file(folder, key, unfit=True).read_bytes() == unfit


def test_a_save_that_does_not_say_lost_never_takes_the_place_of_what_does_not_fit(served):
    """On the count the open answered (0), and for a file that is no JSON object on any count: only the
    save that says lost sets what does not fit aside."""
    base, folder = served
    data = quartet()
    for unfit in UNFIT:
        key = stored_file(base, folder, data, unfit)
        before = kept_file(folder, key).read_bytes()
        opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
        for count in (0, 1) if isinstance(unfit, str) else (0,):
            ask = {"key": key, "name": "q.mid", "state": opened["state"], "page": {}, "count": count}
            assert call(base, "/api/session", ask)[0] == 409, (unfit, count)
        assert kept_file(folder, key).read_bytes() == before
        assert not kept_file(folder, key, unfit=True).exists()


@pytest.mark.parametrize("change", [{"midi": None}, {"midi": "not base64!"}, {"midi": b64(piece())}, {"count": 1}],
                         ids=["no piece", "not base64", "another piece", "a count above 0"])
def test_a_save_that_says_lost_without_its_piece_or_on_a_count_is_refused_and_changes_nothing(served, change):
    base, folder = served
    data = quartet()
    key = stored_file(base, folder, data, UNFIT[0])
    before = kept_file(folder, key).read_bytes()
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    ask = {"key": key, "name": "q.mid", "state": opened["state"], "page": {}, "count": 0, "lost": True, "midi": b64(data), **change}
    if ask["midi"] is None:
        del ask["midi"]
    status, said, _ = call(base, "/api/session", ask, headers={"X-Language": "en"})
    assert (status, said["error"]) == ((409, say("session.elsewhere", "en")) if "count" in change else (400, say("request.bad", "en")))
    assert kept_file(folder, key).read_bytes() == before and not kept_file(folder, key, unfit=True).exists()


def test_a_fresh_open_says_what_is_kept_as_any_open(served):
    base, folder = served
    data = quartet()
    stored_file(base, folder, data, UNFIT[0])
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data), "fresh": True})[1]
    assert opened["session"] is None and opened["sessionLost"] is True and opened["kept"] == 0


@pytest.mark.parametrize("change", [
    {"key": "../x"}, {"key": "A" * 32}, {"key": "abc"}, {"key": 5},
    {"state": [1]}, {"state": None}, {"page": []}, {"name": 3}, {"lost": "yes"}, {"lost": None},
], ids=["dots", "capitals", "short", "a number", "state a list", "state none", "page a list", "name a number",
        "lost a string", "lost none"])
def test_session_refuses_what_is_no_session(served, change):
    base, folder = served
    ask = {"key": "c" * 32, "name": "q.mid", "state": {}, "page": {}, "count": 0, **change}
    status, said, _ = call(base, "/api/session", ask, headers={"X-Language": "en"})
    assert status == 400 and said["error"] == say("request.bad", "en")
    assert not (folder / "home").exists()


def test_a_session_that_cannot_be_written_is_said(served):
    base, folder = served
    (folder / "home").write_text("a file where the folder should be", encoding="utf-8")
    status, said, _ = call(base, "/api/session", {"key": "c" * 32, "name": "q.mid", "state": {}, "page": {}, "count": 0}, headers={"X-Language": "en"})
    assert status == 400 and said["error"].startswith(say("session.cannot_write", "en", why="").split("(")[0])


def test_render_and_auto_answer_with_the_notes_that_are_no_music(served):
    base, _ = served
    data = make_midi([{"notes": [(0, 0.1, 12, 80), (1, 0.1, 14, 80), (2, 8, 70, 80), (3, 4, 60, 80)]}])
    state = opened_state(base, data, ("vn1",))
    _, rendered, _ = call(base, "/api/render", {"midi": b64(data), "state": state})
    assert rendered["aside"] == {"1": [0, 1]}
    assert rendered["aside"] == call(base, "/api/aside", {"midi": b64(data), "state": state})[1]["aside"]
    _, arranged, _ = call(base, "/api/auto", {"midi": b64(data), "state": state})
    assert arranged["aside"] == {"1": [0, 1]}


def test_a_refusal_is_answered_whole_though_the_body_sent_was_large(served):
    """A request refused before its body was read could lose its answer: the connection was reset
    with the body still unread."""
    base, _ = served
    body = b'{"x": "' + b"a" * 300_000 + b'"}'
    for _ in range(20):
        status, said, _ = call(base, "/api/aside", raw=body, content_type="text/plain")
        assert status == 400 and said["error"] == say("request.not_json")


def test_a_session_given_back_has_the_notes_that_are_no_music_of_its_own_state(served):
    base, _ = served
    data = make_midi([{"notes": [(0, 0.1, 12, 80), (1, 0.1, 14, 80), (2, 8, 70, 80)]}])
    state = opened_state(base, data, ("vn1",))
    state["sources"]["1"]["sift"] = False
    _, opened, _ = call(base, "/api/open", {"name": "k.mid", "midi": b64(data)})
    assert opened["aside"] == {"1": [0, 1]}
    call(base, "/api/session", {"key": opened["key"], "name": "k.mid", "state": state, "page": {}, "count": 0})
    again = call(base, "/api/open", {"name": "k.mid", "midi": b64(data)})[1]
    assert again["session"]["aside"] == {"1": []} == call(base, "/api/aside", {"midi": b64(data), "state": state})[1]["aside"]


def test_a_session_that_cannot_be_read_just_now_is_not_called_lost(served, monkeypatch):
    base, folder = served
    data = quartet()
    key, _ = keep(base, data)

    def locked(key):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(server_module.userdata, "load_session", locked)
    status, said, _ = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)}, headers={"X-Language": "en"})
    # the sentence names the kept file, whole, so that a person can remove it and open the piece as new
    kept = folder / "home" / "sessions" / f"{key}.json"
    assert status == 400 and said["error"] == say("session.cannot_read", "en", file=str(kept), why="in use")
    status, opened, _ = call(base, "/api/open", {"name": "q.mid", "midi": b64(data), "fresh": True})
    assert status == 200 and opened["session"] is None and opened["sessionLost"] is False


def test_the_sentence_of_a_session_that_cannot_be_read_says_the_way_out():
    """It names the piece and the file its work is kept in with words that are never the same, so
    that nothing in it can be read as telling a person to remove the piece."""
    words = {  # the piece, the file the work is kept in, and what is never said
        "ko": ("이 곡", "이 곡의 작업을 기억해 둔 파일", ("이 파일", "MIDI")),
        "en": ("this piece", "the file the work is kept in", ("this file", "MIDI")),
        "ja": ("この曲", "この曲の作業を保存してあるファイル", ("このファイル", "MIDI")),
    }
    for language, (piece, kept, never) in words.items():
        said = say("session.cannot_read", language, file="C:/u/sessions/k.json", why="in use")
        assert said.endswith("C:/u/sessions/k.json") and "in use" in said, language
        assert piece in said and kept in said, f"{language}: {said}"
        assert not any(word in said for word in never), f"{language}: {said}"
    english = say("session.cannot_read", "en", file="f", why="w")
    assert "again" in english and "remov" in english.lower() and "as new" in english


@pytest.mark.parametrize("path, headers, status, key", [
    ("/api/nothing", {}, 404, "request.unknown"),
    ("/api/aside", {"Origin": "http://evil.example"}, 403, "request.elsewhere"),
    ("/api/aside", {"Host": "evil.example"}, 403, "request.elsewhere"),
], ids=["unknown path", "foreign origin", "foreign host"])
def test_every_refusal_is_answered_whole_though_a_large_body_was_sent(served, path, headers, status, key):
    base, _ = served
    body = b'{"x": "' + b"a" * 300_000 + b'"}'
    for _ in range(10):
        got, said, _ = call(base, path, raw=body, headers=headers)
        assert got == status and said["error"] == say(key)


def test_a_request_with_no_length_is_answered_whole_though_it_sent_a_body(served):
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    body = b'{"x": "' + b"a" * 300_000 + b'"}'
    for _ in range(5):
        with socket.create_connection(("127.0.0.1", port)) as connection:
            connection.sendall(f"POST /api/aside HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n\r\n".encode() + body)
            answer = b""
            while chunk := connection.recv(65536):
                answer += chunk
                if b"\r\n\r\n" in answer and answer.endswith(b"}"):
                    break
        assert answer.startswith(b"HTTP/1.0 400") or answer.startswith(b"HTTP/1.1 400")
        assert json.loads(answer.split(b"\r\n\r\n", 1)[1])["error"] == say("request.no_length")


# --- the connections a client keeps ---------------------------------------------------------------------

def kept(port):
    """A connection of one's own to a server (its reads give up after 3 seconds), and what reads its answers."""
    connection = socket.create_connection(("127.0.0.1", port), timeout=3)
    return connection, connection.makefile("rb")


def answer_on(reader):
    """The next answer read from a connection: (status, its headers by lowercase name, its body read by its
    Content-Length), or None when none comes: the connection ended (closed or reset) or nothing came in 3 s, now or
    before (a reader that once waited in vain refuses to read again)."""
    try:
        line = reader.readline()
        if not line:
            return None
        status, headers = int(line.split()[1]), {}
        while (header := reader.readline()) not in (b"\r\n", b"\n", b""):
            name, _, value = header.decode("latin-1").partition(":")
            headers[name.strip().lower()] = value.strip()
        return status, headers, reader.read(int(headers.get("content-length", "0")))
    except OSError:  # (a reset, a wait in vain, and a reader that refuses after one)
        return None


def ended(connection):
    """Whether the server has closed the connection (end of stream, or a reset) after the answer read last, rather than
    keeping it for more (asked of the socket itself, which, unlike the reader, can still be read after waiting)."""
    try:
        return connection.recv(1) == b""
    except ConnectionError:
        return True
    except TimeoutError:
        return False


def sent(connection, data):
    """Whether the bytes could be sent (a connection the server has closed may refuse them)."""
    try:
        connection.sendall(data)
        return True
    except ConnectionError:
        return False


def test_answer_on_says_nothing_came_after_a_timeout_and_again():
    one, other = socket.socketpair()
    with one, other:
        one.settimeout(0.2)
        reader = one.makefile("rb")
        assert answer_on(reader) is None
        assert answer_on(reader) is None  # (a reader that timed out refuses to read again: OSError)


def test_the_server_keeps_a_connection_for_the_next_request(served):
    # A browser sends its next request over a connection it keeps. A server that closes every connection itself leaves
    # its side of each loopback connection waiting two minutes (TIME_WAIT); a browser that takes its ports at random
    # lands on one now and then, and after a request that sent much, Windows drops that connect without an answer
    # (net::ERR_CONNECTION_TIMED_OUT in the page).
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    host = f"Host: 127.0.0.1:{port}\r\n"
    body = json.dumps({"job": "kept-connection", "pad": "a" * 300_000}).encode()
    requests = [f"GET /api/status HTTP/1.1\r\n{host}\r\n".encode(),
                f"POST /api/stop HTTP/1.1\r\n{host}Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body,
                f"GET /api/progress?job=x HTTP/1.1\r\n{host}\r\n".encode()]
    connection, reader = kept(port)
    with connection:
        answers = [answer_on(reader) if sent(connection, request) else None for request in requests]
    assert [answer and answer[0] for answer in answers] == [200, 200, 200]
    assert json.loads(answers[0][2])["version"] == __version__
    assert json.loads(answers[1][2]) == {"asked": False} and json.loads(answers[2][2]) == {"running": False}


def test_a_refused_request_whose_body_was_not_read_closes_its_connection(served):
    # A refusal throws away at most _DISCARD bytes of the body; what is left of it must never be read as the next
    # request on a kept connection: the answer says the connection closes, and it does.
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    host = f"Host: 127.0.0.1:{port}\r\n"
    left = f"GET /api/status HTTP/1.1\r\n{host}\r\n".encode()  # (the end of the body: no request)
    head = (f"POST /api/nothing HTTP/1.1\r\n{host}Content-Type: application/json\r\n"
            f"Content-Length: {server_module._DISCARD + len(left)}\r\n\r\n").encode()
    connection, reader = kept(port)
    with connection:
        assert sent(connection, head + b"a" * server_module._DISCARD)  # (what the server reads before it answers)
        answer = answer_on(reader)
        closed = ended(connection)
        sent(connection, left)
        after = answer_on(reader)
    assert answer is not None and answer[0] == 404 and json.loads(answer[2])["error"] == say("request.unknown")
    assert (answer[1].get("connection"), closed, after and after[0]) == ("close", True, None)  # (what follows: no answer)


def test_a_refused_request_that_sends_slowly_is_answered_without_waiting_for_all_it_claims(served):
    # A refusal reads and throws away what the request sends before it answers (a connection closed with bytes unread
    # is reset on Windows, and the client can lose the answer), but only for a while: a client that claims a large
    # body and sends it slowly is answered all the same. The old reading waited for the whole MiB (about 40 minutes at
    # this pace). (Each piece goes at its own time by the clock, half a period after a whole one, rather than after a
    # wait, whose overruns add up: a piece that came just as the server stops reading and closes could reset the
    # connection before the answer is read.)
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    connection, reader = kept(port)
    with connection:
        assert sent(connection, f"POST /api/aside HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: text/plain\r\n"
                                "Content-Length: 1000000\r\n\r\n".encode())
        began, sends = time.monotonic(), 0
        while sends < 40:
            if select.select([connection], [], [], max(0, began + 0.125 + 0.25 * sends - time.monotonic()))[0]:
                break  # (the answer came)
            if not sent(connection, b"a" * 100):
                break
            sends += 1
        answer = answer_on(reader)
    status = answer and answer[0]
    assert status == 400 and sends < 40
    assert json.loads(answer[2])["error"] == say("request.not_json")


def test_a_get_that_carries_a_body_closes_its_connection(served):
    # The server reads no body of a GET: one that says it carries one has its connection closed after the answer,
    # and nothing of the body is answered as a request.
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    host = f"Host: 127.0.0.1:{port}\r\n"
    body = f"GET /api/progress?job=x HTTP/1.1\r\n{host}\r\n".encode()
    connection, reader = kept(port)
    with connection:
        assert sent(connection, f"GET /api/status HTTP/1.1\r\n{host}Content-Length: {len(body)}\r\n\r\n".encode())
        answer = answer_on(reader)
        closed = ended(connection)
        sent(connection, body)
        after = answer_on(reader)
    assert answer is not None and answer[0] == 200
    assert (answer[1].get("connection"), closed, after and after[0]) == ("close", True, None)  # (what follows: no answer)


@pytest.mark.parametrize("with_length", [False, True], ids=["no length", "a length besides"])
def test_a_body_sent_in_chunks_is_refused_and_its_connection_closed(served, with_length):
    # A body in chunks is not read as chunks: with no length it is refused as a body with no length; with a length
    # besides, those bytes are read and refused for what they are. Either way the connection is closed after the
    # answer, and nothing that follows is answered as a request.
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    host = f"Host: 127.0.0.1:{port}\r\n"
    chunk = b'5\r\n{"a":\r\n'
    length = f"Content-Length: {len(chunk)}\r\n" if with_length else ""
    connection, reader = kept(port)
    with connection:
        assert sent(connection, f"POST /api/aside HTTP/1.1\r\n{host}Content-Type: application/json\r\n"
                                f"Transfer-Encoding: chunked\r\n{length}\r\n".encode() + chunk)
        answer = answer_on(reader)
        closed = ended(connection)
        sent(connection, f"GET /api/status HTTP/1.1\r\n{host}\r\n".encode())
        after = answer_on(reader)
    assert answer is not None and answer[0] == 400
    assert json.loads(answer[2])["error"] == say("request.bad" if with_length else "request.no_length")
    assert (answer[1].get("connection"), closed, after and after[0]) == ("close", True, None)  # (what follows: no answer)


def test_a_request_that_asks_for_the_connection_to_close_has_it_closed(served):
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    connection, reader = kept(port)
    with connection:
        assert sent(connection, f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode())
        answer = answer_on(reader)
        closed = ended(connection)
    assert answer is not None and answer[0] == 200 and answer[1].get("connection") == "close" and closed


def test_a_client_that_waits_to_be_asked_for_its_body_is_asked_at_once(served):
    # curl, for one, sends "Expect: 100-continue" before a large body and waits to be told to go on.
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    body = json.dumps({"job": "expecting", "pad": "a" * 300_000}).encode()
    connection, reader = kept(port)
    with connection:
        assert sent(connection, f"POST /api/stop HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
                                f"Content-Length: {len(body)}\r\nExpect: 100-continue\r\n\r\n".encode())
        asked = answer_on(reader)
        assert asked is not None and asked[0] == 100, "the client is not told to send its body"
        sent(connection, body)
        answer = answer_on(reader)
    assert answer is not None and answer[0] == 200 and json.loads(answer[2]) == {"asked": False}


def until_the_end(connection):
    """All a connection gives until the server closes it, and whether it did (False: it was still open after 3 s)."""
    got = b""
    try:
        while chunk := connection.recv(65536):
            got += chunk
    except ConnectionError:
        pass
    except TimeoutError:
        return got, False
    return got, True


@pytest.mark.parametrize("method", ["HELLO", "HEAD", "OPTIONS", None], ids=["a method of no one", "HEAD", "OPTIONS", "not HTTP at all (TLS)"])
def test_a_request_that_is_not_one_of_the_server_s_is_refused_and_its_connection_closed(served, method):
    # The server answers GET and POST only: any other method is refused (501), its answer says its length and that the
    # connection closes; what is no HTTP at all is answered as it can be, and the connection closed.
    base, _ = served
    port = int(base.rsplit(":", 1)[1])
    request = (f"{method} /api/status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode() if method
               else b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03\r\n\r\n")
    connection, _ = kept(port)
    with connection:
        assert sent(connection, request)
        got, closed = until_the_end(connection)
    assert closed
    if method:
        head = got.split(b"\r\n\r\n", 1)[0].decode("latin-1").lower()
        assert head.split(" ", 2)[1] == "501" and "\r\nconnection: close" in head and "\r\ncontent-length: " in head


def test_a_kept_connection_that_sends_nothing_more_holds_up_no_end_of_the_server():
    # A connection kept open by a client that sends nothing more holds a thread waiting, and nothing else: its
    # threads are daemons, and the server ends at once.
    server = serve()
    port = server.server_address[1]
    connection, reader = kept(port)
    with connection:
        assert sent(connection, f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        assert answer_on(reader)[0] == 200
        # (the end is run aside and waited for: a server held up fails the test rather than hang it; the server looks
        # at its end every half second, so two seconds is a matter of the clock, not of how fast the computer is)
        stopping = threading.Thread(target=stop, args=(server,), daemon=True)
        stopping.start()
        stopping.join(2)
        assert not stopping.is_alive(), "the server did not end within 2 s: a kept connection held it up"
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=3).close()


def test_the_clefs_of_the_page_are_kept_and_given_back_and_version_2_work_has_none(served):
    base, folder = served
    data = quartet()
    old = {"mix": {}, "engine": "rules"}
    key = stored_file(base, folder, data, {"version": 2, "count": 4, "name": "q.mid", "state": {"divisi": 2}, "page": old})
    opened = call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]
    assert opened["sessionNewer"] is False and opened["session"]["page"] == old and "clefs" not in opened["session"]["page"]
    page = {**old, "clefs": {"t3": "auto"}}
    work = {"key": key, "name": "q.mid", "state": opened["session"]["state"], "page": page, "count": 4}
    assert call(base, "/api/session", work)[:2] == (200, {"saved": True, "count": 5})
    assert call(base, "/api/open", {"name": "q.mid", "midi": b64(data)})[1]["session"]["page"] == page


# progress and stop

JOB = "job-12345678"


class Slow:
    """A request that runs on a thread of its own while the test asks the server about it."""

    def __init__(self, base, path, body, release):
        self.answer, self.release = None, release
        self.thread = threading.Thread(target=lambda: setattr(self, "answer", call(base, path, body, headers={"X-Language": "en"})))

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.release.set()  # (a block that fails before it lets the engine go must not wait for it)
        self.thread.join(30)
        assert not self.thread.is_alive()


@pytest.fixture
def running():
    """The server (not only its address) for a test, and the events a slow engine uses; every event is set at the end,
    so that a failing assertion leaves no request hanging."""
    server = serve()
    started, release = threading.Event(), threading.Event()
    try:
        yield server, f"http://127.0.0.1:{server.server_address[1]}", started, release
    finally:
        release.set()
        started.set()
        stop(server)


def waits_for(started, release, real):
    """A `separate` that writes where it is, tells it has begun, waits to be released, then renders."""
    def slow(*args, **kwargs):
        progress.phase("search", 10)
        progress.done(3)
        started.set()
        assert release.wait(30)
        return real(*args, **kwargs)
    return slow


def until_stopped(started, part=None):
    """A `separate` (or `auto_targets`, with the part it is in) that works until a stop is asked."""
    def slow(*args, **kwargs):
        if part is None:
            progress.phase("search", 10)
        else:
            progress.part(part, 1, 4)
        started.set()
        for _ in range(3000):
            progress.check()
            time.sleep(0.01)
        raise AssertionError("no stop came")
    return slow


def a_request(base, with_job=JOB, **more):
    data = quartet()
    state = opened_state(base, data, ("vn1", "vn2", "va", "vc"))
    return {"midi": b64(data), "state": state, **({"job": with_job} if with_job is not None else {}), **more}


def test_a_render_with_a_job_answers_progress_while_it_runs_and_none_after(running, monkeypatch):
    server, base, started, release = running
    request = a_request(base)
    monkeypatch.setattr(server_module, "separate", waits_for(started, release, server_module.separate))
    with Slow(base, "/api/render", request, release) as slow:
        assert started.wait(30)
        status, said, _ = call(base, f"/api/progress?job={JOB}")
        assert (status, said) == (200, {"running": True, "part": "render", "step": 0, "steps": 0, "phase": "search", "done": 3, "total": 10})
        assert set(server.jobs) == {JOB}
        release.set()
    assert slow.answer[0] == 200 and "placement" in slow.answer[1]
    assert call(base, f"/api/progress?job={JOB}")[1] == {"running": False}
    assert call(base, "/api/progress?job=no-such-job-1")[1] == {"running": False}
    assert server.jobs == {}


@pytest.mark.parametrize("query", ["", "?job=", "?other=1", f"?job={JOB}&job=x", "?job=%00%ff", "?job=" + "a" * 5000],
                         ids=["no query", "empty", "another name", "twice", "odd bytes", "long"])
def test_progress_asked_of_nothing_says_nothing_runs(served, query):
    base, _ = served
    assert call(base, "/api/progress" + query)[:2] == (200, {"running": False})


def test_a_stop_ends_the_render_with_stopped_and_leaves_nothing_behind(running, monkeypatch):
    server, base, started, release = running
    request = a_request(base)
    monkeypatch.setattr(server_module, "separate", until_stopped(started))
    with Slow(base, "/api/render", request, release) as slow:
        assert started.wait(30)
        assert call(base, "/api/stop", {"job": JOB})[:2] == (200, {"asked": True})
    assert slow.answer[:2] == (200, {"stopped": True})
    assert server.jobs == {}
    assert call(base, "/api/stop", {"job": JOB})[:2] == (200, {"asked": False})


def test_a_stop_of_a_job_no_one_runs_asks_nothing_and_another_request_runs_to_its_end(running, monkeypatch):
    server, base, started, release = running
    request = a_request(base)
    monkeypatch.setattr(server_module, "separate", waits_for(started, release, server_module.separate))
    with Slow(base, "/api/render", request, release) as slow:
        assert started.wait(30)
        for name in ("no-such-job-1", "", "x"):
            assert call(base, "/api/stop", {"job": name})[:2] == (200, {"asked": False})
        release.set()
    assert slow.answer[0] == 200 and "placement" in slow.answer[1]
    assert server.jobs == {}


@pytest.mark.parametrize("body", [{}, {"job": None}, {"job": 5}, {"job": ["a"]}, {"job": True}])
def test_a_stop_without_a_name_is_a_request_that_cannot_be_handled(served, body):
    base, _ = served
    status, said, _ = call(base, "/api/stop", body, headers={"X-Language": "en"})
    assert (status, said) == (400, {"error": say("request.bad", "en")})


def test_a_fault_or_a_refusal_leaves_no_job_behind(running, monkeypatch):
    server, base, started, release = running

    def broken(*args, **kwargs):
        raise RuntimeError("the engine failed")

    monkeypatch.setattr(server_module, "separate", broken)
    status, said, _ = call(base, "/api/render", a_request(base))
    assert status == 500 and "the engine failed" in said["error"] and server.jobs == {}
    monkeypatch.undo()
    three = three_lines()
    refusing = {"midi": b64(three), "state": opened_state(base, three), "job": JOB, "safe": True}
    status, said, _ = call(base, "/api/auto", refusing)
    assert status == 400 and "error" in said and server.jobs == {}
    status, said, _ = call(base, "/api/render", {**a_request(base), "state": 5})
    assert status == 400 and server.jobs == {}


WRONG_NAMES = ["x", "a" * 7, "a" * 65, "a b" + "c" * 6, "abcdefgh!", "ab/cdefgh", "ünicode-name", "", 5, None, True, ["a"], {"a": 1}]


def test_a_job_name_that_is_wrong_is_refused_before_anything_is_computed(running, monkeypatch):
    server, base, started, release = running

    def computed(*args, **kwargs):
        raise AssertionError("something was computed")

    request = a_request(base)
    for what in ("parse_midi", "state_from_json", "separate", "auto_targets"):
        monkeypatch.setattr(server_module, what, computed)
    for path in ("/api/render", "/api/auto"):
        for name in WRONG_NAMES:
            status, said, _ = call(base, path, {**request, "job": name}, headers={"X-Language": "en"})
            assert (status, said) == (400, {"error": say("request.bad", "en")}), f"{path} with the job {name!r}"
            assert server.jobs == {}, f"{path} with the job {name!r}"


def test_a_job_name_that_a_running_request_holds_is_refused_and_the_first_request_goes_on(running, monkeypatch):
    server, base, started, release = running
    request = a_request(base)
    real = server_module.separate
    monkeypatch.setattr(server_module, "separate", waits_for(started, release, real))
    with Slow(base, "/api/render", request, release) as slow:
        assert started.wait(30)
        calls = []
        monkeypatch.setattr(server_module, "parse_midi", lambda *a: calls.append(a))
        status, said, _ = call(base, "/api/auto", request, headers={"X-Language": "en"})
        assert (status, said) == (400, {"error": say("request.bad", "en")}) and calls == []
        assert set(server.jobs) == {JOB}
        monkeypatch.undo()
        release.set()
    assert slow.answer[0] == 200 and server.jobs == {}
    # (and the name is free again)
    assert call(base, "/api/render", request)[0] == 200


def test_requests_without_a_job_are_as_before(running, monkeypatch):
    server, base, started, release = running
    request = a_request(base, with_job=None)
    seen = []
    real = server_module.separate

    def watched(*args, **kwargs):
        seen.append(dict(server.jobs))
        progress.phase("search", 10)  # (nobody watches: nothing is written, nothing is asked)
        return real(*args, **kwargs)

    monkeypatch.setattr(server_module, "separate", watched)
    for path in ("/api/render", "/api/auto"):
        status, said, _ = call(base, path, request)
        assert status == 200 and "placement" in said and server.jobs == {}
    assert seen == [{}, {}]


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Origin": "http://evil.example"}, {"Sec-Fetch-Site": "cross-site"}],
                         ids=["another host", "another origin", "another site"])
def test_the_new_routes_refuse_requests_from_elsewhere(running, monkeypatch, headers):
    server, base, started, release = running
    request = a_request(base)
    monkeypatch.setattr(server_module, "separate", waits_for(started, release, server_module.separate))
    with Slow(base, "/api/render", request, release) as slow:
        assert started.wait(30)
        status, said, _ = call(base, f"/api/progress?job={JOB}", headers={"X-Language": "en", **headers})
        assert (status, said) == (403, {"error": say("request.elsewhere", "en")})
        status, said, _ = call(base, "/api/stop", {"job": JOB}, headers={"X-Language": "en", **headers})
        assert (status, said) == (403, {"error": say("request.elsewhere", "en")})
        assert set(server.jobs) == {JOB}
        release.set()
    assert slow.answer[0] == 200  # (it was not stopped)


def test_a_stop_takes_json_only(running, monkeypatch):
    server, base, started, release = running
    monkeypatch.setattr(server_module, "separate", waits_for(started, release, server_module.separate))
    with Slow(base, "/api/render", a_request(base), release) as slow:
        assert started.wait(30)
        status, _, _ = call(base, "/api/stop", raw=json.dumps({"job": JOB}).encode(), content_type="text/plain")
        assert status == 400
        release.set()
    assert slow.answer[0] == 200


def test_auto_arrange_answers_stopped_too_and_its_last_render_is_part_render(running, monkeypatch):
    server, base, started, release = running
    request = a_request(base)
    real_targets, real = server_module.auto_targets, server_module.separate

    def chosen(*args, **kwargs):
        progress.part("choice", 1, 4)
        return real_targets(*args, **kwargs)

    monkeypatch.setattr(server_module, "auto_targets", chosen)
    monkeypatch.setattr(server_module, "separate", waits_for(started, release, real))
    with Slow(base, "/api/auto", request, release) as slow:
        assert started.wait(30)
        said = call(base, f"/api/progress?job={JOB}")[1]
        assert said["running"] is True and said["part"] == "render" and said["step"] == 0 and said["phase"] == "search"
        release.set()
    assert slow.answer[0] == 200 and "placement" in slow.answer[1] and server.jobs == {}

    started.clear()
    monkeypatch.setattr(server_module, "auto_targets", until_stopped(started, "choice"))
    with Slow(base, "/api/auto", request, release) as slow:
        assert started.wait(30)
        assert call(base, f"/api/progress?job={JOB}")[1]["part"] == "choice"
        assert call(base, "/api/stop", {"job": JOB})[1] == {"asked": True}
    assert slow.answer[:2] == (200, {"stopped": True}) and server.jobs == {}


def test_a_stop_ends_that_job_only_and_another_runs_to_its_end(running, monkeypatch):
    server, base, started, release = running
    first, second = a_request(base), a_request(base, with_job="other-job-1234")
    real, begun = server_module.separate, threading.Semaphore(0)

    def either_stoppable(*args, **kwargs):
        progress.phase("search", 10)
        begun.release()
        while not release.is_set():
            progress.check()
            time.sleep(0.01)
        return real(*args, **kwargs)

    monkeypatch.setattr(server_module, "separate", either_stoppable)
    with Slow(base, "/api/render", first, release) as stopped, Slow(base, "/api/render", second, release) as goes_on:
        assert begun.acquire(timeout=30) and begun.acquire(timeout=30)
        assert set(server.jobs) == {JOB, "other-job-1234"}
        assert call(base, "/api/stop", {"job": JOB})[:2] == (200, {"asked": True})
        stopped.thread.join(30)
        assert stopped.answer[:2] == (200, {"stopped": True})
        assert set(server.jobs) == {"other-job-1234"}
        release.set()
    assert goes_on.answer[0] == 200 and "placement" in goes_on.answer[1]
    assert server.jobs == {}


# the end kill.bat asks for

def test_a_quit_from_here_is_answered_and_then_the_server_ends():
    # (asked as kill.bat's curl asks it, on a connection the request does not close: the answer says it closes; urllib
    # would say `Connection: close` itself, and the server only echo it)
    server = make_server(free_port())
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
    try:
        connection.request("POST", "/api/quit", body=b"{}", headers={"Content-Type": "application/json"})
        answer = connection.getresponse()
        status, said, closes = answer.status, json.loads(answer.read()), answer.getheader("Connection")
        assert (status, said, closes) == (200, {"ending": True}, "close")
        serving.join(10)  # (a wait that only ends a test that would otherwise hang)
        assert not serving.is_alive()
    finally:
        connection.close()
        stop(server)


@pytest.mark.parametrize("headers, raw, content_type, status", [
    ({"Host": "evil.example"}, None, "application/json", 403),
    ({"Origin": "http://example.com"}, None, "application/json", 403),
    ({"Sec-Fetch-Site": "cross-site"}, None, "application/json", 403),
    ({}, b"{}", "text/plain", 400),
], ids=["another host", "another origin", "another site", "not json"])
def test_a_quit_from_elsewhere_or_not_json_is_refused_and_the_server_goes_on(running, headers, raw, content_type, status):
    server, base, _, _ = running
    assert call(base, "/api/quit", {} if raw is None else None, headers=headers, raw=raw, content_type=content_type)[0] == status
    assert server.quitting is False  # (checked first: a server that ended would leave the next call waiting)
    assert call(base, "/api/status")[0] == 200


def test_a_quit_while_a_render_runs_ends_the_server_all_the_same(running, monkeypatch):
    # a render held inside the engine (waits_for), then a quit on another connection: answered, and the loop ends
    server, base, started, release = running
    request = a_request(base)
    monkeypatch.setattr(server_module, "separate", waits_for(started, release, server_module.separate))
    ended, real_shutdown = threading.Event(), server.shutdown

    def shutdown():  # (returns once serve_forever has returned)
        real_shutdown()
        ended.set()

    monkeypatch.setattr(server, "shutdown", shutdown)
    with Slow(base, "/api/render", request, release):
        assert started.wait(30)
        assert call(base, "/api/quit", {})[:2] == (200, {"ending": True})
        assert ended.wait(10)  # (a wait that only ends a test that would otherwise hang)
        assert set(server.jobs) == {JOB}  # (the render was still held when the loop ended: it does not hold up the end)
        release.set()


def leaving(server, leaver_port):
    """What the server's window would show of the connections it ends, and when the one from `leaver_port` is over
    (failures: what handle_error was given, which it prints as a traceback; ended: set when that connection is shut,
    whatever way its requests ended). The leaver's port is known before anything is patched in: a request that closes
    late has something to compare with."""
    failures, ended = [], threading.Event()
    real_handle_error, real_shutdown = server.handle_error, server.shutdown_request
    server.handle_error = lambda *args: (failures.append(repr(sys.exc_info()[1])), real_handle_error(*args))  # what stderr gets
    real_get, peers = server.get_request, {}

    def getting():  # (a reset connection can no longer be asked who it is: it is noted when it comes)
        connection, address = real_get()
        peers[connection] = address[1]
        return connection, address

    def shutting(connection):  # (only the leaver's connection ends the wait: earlier requests may still be closing)
        real_shutdown(connection)
        if peers.get(connection) == leaver_port:
            ended.set()

    server.get_request, server.shutdown_request = getting, shutting
    return failures, ended


def test_a_page_that_leaves_during_a_render_leaves_no_traceback(running, monkeypatch):
    server, base, started, release = running
    request = a_request(base)
    monkeypatch.setattr(server_module, "separate", waits_for(started, release, server_module.separate))
    leaver = socket.socket()
    leaver.bind(("127.0.0.1", 0))
    failures, ended = leaving(server, leaver.getsockname()[1])
    body = json.dumps(request).encode()
    port = server.server_address[1]
    try:
        leaver.connect(("127.0.0.1", port))
        leaver.sendall(b"POST /api/render HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n"
                       b"Content-Length: %d\r\n\r\n" % (port, len(body)) + body)
        assert started.wait(30)
        leaver.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # the close is a reset
    finally:
        leaver.close()
        release.set()
    assert ended.wait(30)  # the request is over, whatever way it ended
    assert failures == [] and server.jobs == {}
    status, said, _ = call(base, "/api/status")
    assert status == 200 and "version" in said


def test_a_page_that_leaves_while_the_soundfont_is_sent_leaves_no_traceback(running):
    # The SoundFont is the answer a page most often leaves midway: about 40 MB, and a page read again while it loads
    # cuts it. The server ends that connection quietly where it writes the font, and answers the next client.
    server, base, _, _ = running
    leaver = socket.socket()
    leaver.bind(("127.0.0.1", 0))
    leaver.settimeout(30)  # (a server that sends nothing fails the test rather than hang it)
    failures, ended = leaving(server, leaver.getsockname()[1])
    port = server.server_address[1]
    try:
        leaver.connect(("127.0.0.1", port))
        with leaver.makefile("rb") as reader:  # (closed first: a socket with a reader open is not closed by its close)
            assert sent(leaver, f"GET /api/soundfont HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            assert reader.readline().split()[1] == b"200"
            assert len(reader.read(65536)) == 65536  # (the rest of the head and the font's first bytes: most is unsent)
        leaver.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # the close is a reset
    finally:
        leaver.close()
    assert ended.wait(30) and failures == []
    assert call(base, "/api/status")[0] == 200


def test_a_kept_connection_reset_while_it_waits_leaves_no_traceback(running):
    # A browser closes a connection it kept idle as it likes, now and then with a reset: the server, waiting there for
    # the connection's next request, ends it quietly, as it does one that a page leaves while its answer is written.
    server, base, _, _ = running
    leaver = socket.socket()
    leaver.bind(("127.0.0.1", 0))
    failures, ended = leaving(server, leaver.getsockname()[1])
    port = server.server_address[1]
    try:
        leaver.connect(("127.0.0.1", port))
        with leaver.makefile("rb") as reader:  # (closed first: a socket with a reader open is not closed by its close)
            assert sent(leaver, f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            assert answer_on(reader)[0] == 200
        leaver.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # the close is a reset
    finally:
        leaver.close()
    assert ended.wait(30) and failures == []
    assert call(base, "/api/status")[0] == 200


class Torn:
    """A connection's reader or writer as the server holds it, failing as a system may fail a connection whose other
    side is going: its writes from the `after`-th on (counted from 0), and the wait for a request (peek) at once, with
    the error given. Everything else is the real one's."""

    def __init__(self, real, error, after=0):
        self.real, self.error, self.left = real, error, after

    def write(self, data):
        if self.left <= 0:
            raise self.error
        self.left -= 1
        return self.real.write(data)

    def peek(self, *args):
        raise self.error

    def __getattr__(self, name):
        return getattr(self.real, name)


@pytest.mark.parametrize("number, quiet", [(errno.EPROTOTYPE, True), (errno.ENOSPC, False)],
                         ids=["EPROTOTYPE", "ENOSPC"])
@pytest.mark.parametrize("where", ["an answer", "the SoundFont", "the wait"])
def test_a_connection_whose_other_side_went_ends_quietly_by_any_name_the_system_gives_it(running, monkeypatch, where,
                                                                                       number, quiet):
    # On macOS a write to a connection whose other side is going can fail with EPROTOTYPE, which is no
    # ConnectionError: where an answer is written and where the next request is awaited, the server ends such a
    # connection quietly too. Any other error there (a full disk, say) is a fault: it reaches the server's error
    # handler, which prints it, as before.
    server, base, _, _ = running
    leaver = socket.socket()
    leaver.bind(("127.0.0.1", 0))
    leaver.settimeout(30)  # (a server that never ends the connection fails the test rather than hang it)
    leaver_port = leaver.getsockname()[1]
    failures, ended = leaving(server, leaver_port)
    error = OSError(number, "made up by the test")
    real_setup = server_module._Handler.setup

    def setup(handler):  # (the leaver's connection only: the requests after it are served as ever)
        real_setup(handler)
        if handler.client_address[1] == leaver_port:
            if where == "the wait":
                handler.rfile = Torn(handler.rfile, error)
            else:  # (the head of the answer is written; what follows it fails)
                handler.wfile = Torn(handler.wfile, error, after=1)

    monkeypatch.setattr(server_module._Handler, "setup", setup)
    port = server.server_address[1]
    path = {"an answer": "/api/status", "the SoundFont": "/api/soundfont", "the wait": None}[where]
    try:
        leaver.connect(("127.0.0.1", port))
        if path is not None:
            assert sent(leaver, f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        assert ended.wait(30)
    finally:
        leaver.close()
    assert failures == ([] if quiet else [repr(error)])
    assert call(base, "/api/status")[0] == 200


class Unread:
    """A connection's reader as the server holds it, failing while a request is read: its `line`-th readline (counted
    from 0: the request line, then the headers) raises the error given. The wait for a request (peek) and everything
    else are the real one's."""

    def __init__(self, real, error, line):
        self.real, self.error, self.line, self.lines = real, error, line, 0

    def readline(self, *args):
        this, self.lines = self.lines, self.lines + 1
        if this == self.line:
            raise self.error
        return self.real.readline(*args)

    def __getattr__(self, name):
        return getattr(self.real, name)


def a_leaver(server, monkeypatch, fitted):
    """A client's socket bound to a port of its own (its reads give up after 30 s, so that a server that never ends
    the connection fails the test rather than hang it), what the server's window would show of the connections it ends
    (leaving), and the server's handler of that connection only fitted as `fitted` says (the requests after it are
    served as ever)."""
    leaver = socket.socket()
    leaver.bind(("127.0.0.1", 0))
    leaver.settimeout(30)
    leaver_port = leaver.getsockname()[1]
    failures, ended = leaving(server, leaver_port)
    real_setup = server_module._Handler.setup

    def setup(handler):
        real_setup(handler)
        if handler.client_address[1] == leaver_port:
            fitted(handler)

    monkeypatch.setattr(server_module._Handler, "setup", setup)
    return leaver, failures, ended


@pytest.mark.parametrize("line", [0, 1], ids=["the request line", "a header"])
@pytest.mark.parametrize("number, quiet", [(errno.ECONNRESET, True), (errno.ENOSPC, False)], ids=["reset", "ENOSPC"])
def test_a_connection_that_breaks_while_its_request_is_read_ends_quietly(running, monkeypatch, line, number, quiet):
    # The other side may go while the server reads a request's line or its headers (a browser resets a connection as
    # it likes): nothing was asked yet and nobody is left to answer, so the connection ends quietly there too. Any
    # other error there (a full disk, say) is a fault: it reaches the server's error handler, which prints it.
    server, base, _, _ = running
    error = OSError(number, "made up by the test")
    assert isinstance(error, ConnectionResetError) == quiet  # (the system's name for a reset is a ConnectionError)

    def fitted(handler):
        handler.rfile = Unread(handler.rfile, error, line)

    leaver, failures, ended = a_leaver(server, monkeypatch, fitted)
    port = server.server_address[1]
    try:
        leaver.connect(("127.0.0.1", port))
        assert sent(leaver, f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        assert ended.wait(30) and failures == ([] if quiet else [repr(error)])
    finally:
        leaver.close()
    assert call(base, "/api/status")[0] == 200


def test_a_post_whose_answer_fails_after_its_head_went_is_not_answered_twice(running, monkeypatch):
    # An answer whose head went and whose body could not be written for another reason than the other side's going (a
    # full disk, say) is a fault, which the server's error handler prints; it is not answered again, with a 500 whose
    # head would follow the first answer's head on the connection.
    server, base, _, _ = running
    error = OSError(errno.ENOSPC, "made up by the test")

    def fitted(handler):  # (the head of the answer is written; what follows it fails)
        handler.wfile = Torn(handler.wfile, error, after=1)

    leaver, failures, ended = a_leaver(server, monkeypatch, fitted)
    leaver_port, statuses = leaver.getsockname()[1], []
    real_send = server_module._Handler.send_response

    def send_response(handler, code, message=None):  # (the statuses sent on the leaver's connection)
        if handler.client_address[1] == leaver_port:
            statuses.append(code)
        real_send(handler, code, message)

    monkeypatch.setattr(server_module._Handler, "send_response", send_response)
    port = server.server_address[1]
    body = json.dumps({"job": "no-such-job-1"}).encode()
    try:
        leaver.connect(("127.0.0.1", port))
        assert sent(leaver, f"POST /api/stop HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
                            f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        assert ended.wait(30) and statuses == [200] and failures == [repr(error)]
    finally:
        leaver.close()
    assert call(base, "/api/status")[0] == 200


def test_a_fault_of_the_programs_own_that_is_a_connection_error_is_answered(served, monkeypatch):
    # Only a connection that broke is ended without an answer, where the answer is written or the next request
    # awaited: a ConnectionError the program raises while it works is a fault like any other, and is said.
    base, _ = served
    def refused(*args, **kwargs):
        raise ConnectionRefusedError("made up by the test")
    monkeypatch.setattr(server_module, "separate", refused)
    status, said, _ = call(base, "/api/render", a_request(base, with_job=None))
    assert status == 500 and "ConnectionRefusedError: made up by the test" in said["error"]
