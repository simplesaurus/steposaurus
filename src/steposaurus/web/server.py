"""The page a pipeline runs in: a small web server for this computer only.

It listens on 127.0.0.1, and every request must carry the secret in the
page's address, so neither another computer nor another website's page can
use it. The first time a pipeline (or a changed copy of it) is opened, the
page shows what it does and needs, and nothing is installed or run until the
person allows it. Runs happen in a worker process (worker.py).

Began as the run-steps prototype's stego_server.py; its security and the
page's frame carry over, its step model doesn't.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import secrets
import signal
import string
import subprocess
import sys
import threading
import time
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .. import envs
from ..actions import load_pack
from ..apps import catalogue, load
from ..check import check
from .. import secrets_store
from ..inputs import InputError, resolve
from ..install import home as default_home
from ..pipeline import read
from ..run import _items, new_folder

HERE = Path(__file__).resolve().parent
TABLES = (".csv", ".tsv", ".xlsx", ".xls")
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


class Problem(Exception):
    """Shown on the page as it is."""


class App:
    def __init__(self, path: Path, pipeline_id: str, home: Path, apps: list[Path]):
        self.path, self.id, self.home, self.apps = path.resolve(), pipeline_id, home, [Path(a) for a in apps]
        for folder in self.apps:
            load_pack(folder)
        self.text = self.path.read_text(encoding="utf-8")
        self.p = read(self.path)
        self.given_apps = list(self.apps)
        self.pack_problems: list[str] = []
        self.get_packs_now()
        self.actions = catalogue(load(self.apps))
        self.groups = envs.needs(self.p)
        self.lock = threading.RLock()
        self.worker: subprocess.Popen | None = None
        self.stderr: list[str] = []      # the worker's, for diagnosing
        self.picking = False              # an Open dialog is showing
        self.phone = None                 # a PhoneUpload, while one is open
        self.phone_input = ""
        self.token = secrets.token_urlsafe(24)
        self.sha = hashlib.sha256(self.text.encode()).hexdigest()
        # Secrets belong to the id in the file's copy lines, as the run process finds them.
        self.secret_scope = secrets_store.pipeline_id(self.text, self.path.stem)
        allowed = self.load("allowed.json").get(self.id)
        self.problems = self.pack_problems + [str(x) for x in check(self.p, self.actions) if x.severity == "error"
                                              and not (self.pack_problems and "no action called" in x.message)]
        self.s: dict = {
            "rev": 0, "screen": "setup" if allowed == self.sha and envs.ready(self.groups) else "first",
            "changed": bool(allowed and allowed != self.sha), "installing": "", "error": "",
            "pipeline": self.describe(), "software": envs.software(self.groups), "problems": self.problems,
            "items": [], "columns": [], "notes": [], "scan_error": "", "log": [], "run": None, "results": None,
            "operator": self.load("last.json").get("_operator") or self.user(),
            "packs": self.pack_list(),
        }
        self.s["inputs"] = self.inputs()
        self.s["out"] = self.load("last.json").get(self.id, {}).get("_out") or str(self.path.parent / "results")

    # ---- what the page shows

    @staticmethod
    def user() -> str:
        try:
            return getpass.getuser()
        except Exception:
            return ""

    def describe(self) -> dict:
        steps = []
        for b in self.p.steps:
            d = b.data if isinstance(b.data, dict) else {}
            section = next((s for s in self.p.sections if b in s.blocks), None)
            lines, source = [], "Steposaurus"
            if "action" in d:
                spec = self.actions.get(d["action"], {})
                lines.append(spec.get("label") or d["action"])
                lines += [f"{k}: {('yes' if v else 'no') if isinstance(v, bool) else v}" for k, v in d.items()
                          if k not in ("action", "as", "in")]
                from ..actions import REGISTRY
                source = ("App file" if d["action"] in {n for n in load(self.apps)}
                          else "Pack" if REGISTRY.get(d["action"]) and REGISTRY[d["action"]].module.startswith("steposaurus_pack_")
                          else "Steposaurus actions")
            if "python" in d:
                from ..pyblock import read_block
                py = read_block(str(d["python"]))
                lines.append(py.about or "Python")
                if py.packages:
                    lines.append("Uses: " + ", ".join(py.packages))
                source = "Python in the file"
            for key, word in (("calculate", "Calculate"), ("summarise", "Summarise")):
                if key in d:
                    lines += [f"{word}: {f}" for f in (d[key] if isinstance(d[key], list) else [d[key]])]
            for key, word in (("keep-only", "Keep only"), ("skip", "Skip"), ("flag", "Flag")):
                if key in d:
                    lines += [f"{word}: {d[key]}", f"Reason: {d.get('reason', '')}"]
            if "ask" in d:
                lines.append(f"Ask: “{d['ask']}”")
            if "for-each" in d and "action" not in d:
                lines.append(f"For each {d['for-each']}")
            if "where" in d and "action" not in d:
                lines.append(f"Only where {d['where']}")
            if "as" in d:
                lines.append(f"Named {d['as']}")
            steps.append({"name": b.heading or "Step", "about": section.text if section else "", "lines": lines,
                          "status": "wait", "from": source, "line": b.line,
                          **({"code": str(d["python"])} if "python" in d else {})})
        intro = next((s.text for s in self.p.sections if s.level == 1), "")
        # Not the copy line's instructions (a quote), which are for before the page opens.
        intro = "\n".join(l for l in intro.splitlines() if not l.lstrip().startswith(">")).strip()
        return {"title": self.p.title or self.path.stem, "about": intro, "path": str(self.path), "steps": steps,
                "sha": self.sha[:12], "groups": self.groups}

    def inputs(self) -> list[dict]:
        last = self.load("last.json").get(self.id, {})
        out = []
        for name, spec in self.p.inputs.items():
            if not isinstance(spec, dict):
                continue
            kind = str(spec.get("type", "")).rstrip("?").removesuffix("[]")
            pick = "folder" if kind == "Directory" else "file" if kind == "File" or spec.get("form") else None
            d = spec.get("default")
            # A yes-or-no default reaches the page as the words its menu shows, not True/False.
            default = "" if d is None else ("yes" if d else "no") if isinstance(d, bool) else str(d)
            formats = spec.get("format")
            formats = [formats] if isinstance(formats, str) else list(formats or [])
            if spec.get("form") and not formats:
                formats = ["csv", "xlsx"]
            secret = kind == "secret"
            out.append({"name": name, "label": spec.get("label") or name, "kind": kind or spec.get("form", ""),
                        "unit": spec.get("unit") or "", "choices": [str(c) for c in spec.get("symbols") or []],
                        "optional": str(spec.get("type", "")).endswith("?"), "default": default,
                        "pick": pick, "formats": formats, "form": spec.get("form") or "",
                        # A secret's value never goes to the page: only whether one is saved.
                        "value": "" if secret else (last.get(name, default) if kind != "boolean"
                                                    or last.get(name) in ("yes", "no") else default),
                        **({"saved": bool(secrets_store.lookup(spec, self.secret_scope, name)), "env": spec.get("env") or "",
                            "keychain": secrets_store.has_keychain()} if secret else {})})
        return out

    def touch(self) -> None:
        self.s["rev"] += 1

    # ---- packs the pipeline names

    def get_packs_now(self, typed: dict | None = None) -> None:
        from .. import packs
        folders, self.pack_problems = packs.ensure(self.p, packs.tokens(self.p, typed))
        self.apps = self.given_apps + folders

    def pack_list(self) -> list[dict]:
        from .. import packs
        return [packs.describe(k) for k in packs.read(self.p.packs)]

    def get_packs(self, body: dict) -> None:
        """Fetch the packs again, with any secret typed on the page (a private pack's token)."""
        values = body.get("values") or {}
        with self.lock:
            self.keep_secrets(values)
            self.get_packs_now(values)
            self.actions = catalogue(load(self.apps))
            self.problems = self.pack_problems + [str(x) for x in check(self.p, self.actions) if x.severity == "error"]
            self.s.update(problems=self.problems, packs=self.pack_list(), pipeline=self.describe())
            self.touch()

    def keep_secrets(self, values: dict) -> set:
        """Secrets typed on the page go to the keychain; the names of the secret inputs."""
        secret = set(secrets_store.secret_names(self.p.inputs))
        for name in secret:
            typed = str(values.get(name) or "").strip()
            if typed:
                secrets_store.put(secrets_store.key_for(self.p.inputs[name], self.secret_scope, name), typed)
                for i in self.s.get("inputs", []):
                    if i["name"] == name:
                        i["saved"] = True
        return secret

    # ---- small files in ~/.steposaurus

    def load(self, name: str) -> dict:
        try:
            return json.loads((self.home / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def store(self, name: str, key: str, value) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        data = self.load(name)
        data[key] = value
        tmp = self.home / (name + ".new")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, self.home / name)

    # ---- allowing and installing

    def allow(self, _) -> None:
        with self.lock:
            if self.s["installing"]:
                return
            self.s.update(installing="Starting", error="")
            self.touch()
        threading.Thread(target=self.install, daemon=True).start()

    def install(self) -> None:
        def say(t):
            with self.lock:
                self.s["installing"] = t
                self.touch()
        try:
            envs.make(self.groups, say)
            self.store("allowed.json", self.id, self.sha)
            with self.lock:
                self.s.update(screen="setup", installing="", software=envs.software(self.groups))
                self.touch()
        except (envs.EnvError, OSError) as e:
            with self.lock:
                self.s.update(installing="", error=str(e))
                self.touch()

    # ---- choosing inputs: the items they make

    def given(self, values: dict) -> dict:
        out = {}
        for i in self.s["inputs"]:
            v = str(values.get(i["name"], "")).strip()
            if v:
                out[i["name"]] = v
        return out

    def allowed(self) -> None:
        if self.s["screen"] != "setup":
            raise Problem("Allow this pipeline first.")

    def scan(self, body: dict) -> None:
        self.allowed()
        if self.busy():
            raise Problem("A run is going on.")
        try:
            inputs = resolve(self.p, self.given(body.get("values") or {}))
        except InputError as e:
            with self.lock:
                self.s.update(items=[], columns=[], notes=[], scan_error=str(e))
                self.touch()
            return
        items = _items(inputs.main) if inputs.main is not None else []
        cols = [c for c in (list(inputs.main.df.columns) if inputs.main is not None else []) if c not in ("file",)]
        with self.lock:
            self.s.update(items=items, columns=cols, notes=inputs.notes, scan_error="")
            self.touch()

    # ---- photos from a phone

    def phone_start(self, body: dict) -> dict:
        from .phone import PhoneError, PhoneUpload
        self.allowed()
        name = str(body.get("input") or "")
        spec = self.p.inputs.get(name)
        if not isinstance(spec, dict) or not str(spec.get("type", "")).startswith("Directory"):
            raise Problem("Photos from a phone go into a folder input.")
        if self.phone and self.phone.running:
            self.phone.stop()
        stamp = time.strftime("%Y-%m-%d_%H%M%S")
        folder = self.path.parent / "phone-photos" / f"{name}_{stamp}"
        up = PhoneUpload(folder, spec.get("label") or name, spec.get("names"))
        try:
            up.start()
        except PhoneError as e:
            raise Problem(str(e)) from None
        with self.lock:
            self.phone, self.phone_input = up, name
            self.touch()
        return {}

    def phone_stop(self, _) -> dict:
        with self.lock:
            up = self.phone
            if up:
                up.stop()
            self.touch()
        return {"folder": str(up.folder) if up and up.files else "", "input": self.phone_input}

    # ---- running

    def busy(self) -> bool:
        r = self.s["run"]
        if not r or r["state"] not in ("running", "paused", "ask", "failed"):
            return False
        if self.worker is None or self.worker.poll() is not None:   # it died without saying
            r.update(state="error", error={"text": "The run stopped unexpectedly.", "detail": "\n".join(self.stderr[-20:])})
            self.mark("fail")
            return False
        return True

    def run(self, body: dict) -> None:
        self.allowed()
        if self.problems:
            raise Problem("This pipeline has problems to fix first (see Messages).")
        out = Path(str(body.get("out") or "")).expanduser()
        if not out.is_absolute():
            raise Problem("Choose the output folder.")
        values = body.get("values") or {}
        python = envs.ready(self.groups)
        if python is None:
            raise Problem("The software this pipeline needs isn't installed yet.")
        with self.lock:
            if self.busy():
                raise Problem("A run is going on.")
            skip = {str(k): "Not selected at setup" for k in body.get("off") or []}
            if self.s["items"] and len(skip) >= len(self.s["items"]):
                raise Problem("No items are selected.")
            operator = str(body.get("operator") or "").strip()[:80]
            secret = self.keep_secrets(values)   # typed on the page: kept in the keychain, not in last.json
            self.store("last.json", self.id, {**{k: str(v) for k, v in values.items() if k not in secret},
                                              "_out": str(out)})
            self.store("last.json", "_operator", operator)
            folder = new_folder(out)
            folder.mkdir(parents=True)
            for st in self.s["pipeline"]["steps"]:
                st["status"] = "wait"
            names = {it["row"]: it["name"] for it in self.s["items"]}
            self.s.update(log=[], results=None, operator=operator)
            self.s["run"] = {"state": "running", "began": time.time(), "step": 0, "progress": None, "current": "",
                             "out": str(folder), "number": (self.s["run"] or {}).get("number", 0) + 1,
                             "done": {}, "pictures": {}, "left": {names.get(k, k): v for k, v in skip.items()},
                             "steps_t": [None] * len(self.s["pipeline"]["steps"]), "ticks": []}
            try:
                self.start_worker(python)
            except OSError as e:
                self.s["run"].update(state="error", error={"text": f"The run couldn't start ({e}).", "detail": ""})
                self.mark("fail")
                self.say(f"The run couldn't start: {e}")
                raise Problem(f"The run couldn't start ({e}). Try “Install” again.") from None
            self.say(f"Run {self.s['run']['number']} started. Results: {folder}")
            given = self.given(values)
            for name in secret:   # saved ones too: down the job's pipe, so the run never reads a store or file
                if name not in given:
                    v = secrets_store.lookup(self.p.inputs[name], self.secret_scope, name)
                    if v:
                        given[name] = v
            self.send(cmd="run", job={"path": str(self.path), "given": given, "skip": skip,
                                      "apps": [str(a) for a in self.apps], "out": str(folder), "operator": operator})
            self.touch()

    def start_worker(self, python: Path) -> None:
        if self.worker and self.worker.poll() is None:
            self.worker.kill()
        env = {**os.environ, "PYTHONUTF8": "1"}
        src = str(HERE.parent.parent)
        env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "") \
            if Path(python) == Path(sys.executable) else env.get("PYTHONPATH", "")
        self.worker = subprocess.Popen([str(python), "-m", "steposaurus.web.worker"], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                       errors="replace", env=env)
        threading.Thread(target=self.listen, args=(self.worker,), daemon=True).start()
        threading.Thread(target=self.drain, args=(self.worker,), daemon=True).start()

    def send(self, **msg) -> None:
        if self.worker and self.worker.poll() is None:
            self.worker.stdin.write(json.dumps(msg) + "\n")
            self.worker.stdin.flush()

    def drain(self, worker) -> None:
        for line in worker.stderr:   # warnings from libraries: into the log's details
            line = line.rstrip()
            self.stderr.append(line)
            del self.stderr[:-200]
            if line and "Warning" not in line:
                with self.lock:
                    self.s["log"].append([time.strftime("%H:%M:%S"), "", line[:500]])

    def listen(self, worker) -> None:
        for line in worker.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            with self.lock:
                self.event(e)
                self.touch()
        with self.lock:
            r = self.s["run"]
            if r and worker is self.worker and r["state"] in ("running", "paused", "ask", "failed"):
                r.update(state="error", error={"text": "The part of Steposaurus doing the run stopped unexpectedly. "
                                                       "The computer may have run out of memory.", "detail": ""})
                self.mark("fail")
                self.touch()

    def mark(self, status: str) -> None:
        for st in self.s["pipeline"]["steps"]:
            if st["status"] in ("run", "ask", "fail"):
                st["status"] = status

    def say(self, text: str) -> None:
        """A line in the terminal window too, for whoever watches it."""
        try:
            print(f"{time.strftime('%H:%M:%S')}  {text}", flush=True)
        except (OSError, ValueError):
            pass

    def event(self, e: dict) -> None:
        r, t = self.s["run"], e["t"]
        self.terminal(e)
        if t == "log":
            self.s["log"].append([e["time"], e["text"], ""])
        elif t == "step":
            self.s["pipeline"]["steps"][e["n"]]["status"] = e["status"]
            now = round(time.time() - r["began"], 2)
            if e["status"] == "run":
                r.update(step=e["n"], progress=None, current="")
                r["steps_t"][e["n"]] = [now, None]
            elif r["steps_t"][e["n"]]:
                r["steps_t"][e["n"]][1] = now
        elif t == "item":
            r.update(progress=[e["n"] - 1, e["total"]], current=e["name"])
        elif t == "item_done":
            r["progress"] = [e["n"], e["total"]]
            r["ticks"].append([round(time.time() - r["began"], 2), r["step"], e["n"], e["total"]])   # for the speed chart
            del r["ticks"][:-3000]
            r["done"][e["name"]] = {k: v for k, v in e["values"].items() if not str(v).startswith(("/", "\\")) or k == "file"}
            if e["pictures"]:
                r["pictures"][e["name"]] = e["pictures"]
            r["latest"] = e["name"]
        elif t == "ask":
            r.update(state="ask", ask={"question": e["question"], "show": e["show"], "items": e["items"]})
        elif t == "failed":
            r.update(state="failed", failed={"item": e["item"], "text": e["text"], "can": e["can"]})
        elif t == "moved":   # the run's pictures, kept out of its work folder
            m = e["map"]
            r["pictures"] = {k: [m.get(x, x) for x in v] for k, v in r["pictures"].items()}
            r["done"] = {k: {c: m.get(x, x) if isinstance(x, str) else x for c, x in v.items()} for k, v in r["done"].items()}
        elif t == "done":
            r.update(state="done", took=time.time() - r["began"])
            self.s["results"] = self.results(Path(e["folder"]), "Complete")
        elif t == "stopped":
            self.mark("wait")
            r.update(state="stopped", took=time.time() - r["began"])
            self.s["results"] = self.results(Path(e["folder"]), "Stopped: results are incomplete")
        elif t == "error":
            self.mark("fail")
            r.update(state="error", error={"text": e["text"], "detail": e.get("detail", "")})
            self.s["results"] = self.results(Path(e["folder"]), "Failed: results are incomplete")

    def terminal(self, e: dict) -> None:
        t = e["t"]
        steps = self.s["pipeline"]["steps"]
        if t == "log":
            self.say(e["text"])
        elif t == "step" and e["status"] == "fail" and 0 <= e["n"] < len(steps):
            self.say("Failed at step: " + steps[e["n"]]["name"])
        elif t == "item_done":
            self.say(f"  {e['n']}/{e['total']} {e['name']}")
        elif t == "failed":
            self.say(f"  {e['item']} failed: {e['text']}  (waiting for an answer in the page)")
        elif t == "ask":
            self.say(f"Waiting for an answer in the page: {e['question']}")
        elif t == "done":
            self.say(f"Finished. Results are in {e['folder']}")
        elif t == "stopped":
            self.say("Stopped.")
        elif t == "error":
            self.say(f"The run failed: {e['text']}")

    def control(self, body: dict) -> None:
        do = body.get("do")
        with self.lock:
            r = self.s["run"]
            if not r:
                return
            if do == "pause" and r["state"] == "running":
                self.send(cmd="pause")
                r["state"] = "paused"
            elif do == "resume" and r["state"] == "paused":
                self.send(cmd="resume")
                r["state"] = "running"
            elif do == "stop" and self.busy():
                self.send(cmd="stop")
            elif do in ("retry", "leave") and r["state"] == "failed":
                if do == "leave":
                    r["left"][r["failed"]["item"]] = r["failed"]["text"]
                r["state"] = "running"
                self.send(cmd="answer", answer=do)
            elif do == "yes" and r["state"] == "ask":
                left = {str(k): str(v).strip() for k, v in (body.get("left") or {}).items()}
                if not all(left.values()):
                    raise Problem("Give a reason for each item you leave out.")
                if r["ask"]["items"] and len(left) >= len(r["ask"]["items"]):
                    raise Problem("Every item is left out. Keep at least one, or stop the run.")
                names = {it["row"]: it["name"] for it in r["ask"]["items"]}
                r["left"].update({names.get(k, k): v for k, v in left.items()})
                r["state"] = "running"
                self.send(cmd="answer", answer={"go": True, "left": left})
            self.touch()

    # ---- results

    def results(self, folder: Path, status: str) -> dict:
        info, record = [], {}
        try:
            record = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        info = [["Pipeline", record.get("pipeline", self.p.title)], ["Started", record.get("started", "")],
                ["Finished", record.get("finished", "")], ["Operator", self.s.get("operator") or ""],
                ["Computer", record.get("system", "")], ["Steposaurus", record.get("steposaurus", "")],
                ["Folder", str(folder)]]
        if record.get("stopped"):
            info.append(["Stopped", record["stopped"]])
        tables, charts, pictures, files = [], [], [], []
        for f in sorted(folder.rglob("*")):
            if not f.is_file() or "work" in f.relative_to(folder).parts:
                continue
            rel = f.relative_to(folder).as_posix()
            files.append(rel)
            if f.suffix.lower() in TABLES:
                tables.append(self.table(f, rel))
            elif f.name.endswith(".vl.json"):
                try:
                    charts.append({"name": rel, "spec": json.loads(f.read_text(encoding="utf-8"))})
                except ValueError:
                    pass
            elif f.suffix.lower() in TYPES:
                pictures.append({"name": rel, "path": str(f)})
        pictures.sort(key=lambda x: x["name"].startswith("pictures/"))   # saved results first, then the steps' own
        return {"status": status, "info": info, "tables": [t for t in tables if t], "charts": charts,
                "steps": [{"name": s_.get("heading", ""), "rows_in": s_.get("rows_in"), "rows_out": s_.get("rows_out"),
                           "seconds": s_.get("seconds")} for s_ in record.get("steps", [])],
                "pictures": pictures[:200], "files": files, "folder": str(folder)}

    @staticmethod
    def table(f: Path, name: str) -> dict | None:
        import pandas as pd
        try:
            df = pd.read_excel(f) if f.suffix.lower() in (".xlsx", ".xls") else \
                pd.read_csv(f, sep="\t" if f.suffix.lower() == ".tsv" else ",")
        except Exception:
            return None
        rows = json.loads(df.head(500).to_json(orient="values", date_format="iso"))
        return {"name": name, "heads": [str(c) for c in df.columns], "rows": rows, "total": len(df)}

    # ---- the page's other requests

    def browse(self, body: dict) -> dict:
        """Folders, and files of the wanted kinds, at a path on this computer."""
        kinds = tuple("." + str(k).lower().lstrip(".") for k in body.get("formats") or [])
        home = Path.home()
        places = [{"name": n, "path": str(p)} for n, p in
                  [("Home", home), *((n, home / n) for n in ("Desktop", "Documents", "Downloads"))] if p.is_dir()]
        if os.name == "nt":
            places += [{"name": f"{c}:", "path": f"{c}:\\"} for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]
        else:
            places += [{"name": d.name, "path": str(d)} for m in ("/Volumes", "/media/" + self.user(),
                       "/run/media/" + self.user(), "/mnt", "/data")
                       if os.path.isdir(m) for d in sorted(Path(m).iterdir()) if d.is_dir()]
        here = Path(body.get("path") or home).expanduser()
        while not here.is_dir() and here != here.parent:
            here = here.parent
        dirs, files = [], []
        try:
            for e in sorted(os.scandir(here), key=lambda e: e.name.lower()):
                if e.name.startswith((".", "$")):
                    continue
                if e.is_dir():
                    dirs.append(e.name)
                elif not kinds or e.name.lower().endswith(kinds):
                    files.append(e.name)
        except OSError:
            raise Problem(f"The folder {here} can't be opened.") from None
        return {"path": str(here), "up": str(here.parent), "sep": os.sep, "places": places,
                "dirs": dirs[:2000], "files": files[:500], "count": len(files)}

    def pick(self, body: dict) -> dict:
        """This computer's own Open dialog: {"path"}, {"cancelled"}, or
        {"fallback"} when none can be shown (the page uses its own)."""
        from .pick import NoDialog, choose
        with self.lock:
            if self.picking:
                raise Problem("A window to choose a file or folder is already open: look for it behind this one.")
            self.picking = True
        try:
            path = choose(str(body.get("kind") or "folder"), str(body.get("title") or "Choose"),
                          body.get("start") or str(self.path.parent), body.get("formats") or [])
        except NoDialog as e:
            return {"fallback": str(e)}
        finally:
            with self.lock:
                self.picking = False
        return {"path": path} if path else {"cancelled": True}

    def open(self, _) -> None:
        out = self.s["run"] and self.s["run"]["out"]
        if out and os.path.isdir(out):
            if os.name == "nt":
                os.startfile(out)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", out],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def picture(self, path: str) -> Path | None:
        """A picture the page may show: only from this run's folder."""
        r = self.s["run"]
        if not r:
            return None
        f = Path(path).resolve()
        root = Path(r["out"]).resolve()
        return f if root in f.parents and f.suffix.lower() in TYPES and f.is_file() else None

    def thumb(self, path: str, big: bool = False) -> bytes | None:
        """A small picture of an item's file (or a run's picture), for the lists;
        big: a preview, for the viewer, of a picture browsers can't show."""
        from .thumbs import PREVIEW, SIZE, thumbnail
        f = Path(path)
        with self.lock:
            known = any(str(v) == path for it in self.s["items"] for v in it["values"].values())
            r = self.s["run"]
        if not known and r:
            try:
                known = Path(r["out"]).resolve() in f.resolve().parents
            except OSError:
                known = False
        return thumbnail(f, PREVIEW if big else SIZE) if known and f.is_file() else None

    def state(self) -> dict:
        with self.lock:
            s = json.loads(json.dumps(self.s, default=str))
        s["now"] = time.time()
        if self.phone:
            s["phone"] = {**self.phone.state(), "input": self.phone_input}
            s["rev"] = f"{s['rev']}.{len(self.phone.files)}.{int(self.phone.running)}"
        return s

    def close(self) -> None:
        if self.phone:
            self.phone.stop()
        if self.worker and self.worker.poll() is None:
            self.worker.kill()


def handler(app: App, port: int):
    posts = {"allow": app.allow, "scan": app.scan, "run": app.run, "control": app.control,
             "browse": app.browse, "pick": app.pick, "open": app.open, "phone": app.phone_start, "phone-done": app.phone_stop,
             "packs": app.get_packs}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, body: bytes, kind="application/json", cookie=None, cache="no-store"):
            self.send_response(code)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def ok(self) -> str | None:
            """The path, if the request came from our own page."""
            u = urlsplit(self.path)
            key = self.headers.get("X-Token") or parse_qs(u.query).get("t", [""])[0]
            if not key and self.command == "GET":     # a reload: the address has lost its key
                key = SimpleCookie(self.headers.get("Cookie") or "").get(f"steposaurus{port}")
                key = key.value if key else ""
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}") or \
                    not secrets.compare_digest(key.encode(), app.token.encode()):
                self.reply(403, "This page has closed. To open it again, use the address in the window "
                                "Steposaurus runs in, or run the pipeline again.".encode(), "text/plain; charset=utf-8")
                return None
            return u.path

        def do_GET(self):
            path = self.ok()
            if path is None:
                return
            if path == "/":
                return self.reply(200, (HERE / "ui.html").read_bytes(), "text/html; charset=utf-8",
                                  cookie=f"steposaurus{port}={app.token}; HttpOnly; SameSite=Strict; Path=/")
            if path == "/api/state":
                app.polled = time.time()
                return self.reply(200, json.dumps(app.state(), default=str).encode())
            if path == "/thumb":
                q = parse_qs(urlsplit(self.path).query)
                data = app.thumb(unquote(q.get("p", [""])[0]), big=q.get("big") == ["1"])
                if data:
                    return self.reply(200, data, "image/jpeg", cache="private, max-age=600")
                return self.reply(404, b"{}")
            if path == "/picture":
                f = app.picture(unquote(parse_qs(urlsplit(self.path).query).get("p", [""])[0]))
                if f:
                    return self.reply(200, f.read_bytes(), TYPES[f.suffix.lower()])
            self.reply(404, b"{}")

        def do_POST(self):
            path = self.ok()
            if path is None:
                return
            fn = posts.get(path.removeprefix("/api/"))
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if not fn:
                    return self.reply(404, b"{}")
                self.reply(200, json.dumps(fn(body) or {}, default=str).encode())
            except Problem as e:
                self.reply(400, json.dumps({"error": str(e)}).encode())
            except Exception as e:
                self.reply(500, json.dumps({"error": f"Steposaurus had a problem ({type(e).__name__}: {e})."}).encode())

    return Handler


