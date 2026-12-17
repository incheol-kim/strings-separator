"""The tests' measure of time (helpers.in_time): a test's time limit is a multiple of a small fixed job of the same
kind, its gauge, timed just before the job on the same computer, so that a slower computer fails no test while a job
grown ten times slower still fails. And the gauges run nothing of the program, which would grow slower with it."""

import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

import helpers
from helpers import runtime_marked

# The program's package as it is imported here (found, not imported: a gauge that imports it must still be seen to).
PACKAGE = Path(importlib.util.find_spec("strings_separator").origin).parent


def of_the_program(name: str, package: Path = PACKAGE) -> bool:
    """Whether a code file (a frame's file name) is one of the program's: in the package's own folder (not wherever
    the package's name stands in a path, as in a checkout in a folder of that name)."""
    return Path(name).is_relative_to(package)


@pytest.fixture(autouse=True)
def _no_record(monkeypatch):
    """The tests here time made-up jobs, most on a made-up clock: none of it goes into a record of the times asked for
    (STRINGS_SEPARATOR_TEST_TIMES), which would hold their numbers beside the real tests'. A test of the record names a
    file of its own."""
    monkeypatch.delenv(helpers.TIMES_ENV, raising=False)


def test_a_time_limit_is_a_multiple_of_the_best_of_three_runs_of_its_gauge(monkeypatch):
    clock = iter([0, 0.30, 1, 1.20, 2, 2.10])  # three runs of the gauge: 0.30, 0.20 and 0.10 s (the last the best)
    monkeypatch.setattr(helpers.time, "perf_counter", lambda: next(clock))
    assert helpers.time_limit(lambda: None, 4) == pytest.approx(0.40)


def test_a_job_within_its_limit_gives_what_it_gave(monkeypatch):
    clock = iter([0, 0.1, 1, 1.1, 2, 2.1, 3, 3.35])  # gauge 0.1 s; the job 0.35 s within 4 × 0.1 s
    monkeypatch.setattr(helpers.time, "perf_counter", lambda: next(clock))
    assert helpers.in_time(lambda: 42, gauge=lambda: None, times=4) == 42


def test_a_job_over_its_limit_fails_saying_both_times(monkeypatch):
    clock = iter([0, 0.1, 1, 1.1, 2, 2.1, 3, 3.5])
    monkeypatch.setattr(helpers.time, "perf_counter", lambda: next(clock))
    with pytest.raises(AssertionError) as failed:
        helpers.in_time(lambda: None, gauge=lambda: None, times=4)
    assert "took 0.50 s" in str(failed.value) and "4 × the gauge's 0.100 s (0.40 s)" in str(failed.value)


def test_a_small_job_is_held_to_the_best_of_its_runs(monkeypatch):
    clock = iter([0, 0.1, 1, 1.1, 2, 2.1, 3, 3.9, 4, 4.2, 5, 5.5])  # the job 0.9, 0.2, 0.5 s: 0.2 counts
    monkeypatch.setattr(helpers.time, "perf_counter", lambda: next(clock))
    assert helpers.in_time(lambda: "done", gauge=lambda: None, times=4, runs=3) == "done"


def test_the_gauge_is_timed_before_the_job(monkeypatch):
    clock = iter([0, 0.1, 1, 1.1, 2, 2.1, 3, 3.1])
    monkeypatch.setattr(helpers.time, "perf_counter", lambda: next(clock))
    done = []
    helpers.in_time(lambda: done.append("job"), gauge=lambda: done.append("gauge"), times=4)
    assert done == ["gauge", "gauge", "gauge", "job"]


def test_a_job_ten_times_slower_than_its_gauge_allows_fails():
    with pytest.raises(AssertionError):
        helpers.in_time(lambda: [helpers.python_gauge() for _ in range(10)], gauge=helpers.python_gauge, times=4)


def test_a_file_is_the_programs_only_inside_the_packages_own_folder():
    # A checkout in a folder named as the package holds the gauge's own file and, in its environment, ONNX Runtime's:
    # neither is the program's, though the package's name stands in their paths.
    checkout = Path("/work/strings_separator")
    package = checkout / "src" / "strings_separator"
    assert of_the_program(str(package / "separate" / "rules.py"), package)
    assert not of_the_program(str(checkout / "tests" / "helpers.py"), package)
    runtime = checkout / ".venv" / "Lib" / "site-packages" / "onnxruntime" / "__init__.py"
    assert not of_the_program(str(runtime), package)
    assert of_the_program(str(PACKAGE / "separate" / "decode.py"))  # the package as it is imported here


@pytest.mark.parametrize("gauge", runtime_marked(["python_gauge", "runtime_gauge"], "runtime_gauge"))
def test_a_gauge_runs_nothing_of_the_programs(gauge):
    # Every call the gauge makes is seen, so a call of the program's code always fails here. An import alone is seen
    # only where the module was not imported yet (this file run alone): where it was, the import runs nothing.
    called = []
    sys.setprofile(lambda frame, event, arg: called.append(frame.f_code.co_filename) if event == "call" else None)
    try:
        getattr(helpers, gauge)()
    finally:
        sys.setprofile(None)
    assert [name for name in called if of_the_program(name)] == []


def test_a_record_of_the_times_is_written_when_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("STRINGS_SEPARATOR_TEST_TIMES", str(tmp_path / "times.jsonl"))
    helpers.in_time(lambda: None, gauge=lambda: time.sleep(0.001), times=1000)  # (a gauge that takes some time)
    [line] = (tmp_path / "times.jsonl").read_text(encoding="utf-8").splitlines()
    assert set(json.loads(line)) == {"test", "job", "gauge", "times", "ratio"}
    assert "test_a_record_of_the_times_is_written_when_asked" in json.loads(line)["test"]


def test_a_time_limit_alone_is_recorded_when_asked(tmp_path, monkeypatch):
    # (as the test of a stop takes its limit: so that its multiple can be measured again from the same record)
    monkeypatch.setenv("STRINGS_SEPARATOR_TEST_TIMES", str(tmp_path / "times.jsonl"))
    clock = iter([0, 0.30, 1, 1.20, 2, 2.10])
    monkeypatch.setattr(helpers.time, "perf_counter", lambda: next(clock))
    assert helpers.time_limit(lambda: None, 15) == pytest.approx(1.5)
    [line] = (tmp_path / "times.jsonl").read_text(encoding="utf-8").splitlines()
    record = json.loads(line)
    assert set(record) == {"test", "gauge", "times", "limit"}
    assert record["gauge"] == pytest.approx(0.10) and record["times"] == 15 and record["limit"] == pytest.approx(1.5)
    assert "test_a_time_limit_alone_is_recorded_when_asked" in record["test"]


def test_no_record_is_written_when_none_is_asked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # (where a file of a name of its own would land)
    helpers.in_time(lambda: None, gauge=lambda: time.sleep(0.001), times=1000)
    helpers.time_limit(lambda: None, 4)
    assert list(tmp_path.iterdir()) == []
