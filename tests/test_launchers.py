"""The scripts a person starts the program with: run (the program) and kill (its running servers).

They are run here as a person runs them: the .bat files through cmd on Windows, the .sh files
through sh elsewhere.

These tests always give kill the ports to look at. Without a port it looks at every listener of
this computer, and would end a real server somebody is working with.
"""

import contextlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

import strings_separator

ROOT = Path(__file__).resolve().parents[1]
STUB = Path(__file__).with_name("stub_server.py")
WINDOWS = sys.platform == "win32"

OURS = "strings-separator/0.0.0"
THEIRS = "string-emotizer/0.0.4"  # the emotizer's server: never to be ended by our kill


def launcher(name: str, *words: str, cwd: Path, env: dict[str, str] | None = None,
             root: Path = ROOT) -> subprocess.CompletedProcess[str]:
    """Runs run or kill (of the project in `root`) with the words after it, from the folder `cwd`."""
    if WINDOWS:
        # one string, so that cmd gets exactly: cmd /d /s /c ""<script>" <words>" (a & in the path stays inside quotes)
        script = root / f"{name}.bat"
        rest = f" {subprocess.list2cmdline(words)}" if words else ""
        command = f'cmd /d /s /c ""{script}"{rest}"'
    else:
        command = ["sh", str(root / f"{name}.sh"), *words]
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,  # a `pause` in a .bat does not wait
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )


def start_launcher(name: str, *words: str, cwd: Path, root: Path = ROOT, output: Path | None = None) -> subprocess.Popen[str]:
    """Like launcher, but does not wait: the process is returned running (the caller ends it). What it says (stdout
    and stderr) goes into the file `output` when one is given, else nowhere."""
    if WINDOWS:
        script = root / f"{name}.bat"
        rest = f" {subprocess.list2cmdline(words)}" if words else ""
        command = f'cmd /d /s /c ""{script}"{rest}"'
    else:
        command = ["sh", str(root / f"{name}.sh"), *words]
    if output is None:
        return subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with output.open("wb") as said:  # (the process holds its own handle of the file)
        return subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT)


def pause_prompt() -> str:
    """What cmd's `pause` says, in this computer's language: run.bat says it when the program it ran failed, and its
    window then stays open until a key is pressed (here, with no input, it goes on at once)."""
    said = subprocess.run("cmd /d /c pause", stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                          errors="replace", timeout=60)
    prompt = said.stdout.strip()
    assert prompt, said
    return prompt