def start(path: Path, pipeline_id: str | None = None, home: Path | None = None, apps=()) -> tuple:
    """(server, app, url): started on a free port, not yet serving."""
    home = home or default_home()
    home.mkdir(parents=True, exist_ok=True)
    app = App(Path(path), pipeline_id or "file:" + str(Path(path).resolve()), home, list(apps))
    server = ThreadingHTTPServer(("127.0.0.1", 0), None)  # type: ignore[arg-type]
    server.daemon_threads = True
    port = server.server_address[1]
    server.RequestHandlerClass = handler(app, port)
    return server, app, f"http://127.0.0.1:{port}/?t={app.token}"


def watch(path: Path, given: dict, out: Path, pipeline_id: str | None = None, home: Path | None = None, apps=(),
          yes: bool = False, browser: bool = True, linger: float = 300, operator: str = "") -> int:
    """Run a pipeline from the command line in the page, so a person can watch it.

    The run's log comes out here as it goes, as with `steposaurus run`. An ask:
    step is answered on the page (or yes here, with yes=True). Once the run has
    ended, the page stays up for whoever is watching it until its tab is closed,
    or for `linger` seconds at most. The exit code is the run's: 0 done, 1 not."""
    server, app, url = start(path, pipeline_id, home, apps)
    app.polled = 0.0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Watch it here: {url}", flush=True)
    if browser and not os.environ.get("STEPOSAURUS_NO_BROWSER"):
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        return _watched(app, given, out, yes, linger, operator)
    except KeyboardInterrupt:
        app.control({"do": "stop"})
        print("\nStopped.")
        return 1
    finally:
        server.shutdown()
        app.close()


