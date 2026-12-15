"""Where the engines are in their work, for someone who watches it from another thread, and a stop that person may
ask for.

Whoever wants to watch makes a `Progress` and runs the work inside `with watching(progress):` in the work's own thread;
the engines then write to it as they go and leave by `Stopped` once a stop was asked (`Progress.stop`, from any
thread). With nobody watching (the command line, the tests, the research tools) every call below returns at once and
the engines run as they always did. What is watched is a context variable, so it follows the work in its own thread
only: work handed to another thread or process would not be watched (the engines hand none).

What is written is one state, `Progress.now`: (part, step, steps, phase, done, total). The part is the stretch of the
work as the person sees it: "render" (where a new progress begins), and for auto-arrange "choice" (the trials of the
candidates, step of steps) and "extend" (the renders of the extends, the usual choice's first as step 0, of at most
`auto.MOST_STEPS`). The phase is what runs inside it, counted in its own units, `done` of `total`: "scores" (the
network reads the piece, in windows), "search" (the search of a render, in chords) and "hint" (a search of the divisi
hint, in chords). A part begins with no phase; a phase begins at 0. The search only counts its chords, and whoever
runs it names the phase first, so that a count never stands against a total of 0: a render's search and each trial
of the choice "search", a search of the hint "hint". The choice by dealing searches nothing: its trials tell their
step alone.

The state is replaced whole at each write and never changed in place, so that a reader in another thread always sees
one state as it was written, without a lock; only the work's own thread writes it. A stop only ever ends the work, at
the next place that asks (`done`, `check`): it leaves no result behind, so it changes nothing of a result found
(nothing here reads the clock).
"""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

_FIRST = ("render", 0, 0, "", 0, 0)


class Stopped(Exception):
    """The work was asked to stop (`Progress.stop`) and left where it was, with no result. Neither a search out of
    its budget (`decode.OutOfBudget`) nor a model that failed (`model.Failed`), which are answered on the way."""

    def __init__(self):
        super().__init__("asked to stop")


class Progress:
    """Where the work watched with it is (`now`, see the head of the module), and whether a stop was asked."""

    def __init__(self):
        self.now: tuple[str, int, int, str, int, int] = _FIRST
        self._asked = False

    def stop(self) -> None:
        """Asks the work to stop; from any thread, any number of times."""
        self._asked = True

    def said(self) -> dict:
        """`now` by its names: {"part", "step", "steps", "phase", "done", "total"}."""
        part, step, steps, phase, done, total = self.now
        return {"part": part, "step": step, "steps": steps, "phase": phase, "done": done, "total": total}


_watched: ContextVar[Progress | None] = ContextVar("strings_separator_progress", default=None)


@contextmanager
def watching(progress: Progress) -> Iterator[Progress]:
    """The engines run inside write to `progress` and hear its stop (in this thread)."""
    token = _watched.set(progress)
    try:
        yield progress
    finally:
        _watched.reset(token)


def part(name: str, step: int = 0, steps: int = 0) -> None:
    """A part of the work begins ("choice", "extend" or "render"), step of steps, with no phase yet."""
    progress = _watched.get()
    if progress is not None:
        progress.now = (name, step, steps, "", 0, 0)


def phase(name: str, total: int) -> None:
    """A phase of the part begins ("scores", "search" or "hint"): 0 of `total` of its units done."""
    progress = _watched.get()
    if progress is not None:
        progress.now = (*progress.now[:3], name, 0, total)


def done(count: int) -> None:
    """`count` of the phase's units are done (the count as it stands, not a number more); then `Stopped` when a stop
    was asked."""
    progress = _watched.get()
    if progress is not None:
        now = progress.now
        progress.now = (*now[:4], count, now[5])
        if progress._asked:
            raise Stopped()


def check() -> None:
    """`Stopped` when a stop was asked."""
    progress = _watched.get()
    if progress is not None and progress._asked:
        raise Stopped()