def env_without_uv() -> dict[str, str]:
    """An environment in which the system's own commands are found and uv is not."""
    if WINDOWS:
        system_root = os.environ["SystemRoot"]
        return {
            "SystemRoot": system_root,
            "ComSpec": os.environ["ComSpec"],
            "PATHEXT": os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD"),
            "PATH": rf"{system_root}\System32",
        }
    return {"PATH": "/usr/bin:/bin"}


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def stub():
    """start(server name) -> (process, port): a stand-in server that names itself as told."""
    started: list[subprocess.Popen[str]] = []

    def start(server_name: str, *more: str) -> tuple[subprocess.Popen[str], int]:
        process = subprocess.Popen(
            [sys.executable, str(STUB), server_name, *more], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        started.append(process)
        first_line: list[str] = []
        reader = threading.Thread(target=lambda: first_line.append(process.stdout.readline()), daemon=True)
        reader.start()
        reader.join(10)
        if not first_line:
            process.kill()  # also ends the read
            reader.join(10)
            pytest.fail("the stand-in server did not tell its port within 10 seconds")
        return process, int(first_line[0])

    yield start
    for process in started:
        with contextlib.suppress(OSError):
            process.stdin.close()  # the stand-in ends when its input closes
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()


def posix_sh() -> str | None:
    """A POSIX shell to run a .sh file with: on Windows, the one Git brings, when it is there."""
    found = shutil.which("sh")
    if found is None and WINDOWS:
        beside_git = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "usr" / "bin" / "sh.exe"
        found = str(beside_git) if beside_git.exists() else None
    return found


def alive(pid: int) -> bool:
    if WINDOWS:
        listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace")
        return str(pid) in listed.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def end(pid: int) -> None:
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


def test_run_tells_the_version_from_another_folder(tmp_path):
    done = launcher("run", "--version", cwd=tmp_path)
    assert done.returncode == 0
    assert done.stdout.strip() == f"strings-separator {strings_separator.__version__}"


@pytest.mark.skipif(not WINDOWS, reason="a .bat file")
def test_run_from_a_folder_with_an_ampersand_in_its_name(tmp_path):
    project = tmp_path / "a&b"
    project.mkdir()
    for name in ("run.bat", "pyproject.toml", "uv.lock", ".python-version"):
        shutil.copy2(ROOT / name, project / name)
    shutil.copytree(ROOT / "src", project / "src", ignore=shutil.ignore_patterns("__pycache__"))
    done = launcher("run", "--version", cwd=tmp_path, root=project)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == f"strings-separator {strings_separator.__version__}"


def test_run_says_how_to_install_uv_when_it_is_missing(tmp_path):
    env = env_without_uv()
    if shutil.which("uv", path=env["PATH"]):
        pytest.skip("uv sits among the system's own commands here: it cannot be hidden")
    done = launcher("run", "--version", cwd=tmp_path, env=env)
    assert done.returncode == 1
    assert "uv was not found" in done.stdout
    assert "https://docs.astral.sh/uv/" in done.stdout


def test_kill_list_names_our_server_and_ends_nothing(stub, tmp_path):
    ours, our_port = stub(OURS)
    theirs, their_port = stub(THEIRS)
    done = launcher("kill", "list", str(our_port), str(their_port), cwd=tmp_path)
    assert done.returncode == 0
    assert f"A Strings Separator server is running on port {our_port} " in done.stdout
    assert f"on port {their_port} " not in done.stdout
    assert ours.poll() is None and theirs.poll() is None


def test_kill_ends_our_servers_and_leaves_the_others(stub, tmp_path):
    first, first_port = stub(OURS)
    second, second_port = stub(OURS)
    theirs, their_port = stub(THEIRS)
    done = launcher("kill", str(first_port), str(second_port), str(their_port), cwd=tmp_path)
    assert done.returncode == 0
    assert f"Ended the Strings Separator server on port {first_port} " in done.stdout
    assert f"Ended the Strings Separator server on port {second_port} " in done.stdout
    first.wait(timeout=10)
    second.wait(timeout=10)
    assert theirs.poll() is None
    again = launcher("kill", "list", str(first_port), str(second_port), cwd=tmp_path)
    assert "No Strings Separator server is running on port" in again.stdout


def test_kill_leaves_a_listener_that_never_answers(tmp_path):
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        port = silent.getsockname()[1]
        done = launcher("kill", str(port), cwd=tmp_path)
    assert done.returncode == 0
    assert "No Strings Separator server is running on port" in done.stdout


def test_kill_says_so_when_nothing_listens_on_the_port(tmp_path):
    done = launcher("kill", str(free_port()), cwd=tmp_path)
    assert done.returncode == 0
    assert "No Strings Separator server is running on port" in done.stdout


def test_command_files_keep_the_line_endings_their_shells_need():
    for name in ("run.bat", "kill.bat"):
        data = (ROOT / name).read_bytes()
        assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b""), name
    for name in ("run.sh", "kill.sh"):
        data = (ROOT / name).read_bytes()
        assert data.startswith(b"#!/bin/sh\n") and b"\r" not in data, name


def test_run_gives_back_the_exit_code_of_the_program(tmp_path):
    done = launcher("run", "--no-such-option", cwd=tmp_path)
    assert done.returncode == 2
    if WINDOWS:  # (and the window a double click opened stays, so that what was said can be read)
        assert pause_prompt() in done.stdout


def test_run_passes_a_word_with_parentheses_on(tmp_path):
    # a file dropped on run.bat comes without quotes when its path has no blank: "piece(1).mid"
    done = launcher("run", "(1)", cwd=tmp_path)
    assert "invalid choice: '(1)'" in done.stderr  # the word came to the program as it was written
    assert done.returncode == 2


def test_kill_ends_the_server_and_not_what_the_server_started(stub, tmp_path):
    # a server that opens the browser may be the browser's parent: ending the server must not close it
    server, port = stub(OURS, "child")
    child = int(server.stdout.readline())
    try:
        done = launcher("kill", str(port), cwd=tmp_path)
        assert f"Ended the Strings Separator server on port {port} " in done.stdout
        server.wait(timeout=10)
        assert alive(child)
    finally:
        end(child)


