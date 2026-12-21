"""The process a run happens in, apart from the page's server, so a crash or
running out of memory loses one run, not the page, and stopping is certain.

Commands arrive on standard input as JSON lines (run, pause, resume, stop,
answer); events leave on standard output, one JSON object a line.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import sys
import threading
import time
import traceback
from pathlib import Path

from ..events import Events
from ..run_errors import RunError, Stopped

_out = sys.stdout
_lock = threading.Lock()


def emit(t: str, **data) -> None:
    with _lock:
        _out.write(json.dumps({"t": t, **data}, default=str) + "\n")
        _out.flush()


class PageEvents(Events):
    def __init__(self):
        self.answers: queue.Queue = queue.Queue()
        self.go = threading.Event()
        self.go.set()
        self.stopping = False

    def _wait_answer(self):
        a = self.answers.get()
        if self.stopping or a is None:
            raise Stopped("stopped by the person running it")
        return a

    def step(self, n, status):
        emit("step", n=n, status=status)

    def item(self, n, total, name):
        emit("item", n=n, total=total, name=name)

    def item_done(self, n, total, name, values):
        from ..run import pictures_of, plain
        values = {k: plain(v) for k, v in values.items()}
        emit("item_done", n=n, total=total, name=name, values=values, pictures=pictures_of(values))

    def check(self):
        self.go.wait()
        if self.stopping:
            raise Stopped("stopped by the person running it")

    def pictures_moved(self, moved):
        emit("moved", map=moved)

    def item_failed(self, name, message):
        emit("failed", item=name, text=message, can=["retry", "leave", "stop"])
        answer = self._wait_answer()
        return answer if answer in ("retry", "leave") else "stop"

    def ask(self, question, show, items):
        emit("ask", question=question, show=show, items=items)
        return self._wait_answer()


def log(text: str) -> None:
    emit("log", time=time.strftime("%H:%M:%S"), text=text)


def run(job: dict, events: PageEvents) -> None:
    from ..actions import load_pack
    from ..apps import load
    from ..inputs import InputError
    from ..pipeline import parse
    from ..run import run_pipeline
    log("Starting")
    try:
        # What runs is what was allowed: the file may have changed since.
        text = Path(job["path"]).read_text(encoding="utf-8")
        if hashlib.sha256(text.encode()).hexdigest() != job["sha"]:
            raise RunError("The pipeline file has changed since this page opened. Close the page and open the pipeline again.")
        for folder in job.get("apps", []):
            load_pack(folder)
        p = parse(text, Path(job["path"]))
        skip = {k: v for k, v in (job.get("skip") or {}).items()}
        r = run_pipeline(p, job["given"], load(job.get("apps", [])), log=log, events=events,
                         skip_rows=_keys(skip), folder=Path(job["out"]), operator=job.get("operator") or "")
        emit("done", folder=str(r.folder))
    except Stopped as e:
        emit("stopped", text=str(e), folder=job["out"])
    except (RunError, InputError) as e:
        emit("error", text=str(e), folder=job["out"])
    except Exception as e:  # a bug: say so, with the details for whoever fixes it
        emit("error", text=f"Steposaurus had a problem ({type(e).__name__}: {e}).",
             detail=traceback.format_exc(), folder=job["out"])


def _keys(skip: dict) -> dict:
    """Row labels arrive as text; the table's are numbers."""
    out = {}
    for k, v in skip.items():
        out[int(k) if str(k).isdigit() else k] = v
    return out


def commands():
    """The page's commands, read from a copy of the stdin pipe, with nothing on
    standard input itself. On Windows, loading a DLL (numpy, scipy) asks what
    the standard handles are, and that waits for any read pending on the
    stdin pipe: reading it while a run imports would hang the run."""
    fd = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    return open(fd, encoding="utf-8")


def main() -> None:
    debug = os.environ.get("STEPOSAURUS_WORKER_DEBUG")
    if debug:   # where every thread is, after this many seconds: for a run that hangs
        import faulthandler
        faulthandler.dump_traceback_later(float(debug), repeat=True, file=sys.stderr)
    emit("hello", pid=os.getpid())
    events = PageEvents()
    worker = None
    for line in commands():
        try:
            c = json.loads(line)
        except ValueError:
            continue
        cmd = c.get("cmd")
        if cmd == "run" and worker is None:
            worker = threading.Thread(target=run, args=(c["job"], events), daemon=True)
            worker.start()
        elif cmd == "pause":
            events.go.clear()
        elif cmd == "resume":
            events.go.set()
        elif cmd == "stop":
            events.stopping = True
            events.go.set()
            events.answers.put(None)
        elif cmd == "answer":
            events.answers.put(c.get("answer"))
    events.stopping = True
    events.go.set()
    events.answers.put(None)
    if worker:
        worker.join(timeout=5)


if __name__ == "__main__":
    main()
