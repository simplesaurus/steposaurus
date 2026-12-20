"""What a run tells whoever is watching it (the browser page, the terminal),
and what it asks them. The default watches nothing and asks nobody: a
failure stops the run, and every ask: is answered yes.
"""

from __future__ import annotations

from typing import Callable

from .run_errors import RunError, Stopped


class Events:
    def step(self, n: int, status: str) -> None:
        """Step n (from 0) is now run, done, ask or fail."""

    def item(self, n: int, total: int, name: str) -> None:
        """Starting item n (from 1) of total in the current step."""

    def item_done(self, n: int, total: int, name: str, values: dict) -> None:
        """Item n is done; values are its new columns (files as paths)."""

    def check(self) -> None:
        """Between items: block while paused, raise Stopped to stop."""

    def pictures_moved(self, moved: dict) -> None:
        """Pictures were moved out of the work folder: {old path: new path}."""

    def item_failed(self, name: str, message: str) -> str:
        """An item failed: "retry", "leave" (leave it out, with the message
        as the reason) or "stop"."""
        return "stop"

    def ask(self, question: str, show: dict | None, items: list[dict]) -> bool | dict:
        """An ask: step. True or False, or {"go": bool, "left": {row: reason}}."""
        return True


class AskOnly(Events):
    """The terminal's: only ask: steps, through a function."""

    def __init__(self, ask: Callable[[str, object], bool]):
        self._ask = ask

    def ask(self, question, show, items):
        return self._ask(question, (show or {}).get("name"))


def run_items(rows, t, do_one, events: Events, action: str, row_name):
    """Run do_one(idx, n, row, name) -> values for each row, telling events,
    letting the person retry or leave out an item that fails.
    Returns ({idx: values}, {idx: reason for leaving it out})."""
    done, left = {}, {}
    total = len(rows)
    for n, idx in enumerate(rows, 1):
        row = t.df.loc[idx]
        name = row_name(row, n)
        while True:
            events.check()
            events.item(n, total, name)
            try:
                values = do_one(idx, n, row, name) or {}
            except Stopped:
                raise
            except RunError as e:
                choice = events.item_failed(name, str(e))
                if choice == "retry":
                    continue
                if choice == "leave":
                    text = str(e)
                    left[idx] = text if text.startswith(action) else f"{action} failed: {text}"
                    break
                raise
            done[idx] = values
            events.item_done(n, total, name, values)
            break
    return done, left


def leave_out(t, reasons: dict, step: str):
    """Move rows to t.left_out with their reasons (a copy of t)."""
    if not reasons:
        return t
    out = t.copy()
    for idx, reason in reasons.items():
        row = {k: (None if v != v else v) if isinstance(v, float) else v for k, v in out.df.loc[idx].to_dict().items()}
        out.left_out.append({"row": row, "step": step, "reason": reason})
    out.df = out.df.drop(index=list(reasons))
    return out
