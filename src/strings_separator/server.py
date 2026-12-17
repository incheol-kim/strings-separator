"""The server of the page.

It listens on 127.0.0.1 only and keeps nothing in memory between requests: the page holds the MIDI
file's bytes and the state and sends them with every request. (A render or auto-arrange that carries
a `job` is entered in `server.jobs` while it runs, so that it can be asked how far it is and be
stopped; the name is taken out when the request ends, however it ends, and nothing else is held.)
What it keeps on the disk is the work on a file, in the user's folder (POST /api/session). A request that comes from another site
(another Host, another Origin) is refused, since the server can write files.

It answers HTTP/1.1 and keeps a browser's connections for the requests that follow; the browser closes them when it
is done. A server that closes each connection itself leaves its side of every loopback connection waiting two minutes
(TIME_WAIT), and a browser that takes its ports at random now and then lands on one: when the request that left it had
sent much (the file and the state), Windows drops the browser's connect without an answer, and the request fails
(net::ERR_CONNECTION_TIMED_OUT). So every answer says its length. A connection still ends where the standard library
ends it (after its own error answers, when the client says `Connection: close`, after an HTTP/1.0 request, when an
exception leaves a handler); what the server adds is that it closes a kept connection after a request whose body it
did not read in full (refused before it is read, a GET that carries one, one sent in chunks), saying
`Connection: close`: what is left of that body must never be read as the next request.

    GET  /api/status          the version, the ranges, the file the program was started with, whether there is a SoundFont,
                              the largest file the page may send, the engine a piece opens with on the page when
                              none is kept for it (engine: the server's own, the rules when that is the model and
                              it cannot be used) and, when it was started for the model and cannot use it, why
                              (modelProblem: "missing", "broken", "version" or "runtime"; else null), and the
                              engines the page offers, in the order it lists them, each with why it cannot be
                              used or null (engines: [{name, problem}], the rules and the model, then the server's
                              own when it is neither: deal)
    POST /api/open            {path} or {name, midi}, fresh?  -> the document and its first state, the file's key,
                              and the work kept for the file (session; sessionLost when it did not fit;
                              sessionNewer when a newer version of the program wrote it; kept, the count a save
                              builds on)
    POST /api/session         {key, name, state, page, count, lost?, midi?} -> {saved, count}: keeps the work on a
                              file in the user's folder, when `count` is still the count of what is kept (409 when
                              it is not, or a newer version kept it); `lost` (with the file's bytes) after an open
                              that said sessionLost: what did not fit is set aside
    POST /api/aside           {midi, state}                   -> the notes that are no music, for that state
    POST /api/render          {midi, state, engine?}          -> {targets, placement, overflow, engine, modelProblem, aside}:
                              the engine that ran, and why not the model when the request asked for it (by name,
                              or by a server started for it: as the status says it, or "runtime": the model
                              failed while it scored the piece)
    POST /api/auto            {midi, state, engine?, safe?, divisi_to?, tracks_to?}
                                                              -> the same, with the targets chosen first (auto-arrange's
                                                              settings: false, 0, 0 when not sent; 400 and why, when
                                                              safe refuses)
    GET  /api/progress?job=   {running: true, part, step, steps, phase, done, total} while the render or
                              auto-arrange that carries that `job` runs, else {running: false}
    POST /api/stop            {job} -> {asked: true} when a request holds that job (it is asked to stop), else
                              {asked: false}; a `job` that is no string is a request that cannot be handled (400)
    POST /api/save            {midi, state, folder, name, incremental, source} -> {path, name, next}
    GET  /api/soundfont       the SoundFont the page plays with
    GET  /<file>              the page (web/)

`midi` is the file's bytes in base64. A render and auto-arrange run with the engine the request names
(`engine`, a name of separate.ENGINES; any other value is a request that cannot be handled, said before
anything is computed), else with the server's own: the one it was made with (make_server; the command
line's serve --engine), the program's when none was named. On the page the engine is a setting of the
piece, and the server's own is the one a piece opens with when none is kept for it.

A render and auto-arrange may carry `job`, a name of 8 to 64 characters of A-Z, a-z, 0-9, "_" and "-"
that no running request holds (else a request that cannot be handled, said before anything is
computed). While the request runs its progress can be read and a stop asked; a stopped request is
answered 200 {stopped: true}. Without `job` it runs unwatched, as it always did.
"""