def _watched(app, given: dict, out: Path, yes: bool, linger: float, operator: str) -> int:
    def say(text):
        print(f"{time.strftime('%H:%M:%S')}  {text}", flush=True)
    if app.pack_problems:   # a private pack: try again with a token given on the command line
        app.get_packs({"values": given})
    if app.s["screen"] != "setup":   # whoever runs the command has allowed it, as `steposaurus run` does
        say("Installing what the pipeline needs...")
        app.install()
        if app.s["error"]:
            say(f"Stopped: {app.s['error']}")
            return 1
    with app.lock:   # the page shows the values this run used
        for i in app.s["inputs"]:
            if i["name"] in given and not i.get("secret"):
                i["value"] = str(given[i["name"]])
        app.touch()
    try:
        app.run({"values": given, "out": str(out), "operator": operator})
    except Problem as e:
        say(f"Stopped: {e}")
        for p in app.problems:
            say(f"  {p}")
        return 1
    while True:
        time.sleep(0.25)
        with app.lock:
            r = dict(app.s["run"] or {})
            app.busy()
        state = r.get("state")
        if state == "ask" and yes:
            say(f"{r['ask']['question']} yes (--yes)")
            app.control({"do": "yes", "left": {}})
        if state in ("done", "stopped", "error"):
            break
    try:
        saved = json.loads((Path(r["out"]) / "run.json").read_text(encoding="utf-8")).get("saved", [])
    except (OSError, ValueError):
        saved = []
    if state == "done":
        say(f"Done: results in {r['out']}")
    else:
        say(f"{state.capitalize()}: {(r.get('error') or {}).get('text', '')} Results so far in {r['out']}".replace("  ", " "))
    for f in saved:
        print(f"  {f}", flush=True)
    end = time.time() + max(0.0, linger)
    if linger > 0 and app.polled:
        say("The page stays open until its tab is closed (Ctrl+C closes it now).")
        while time.time() < end and time.time() - app.polled < 10:
            time.sleep(0.5)
    return 0 if state == "done" else 1


def serve(path: Path, pipeline_id: str | None = None, home: Path | None = None, apps=(), browser=True) -> int:
    server, app, url = start(path, pipeline_id, home, apps)
    from ..tidy import tidy_envs   # old installs and downloads: in the background, it can take a while
    threading.Thread(target=tidy_envs, daemon=True).start()
    print(f"\nThe pipeline is open in your browser. If it isn't, open this address:\n  {url}\n\n"
          f"Keep this window open until you have finished. Ctrl+C closes it.", flush=True)
    if browser and not os.environ.get("STEPOSAURUS_NO_BROWSER"):
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    def closed(*_):
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGHUP", "SIGBREAK"):      # the window was closed
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), closed)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nClosed.")
    finally:
        app.close()
    return 0