@pytest.mark.skipif(not WINDOWS, reason="kill.bat asks a server to end itself; kill.sh sends it Ctrl+C's signal")
def test_kill_asks_first_and_ends_outright_a_server_that_says_it_ends_and_stays(stub, tmp_path):
    server, port = stub(OURS, "ending")
    began = time.monotonic()
    done = launcher("kill", str(port), cwd=tmp_path)
    waited = time.monotonic() - began
    assert done.returncode == 0
    assert f"Ended the Strings Separator server on port {port} " in done.stdout
    assert server.wait(timeout=10) == 1  # (ended by taskkill /F: it did not end by itself)
    assert server.stdout.readline().strip() == "quit"  # (it was asked first)
    assert waited >= 9  # (it was looked for ten times, a second apart, ping's own second: this is no limit on speed)


@pytest.mark.skipif(not WINDOWS, reason="kill.bat asks a server to end itself; kill.sh sends it Ctrl+C's signal")
def test_kill_ends_nothing_outright_once_the_port_is_no_longer_listened_on_by_that_process(stub, tmp_path):
    # Its process still there after the wait may be another program that Windows gave the number of the server that
    # ended: what is ended outright is only a process that still listens on the port it was found on.
    server, port = stub(OURS, "closing")
    done = launcher("kill", str(port), cwd=tmp_path)
    assert done.returncode == 0
    assert f"Ended the Strings Separator server on port {port} " in done.stdout
    assert server.stdout.readline().strip() == "quit"  # (it was asked first)
    assert server.poll() is None  # (not ended outright)
    server.stdin.close()
    assert server.wait(timeout=10) == 0  # (it ends by itself once its input closes)


def test_kill_finds_the_server_whatever_proxy_is_set(stub, tmp_path):
    ours, port = stub(OURS)
    nowhere = "http://127.0.0.1:9"
    env = {**os.environ, "HTTP_PROXY" if WINDOWS else "http_proxy": nowhere, "ALL_PROXY": nowhere}
    done = launcher("kill", "list", str(port), cwd=tmp_path, env=env)
    assert f"A Strings Separator server is running on port {port} " in done.stdout


def test_kill_with_an_empty_word_among_the_others_still_only_lists(stub, tmp_path):
    # kill.bat "%PORT%" list, with PORT not set: it must not become "end every server"
    ours, port = stub(OURS)
    done = launcher("kill", "", "list", str(port), cwd=tmp_path)
    assert f"A Strings Separator server is running on port {port} " in done.stdout
    assert ours.poll() is None
    launcher("kill", str(port), "", "list", cwd=tmp_path)
    assert ours.poll() is None


def test_kill_sh_goes_by_the_answer_and_never_by_the_command_line():
    # the folder of the project is itself called strings-separator: a command line proves nothing
    assert "ps -p" not in (ROOT / "kill.sh").read_text("utf-8")


def test_kill_sh_without_curl_says_so_and_ends_nothing(tmp_path):
    sh = posix_sh()
    if sh is None:
        pytest.skip("no POSIX shell on this computer")
    beside = str(Path(sh).parent)
    if shutil.which("curl", path=beside):
        pytest.skip("curl sits beside sh here: it cannot be hidden")
    done = subprocess.run([sh, str(ROOT / "kill.sh"), "list", str(free_port())], cwd=tmp_path, env={"PATH": beside},
                          stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    assert done.returncode == 1
    assert "curl was not found" in done.stdout


def test_run_serve_starts_the_page_and_kill_ends_it(tmp_path):
    port = free_port()
    said_by_run = tmp_path / "run.txt"
    process = start_launcher("run", "serve", "--port", str(port), "--no-open", cwd=tmp_path, output=said_by_run)
    try:
        deadline = time.monotonic() + 30
        said = None
        while said is None and time.monotonic() < deadline and process.poll() is None:
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(f"http://127.0.0.1:{port}/api/status", timeout=2) as answer:
                    said = json.loads(answer.read())
                    assert answer.headers["Server"].startswith(f"strings-separator/{strings_separator.__version__}")
            except OSError:
                time.sleep(0.3)
        assert said is not None and said["version"] == strings_separator.__version__
        listed = launcher("kill", "list", str(port), cwd=tmp_path)
        assert f"A Strings Separator server is running on port {port} " in listed.stdout
        ended = launcher("kill", str(port), cwd=tmp_path)
        assert f"Ended the Strings Separator server on port {port} " in ended.stdout
        # the run ends as one that was not refused: the window run.bat started closes by itself
        assert process.wait(timeout=30) == 0  # (run.bat pauses on any other code: the window would stop there)
        run_said = said_by_run.read_text("utf-8", errors="replace")
        assert f"Strings Separator: http://127.0.0.1:{port}/" in run_said
        if WINDOWS:
            assert pause_prompt() not in run_said
    finally:
        if process.poll() is None:
            end(process.pid)
            process.wait()