import base64
import binascii
import errno
import functools
import json
import os
import re
import shutil
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__, messages, userdata
from .instruments import DEFAULT_RANGES
from .midi_io import UnsupportedMidi, doc_to_json, parse_midi, write_midi
from .naming import BadSaveName, default_name, resolve
from .project import BadState, aside, default_state, playing, state_from_json, state_to_json, target_to_json
from .separate import DEFAULT_ENGINE, ENGINES, auto_targets, model_problem, progress, separate
from .separate.auto import MOST_DIVISI, NoSafeEnsemble
from .separate.report import overflow_to_json

WEB = Path(__file__).resolve().parents[2] / "web"
SOUNDFONT = Path(__file__).resolve().parents[2] / "soundfonts" / "MuseScore_General.sf3"
DEFAULT_PORT = 5959
PORTS = range(5959, 5979)
_LARGEST_REQUEST = 64 * 1024 * 1024
# How much of a refused request's body is read and thrown away before the refusal is answered.
_DISCARD = 1024 * 1024
# The largest file the page may send to be opened (its bytes in base64, with its name, within the
# largest request): the page refuses a larger one before reading it (GET /api/status).
_LARGEST_FILE = (_LARGEST_REQUEST - 64 * 1024) // 4 * 3
_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain; charset=utf-8",
          ".woff2": "font/woff2"}

# What a file of the page is called: letters, digits, dots, dashes and underscores, in folders by "/".
_PAGE_NAME = re.compile(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*")


def page_file(name: str) -> Path | None:
    """The file of the page with that name, or None. A name that is not plainly one of the page's
    (a backslash, a colon, "..", a leading slash) is refused before the disk is asked anything:
    on Windows "\\\\host\\share" would have the server open a network path, and with it offer the
    user's credentials to that host."""
    if not _PAGE_NAME.fullmatch(name) or any(part in (".", "..") for part in name.split("/")):
        return None
    file = WEB / name
    return file if file.is_file() else None


class _Bad(ValueError):
    """A request that cannot be done; the message is for the person at the page, in the page's language."""

    status = 400


class _Refused(_Bad):
    """A save of the work on a piece that would replace what the page did not build on, or what a newer
    version of the program kept (409, so that the page tells it from a save that failed)."""

    status = 409


# The language of the page whose request is being answered: the page says it with every request
# (X-Language); Korean when nothing is said. And the engine the request asks for: the server's own, or
# the one a render or auto-arrange names (_asked). And the server itself (`server`), whose jobs a request
# that carries a `job` enters and a stop reads (_jobbed, _stop). Each connection has a thread of its own,
# and the requests of a kept connection are answered one after another on it, so these hold for one
# request only because _Handler._language sets all three anew at the start of every request: a value
# added here later is set anew there too, or it would pass on to the next request of the connection.
_request = threading.local()

# The engines the page offers, in the order it lists them; a server started with another (deal) offers it after them.
_OFFERED = ("rules", "model")


# What a job is called (the page makes it): 8 to 64 characters of these.
_JOB = re.compile(r"[A-Za-z0-9_-]{8,64}")


def _t(key: str, **values) -> str:
    """A sentence for the person at the page (messages.py), in the page's language."""
    return messages.say(key, getattr(_request, "language", "ko"), **values)


def _engine() -> str:
    """The engine the request asks for (the server's own, unless a render or auto-arrange names another)."""
    return getattr(_request, "engine", DEFAULT_ENGINE)


def _asked(body: dict) -> None:
    """The engine a render or auto-arrange names (`engine`), from now on the one the request asks for; without
    it the server's own. A value that is no name of ENGINES is a request that cannot be handled."""
    if "engine" not in body:
        return
    engine = body["engine"]
    if not isinstance(engine, str) or engine not in ENGINES:
        raise _Bad(_t("request.bad"))
    _request.engine = engine


def _value(problem) -> str | None:
    return None if problem is None else problem.value


def _problem(ran: str | None = None) -> str | None:
    """Why the engine the request asks for does not run, or did not (separate.model_problem): the problem's
    name, or None."""
    return _value(model_problem(_engine(), ran))


def _engines(own: str) -> list[dict]:
    """The engines the page offers ({name, problem}: why it cannot be used, or None), in the order it lists them:
    the rules and the model, then the server's own engine when it is neither."""
    names = _OFFERED if own in _OFFERED else (*_OFFERED, own)
    return [{"name": name, "problem": _value(model_problem(name))} for name in names]


def _midi(body: dict) -> bytes:
    try:
        return base64.b64decode(body["midi"], validate=True)
    except (binascii.Error, TypeError, ValueError) as error:
        raise _Bad(_t("request.bad")) from error


def _document(data: bytes, name: str):
    try:
        return parse_midi(data)
    except UnsupportedMidi as error:
        raise _Bad(_t(f"midi.{error.kind}", name=name)) from error


def _name_said(error: BadSaveName) -> str:
    if error.kind == "characters":
        return _t("save.characters", characters=" ".join(error.characters))
    return _t(f"save.{error.kind}")


def _asides(doc, state) -> dict[str, list[int]]:
    return {id: sorted(places) for id, places in aside(doc, state).items()}


def _taken_up(stored: dict, doc):
    """The state of a stored file as it reads against the piece, or None when it does not fit it."""
    try:
        return state_from_json(stored.get("state"), doc)
    except BadState:
        return None


def _kept(key: str, doc, fresh: bool) -> dict:
    """What an open says of the work kept for the piece: `session`, the work as the page takes it up
    (None when there is none to take up, and for a fresh open, which gives the piece as it first
    opens); `sessionLost`, whether what is kept does not fit the piece (the page's next save says so,
    and it is set aside); `sessionNewer`, whether a newer version of the program wrote it (it is
    neither taken up nor written over); `kept`, the count a save builds on (0 when nothing is kept
    that this version can take up). A fresh open says the same of what is kept as any open."""
    said = {"session": None, "sessionLost": False, "sessionNewer": False, "kept": 0}
    try:
        stored = userdata.load_session(key)
    except OSError as error:  # (not called lost: the file may be whole, and the page would write over it)
        if fresh:  # (a fresh open takes nothing up: it goes on, and a save on 0 is refused while something is kept)
            return said
        raise _Bad(_t("session.cannot_read", file=str(userdata.session_file(key)), why=error.strerror or type(error).__name__)) from error
    if stored is None:
        return {**said, "sessionLost": userdata.has_session(key)}
    if userdata.is_newer(stored):
        return {**said, "sessionNewer": True}
    state = _taken_up(stored, doc)
    if state is None:
        return {**said, "sessionLost": True}
    page = stored.get("page")
    session = None if fresh else {"state": state_to_json(state), "page": page if isinstance(page, dict) else {}, "aside": _asides(doc, state)}
    return {**said, "session": session, "kept": userdata.count_of(stored)}


def _open(body: dict) -> dict:
    if "path" in body:
        path = Path(body["path"])
        try:
            data = path.read_bytes()
        except OSError as error:
            raise _Bad(_t("file.cannot_read", name=path.name, why=error.strerror or type(error).__name__)) from error
        name, folder, source = path.name, str(path.resolve().parent), str(path.resolve())
    else:
        name, data, folder, source = str(body["name"]), _midi(body), None, None
    doc = _document(data, name)
    if not doc.tracks:
        raise _Bad(_t("midi.no_notes", name=name))
    state = default_state(doc)
    key = userdata.session_key(data)
    return {"name": name, "folder": folder, "source": source, "midi": base64.b64encode(data).decode(),
            "doc": doc_to_json(doc), "state": state_to_json(state), "aside": _asides(doc, state),
            "saveName": default_name(name), "key": key, **_kept(key, doc, body.get("fresh") is True)}


def _session(body: dict) -> dict:
    key, name, state, page = body["key"], body["name"], body["state"], body["page"]
    count, lost = userdata.whole_number(body["count"]), body.get("lost", False)
    if not (userdata.is_key(key) and isinstance(name, str) and isinstance(state, dict) and isinstance(page, dict)
            and count is not None and count >= 0 and isinstance(lost, bool)):
        raise _Bad(_t("request.bad"))
    fits = None
    if lost:
        # The save that follows an open which found what was kept unfit for the piece. The piece comes
        # with it, so that what is kept now is judged as the open judged it: another page may have
        # kept work that fits in its place since, and that is not set aside.
        data = _midi(body)
        doc = _document(data, name)
        if userdata.session_key(data) != key:
            raise _Bad(_t("request.bad"))
        fits = lambda stored: _taken_up(stored, doc) is not None  # noqa: E731
    try:
        count = userdata.keep_session(key, {"name": name, "state": state, "page": page}, count, fits)
    except userdata.Refused as refused:
        raise _Refused(_t(f"session.{refused.kind}")) from refused
    except OSError as error:
        raise _Bad(_t("session.cannot_write", why=error.strerror or type(error).__name__)) from error
    return {"saved": True, "count": count}


def _aside(body: dict) -> dict:
    doc = _document(_midi(body), "")
    return {"aside": _asides(doc, state_from_json(body["state"], doc))}


def _separated(doc, state) -> dict:
    found = separate(doc, state, engine=_engine())
    # (the targets as the state writes them, their own settings with them: an answer laid over the
    # page's state leaves them as they were)
    return {"targets": [target_to_json(target) for target in found.targets],
            "placement": {id: list(ids) for id, ids in found.placement.items()},
            "overflow": overflow_to_json(found.overflow), "engine": found.engine,
            "modelProblem": _problem(found.engine), "aside": _asides(doc, state)}


def _jobbed(handler):
    """A handler whose request may carry a `job`: the name is checked and entered in the server's jobs in one step
    (a name that is no name, or that a running request holds, is a request that cannot be handled, before the
    handler computes anything); the handler runs watched, and the name is taken out however it ends. A request
    asked to stop is answered {stopped: true}. Without `job` the handler runs unwatched."""
    @functools.wraps(handler)
    def run(body: dict) -> dict:
        if "job" not in body:
            return handler(body)
        name, server = body["job"], _request.server
        if not (isinstance(name, str) and _JOB.fullmatch(name)):
            raise _Bad(_t("request.bad"))
        watched = progress.Progress()
        with server.jobs_lock:
            if name in server.jobs:
                raise _Bad(_t("request.bad"))
            server.jobs[name] = watched
        try:
            with progress.watching(watched):
                return handler(body)
        except progress.Stopped:
            return {"stopped": True}
        finally:
            with server.jobs_lock:
                del server.jobs[name]
    return run


def _stop(body: dict) -> dict:
    name, server = body.get("job"), _request.server
    if not isinstance(name, str):
        raise _Bad(_t("request.bad"))
    with server.jobs_lock:
        watched = server.jobs.get(name)
    if watched is not None:
        watched.stop()
    return {"asked": watched is not None}


@_jobbed
def _render(body: dict) -> dict:
    _asked(body)
    doc = _document(_midi(body), "")
    return _separated(doc, state_from_json(body["state"], doc))


def _unsafe_said(refused: NoSafeEnsemble) -> str:
    """Why auto-arrange with safe was not done (auto.unsafe): the notes the engine would still send to
    other, by reason, each only when there are such notes; how many of them no instrument may take, when
    there are any; that the steps of the extends stopped at their most, when they did, or else that larger
    numbers in the extends may seat more, when they would let a further step be tried; and the divisi
    that would seat the notes that lack a seat, when it is known."""
    overflow = refused.overflow
    counts = {"short": overflow.short, "out_of_range": overflow.out_of_range, "pinned": overflow.pinned}
    reasons = _t("auto.unsafe.and").join(_t(f"auto.unsafe.{reason}", count=f"{count:,}")
                                         for reason, count in counts.items() if count)
    said = _t("auto.unsafe", reasons=reasons)
    if refused.hopeless:
        said += _t("auto.unsafe.hopeless", count=f"{refused.hopeless:,}")
    if refused.stopped:
        said += _t("auto.unsafe.stopped", count=f"{refused.stopped:,}")
    elif refused.more:
        said += _t("auto.unsafe.extend")
    if overflow.divisi_hint is not None:
        said += _t("auto.unsafe.hint", divisi=overflow.divisi_hint)
    return said


@_jobbed
def _auto(body: dict) -> dict:
    """The targets chosen, with auto-arrange's settings (safe, divisi_to, tracks_to: false, 0, 0 when
    not sent), then rendered, by the engine the request names (else the server's). Settings of another
    kind, or numbers auto_targets does not take, are a request that cannot be handled, said before
    anything is computed; safe that refuses is said, and nothing of the state is answered. A fault inside
    the engine is answered as one inside a render."""
    _asked(body)
    doc = _document(_midi(body), "")
    state = state_from_json(body["state"], doc)
    safe, divisi_to, tracks_to = body.get("safe", False), body.get("divisi_to", 0), body.get("tracks_to", 0)
    if not (isinstance(safe, bool) and _whole(divisi_to) and 0 <= divisi_to <= MOST_DIVISI
            and _whole(tracks_to) and tracks_to >= 0):
        raise _Bad(_t("request.bad"))
    try:
        targets = auto_targets(doc, state, engine=_engine(), safe=safe, divisi_to=divisi_to, tracks_to=tracks_to)
    except NoSafeEnsemble as refused:
        raise _Bad(_unsafe_said(refused)) from refused
    progress.part("render")  # (the choice is made: what runs now is the render of it)
    return _separated(doc, replace(state, targets=targets))


def _whole(value) -> bool:
    """A whole number, not a truth value (JSON's true is no number)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _save(body: dict) -> dict:
    data = _midi(body)
    doc = _document(data, "")
    state = state_from_json(body["state"], doc)
    folder = Path(str(body["folder"]).strip())
    source = Path(body["source"]) if body.get("source") else None
    name = resolve(folder, str(body["name"]), bool(body["incremental"]), source)
    if not str(body["folder"]).strip() or not folder.is_absolute() or not folder.is_dir():
        raise _Bad(_t("save.no_folder"))
    target = folder / name.final
    # A file that was dropped onto the page has no path to compare: its bytes say whether the
    # target is the source itself.
    if source is None and target.is_file() and target.read_bytes() == data:
        raise _Bad(_t("save.source"))
    # What the page shows is what is written: a note that plays and was never placed would be lost.
    if any(id not in state.placement for id, _ in playing(doc, state)):
        raise _Bad(_t("save.unplaced"))
    written = write_midi(data, doc, state)
    # Written beside the target and put in its place whole, so that a save that fails half-way
    # leaves the file that was there.
    part = target.with_name(target.name + ".part")
    try:
        part.write_bytes(written)
        os.replace(part, target)
    except OSError as error:
        part.unlink(missing_ok=True)
        raise _Bad(_t("save.cannot_write", name=name.final, why=error.strerror or type(error).__name__)) from error
    return {"path": str(target), "name": name.final, "next": name.next}


_POST = {"/api/open": _open, "/api/session": _session, "/api/aside": _aside, "/api/render": _render, "/api/auto": _auto, "/api/stop": _stop, "/api/save": _save}


def _downloads() -> str:
    folder = Path.home() / "Downloads"
    return str(folder if folder.is_dir() else Path.home())


def _gone(error: OSError) -> bool:
    """Whether an error met on a connection says that its other side went away: a ConnectionError (reset, aborted,
    broken pipe), or EPROTOTYPE, which macOS gives for a write to a connection whose other side is going, and which is
    no ConnectionError."""
    return isinstance(error, ConnectionError) or error.errno == errno.EPROTOTYPE


class _Handler(BaseHTTPRequestHandler):
    server_version = f"strings-separator/{__version__}"
    sys_version = ""
    # The connection is kept for the next request (the head of the file says why).
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # the terminal is for what the program says, not for every request
        pass

    def handle(self) -> None:
        """The requests of the connection one after another, as the standard library takes them, with one thing more:
        the wait for the next request is a place where the other side may break the connection (a browser resets one
        it kept idle). Nothing was asked there and nobody is left to answer, so the connection ends quietly, not in a
        traceback on the terminal; so it does where an answer is written (_send, _soundfont). The other side's going is
        told by _gone. Anywhere else a ConnectionError is a fault like any other: a POST answers it (500)."""
        self.close_connection = False
        while not self.close_connection:
            try:
                # (waits for the request's first byte and takes nothing: the request reads it; nothing at all is the
                # end of the stream, the other side closed, and the connection ends here: a second read of a closed
                # connection could meet a reset that came in between, and print its traceback)
                if not self.rfile.peek(1):
                    return
            except OSError as error:
                if not _gone(error):
                    raise
                return
            self.handle_one_request()

    def _end_headers(self) -> None:
        """The end of an answer's headers, said after `Connection: close` when the connection closes after it."""
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        try:
            self._end_headers()
            self.wfile.write(body)
        except OSError as error:
            if not _gone(error):
                raise
            # The other side broke the connection (a page left) while its answer was written: nobody is left to read
            # it, so the connection ends here, quietly, and no next request is read from it.
            self.close_connection = True

    def _json(self, status: int, value) -> None:
        try:  # what is sent is JSON: a number that is none (NaN) would leave the page unable to read the answer
            body = json.dumps(value, allow_nan=False)
        except ValueError as error:
            status, body = 500, json.dumps({"error": _t("server.error", why=str(error))})
        self._send(status, body.encode(), "application/json")

    def _soundfont(self) -> None:
        try:
            font = SOUNDFONT.open("rb")
        except OSError:
            return self._json(404, {"error": _t("request.unknown")})
        with font:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(os.fstat(font.fileno()).st_size))
            try:
                self._end_headers()
                shutil.copyfileobj(font, self.wfile)
            except OSError as error:  # (a page that left while the font was sent: as in _send)
                if not _gone(error):
                    raise
                self.close_connection = True

    def _from_here(self) -> bool:
        """Whether the request comes from the page this server serves, not from another site."""
        port = self.server.server_address[1]
        if self.headers.get("Host", "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return False
        # A browser says where a request comes from: one from a page of another site is refused,
        # also a GET (an image address on some site must not make this server do anything).
        return self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")

    def _discard(self) -> None:
        """Reads and throws away what a refused request sent, up to a bound: a connection closed
        with unread bytes is reset on Windows, and the client can lose the answer already written.
        The connection is closed after the answer: what is beyond the bound is no request."""
        self.close_connection = True
        length = self.headers.get("Content-Length", "")
        # (a client that claims more than it sends, or says no length, is not waited for long)
        left = min(int(length), _DISCARD) if length.isdecimal() else _DISCARD
        self.connection.settimeout(1 if length.isdecimal() else 0.2)
        try:
            while left > 0:
                chunk = self.rfile.read(min(left, 65536)) if length.isdecimal() else self.rfile.read1(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
        except OSError:
            pass
        finally:
            self.connection.settimeout(None)

    def _unread_body(self) -> None:
        """A request whose body the server does not read as it was sent (one a GET carries, one sent in chunks) has
        its connection closed after the answer."""
        chunked = self.headers.get("Transfer-Encoding") is not None
        if chunked or (self.command != "POST" and self.headers.get("Content-Length", "0") != "0"):
            self.close_connection = True

    def _language(self) -> None:
        said = self.headers.get("X-Language", "")
        _request.language = said if said in messages.LANGUAGES else "ko"
        _request.engine = self.server.engine
        _request.server = self.server

    def do_GET(self):
        self._language()
        self._unread_body()
        if not self._from_here():
            return self._json(403, {"error": _t("request.elsewhere")})
        path = unquote(self.path.split("?", 1)[0].split("#", 1)[0])
        if path == "/api/progress":
            names = parse_qs(urlsplit(self.path).query).get("job", [])
            with self.server.jobs_lock:
                watched = self.server.jobs.get(names[0]) if len(names) == 1 else None
            return self._json(200, {"running": False} if watched is None else {"running": True, **watched.said()})
        if path == "/api/status":
            opened, problem = self.server.opened, _problem()
            return self._json(200, {
                "version": __version__,
                "ranges": {instrument: list(pair) for instrument, pair in DEFAULT_RANGES.items()},
                "opened": {"name": opened.name, "folder": str(opened.resolve().parent)} if opened else None,
                "path": str(opened.resolve()) if opened else None,
                "downloads": _downloads(),
                "soundfont": SOUNDFONT.is_file(),
                "largestFile": _LARGEST_FILE,
                "engine": "rules" if problem is not None else self.server.engine,
                "modelProblem": problem,
                "engines": _engines(self.server.engine),
            })
        if path == "/api/soundfont":
            return self._soundfont()
        file = page_file(path[1:] or "index.html") if path.startswith("/") else None
        if file is None:
            return self._json(404, {"error": _t("request.unknown")})
        self._send(200, file.read_bytes(), _TYPES.get(file.suffix, "application/octet-stream"))

    def do_POST(self):
        self._language()
        self._unread_body()
        if not self._from_here():
            self._discard()
            return self._json(403, {"error": _t("request.elsewhere")})
        handler = _POST.get(self.path.split("?", 1)[0])
        if handler is None:
            self._discard()
            return self._json(404, {"error": _t("request.unknown")})
        try:
            # Only JSON is taken: a page of another site cannot send that without asking first.
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                self._discard()
                raise _Bad(_t("request.not_json"))
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal():
                self._discard()
                raise _Bad(_t("request.no_length"))
            length = int(length)
            if length > _LARGEST_REQUEST:
                self._discard()
                raise _Bad(_t("request.too_large"))
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise _Bad(_t("request.bad"))
            self._json(200, handler(body))
        except BadSaveName as error:
            self._json(400, {"error": _name_said(error)})
        except BadState as error:
            self._json(400, {"error": _t(f"state.{error.kind}")})
        except _Bad as error:
            self._json(error.status, {"error": str(error)})
        except (ValueError, KeyError, TypeError):  # JSON that is none, a field that is missing
            self._json(400, {"error": _t("request.bad")})
        except Exception as error:  # whatever nobody foresaw is answered too, so that the page can say it
            self._json(500, {"error": _t("server.error", why=f"{type(error).__name__}: {error}")})


class _Server(ThreadingHTTPServer):
    # A thread a connection; a kept connection's thread waits for its next request. Daemons, so that
    # none of them holds up the end of the program (Ctrl+C, kill.bat).
    daemon_threads = True
    # A port that is taken is refused. (With the usual setting a second server on Windows would
    # take the same port and the two would answer by turns.)
    allow_reuse_address = False
    # How many connections may wait to be taken. A page that loads opens several at once for its
    # scripts (six, before it has any to keep); with the usual five, one could be refused while the
    # server was busy for a moment, and a script that does not load leaves the page without its code.
    request_queue_size = 128


def make_server(port: int | None = None, opened: Path | None = None, *, engine: str = DEFAULT_ENGINE
                ) -> ThreadingHTTPServer:
    """The server, not yet serving. `opened` is the file the page opens by itself when it loads; `engine`
    its own (a name of ENGINES; ValueError for another): the one a render or auto-arrange that names none
    runs with, and the one a piece opens with on the page when none is kept for it. Without a port
    the first of PORTS that can be taken is; a port that is given and taken, or PORTS all taken, is an
    OSError."""
    if engine not in ENGINES:
        raise ValueError(f"no engine {engine!r}: {', '.join(ENGINES)}")
    if port is None:
        for candidate in PORTS:
            try:
                server = _Server(("127.0.0.1", candidate), _Handler)
            except OSError:
                continue
            break
        else:
            raise OSError(f"no port from {PORTS[0]} to {PORTS[-1]} is free")
    else:
        server = _Server(("127.0.0.1", port), _Handler)
    server.opened = opened
    server.engine = engine
    server.jobs, server.jobs_lock = {}, threading.Lock()  # (the requests that carry a job, while they run)
    return server
