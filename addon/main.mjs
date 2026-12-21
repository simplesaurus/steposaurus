// Steposaurus pipelines, a Simplesaurus add-on: writing and running
// pipeline files beside the document.
//
// Two Steposauruses do the work:
//
// - Steposaurus's own Python (steposaurus/authoring.py) compiled to
//   WebAssembly by Pyodide, in this folder (scripts/build-addon.py puts it
//   there). It checks the text as it is typed, offline, from the first
//   moment, and makes the blocks the forms add.
// - The real Steposaurus, bin/steposaurus, which Simplesaurus starts in its
//   sandbox for add-on programs (add-on API 3). It installs itself into the
//   add-on's folder the first time (so the network permission), then runs
//   the pipeline (`run --events`), fetches its packs and describes it with
//   their actions (`check --json`). Where programs can't be started (no
//   bubblewrap on Linux, Windows), the panel says so and the rest works.

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { addon, exec, start as startProgram } from "./sdk.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));

// Simplesaurus's sandbox (Node.js's permission model) refuses
// process.binding, which Pyodide uses only for the file constants Node.js
// gives out anyway.
const binding = process.binding;
process.binding = (name) => (name === "constants" ? { fs: fs.constants, os: os.constants } : binding.call(process, name));

let python = null;

/** Python, with Steposaurus in it: started the first time it's needed
 *  (a few seconds), then kept. */
function py() {
  return (python ??= start().catch((e) => {
    python = null;
    throw e;
  }));
}

async function start() {
  const { loadPyodide } = await import("./pyodide/pyodide.mjs");
  const dir = path.join(here, "pyodide") + path.sep;
  const quiet = { stdout: (s) => console.error(s), stderr: (s) => console.error(s) };
  // Its packages are beside it (packageCacheDir), so nothing is downloaded.
  const p = await loadPyodide({ indexURL: dir, packageCacheDir: dir, ...quiet });
  await p.loadPackage(["micropip", "numpy", "pandas", "pyyaml", "pillow"], { messageCallback: () => {} });
  const wheels = fs.readdirSync(path.join(here, "wheels")).filter((f) => f.endsWith(".whl"));
  for (const w of wheels) p.FS.writeFile(`/tmp/${w}`, fs.readFileSync(path.join(here, "wheels", w)));
  p.globals.set("wheels", wheels.map((w) => `emfs:/tmp/${w}`));
  await p.runPythonAsync("import micropip\nawait micropip.install(wheels.to_py(), deps=False)");
  // The app files (apps/*.cwl) name the actions that run other programs.
  p.FS.mkdirTree("/apps");
  for (const f of fs.readdirSync(path.join(here, "apps"))) p.FS.writeFile(`/apps/${f}`, fs.readFileSync(path.join(here, "apps", f)));
  p.runPython("import json\nfrom steposaurus import authoring");
  return p;
}

/** authoring.<name>(...args), its answer as JSON. */
async function call(name, ...args) {
  const p = await py();
  p.globals.set("args", JSON.stringify(args));
  return JSON.parse(p.runPython(`json.dumps(authoring.${name}(*json.loads(args)))`));
}

const problems = (text) => call("problems", text, ["/apps"]);

/** Problems as lines of text, for a message. */
function said(found) {
  if (!found.length) return "No problems: the pipeline is ready to run.";
  const errors = found.filter((p) => p.severity === "error").length;
  const head = errors ? `${errors} problem${errors === 1 ? "" : "s"} to fix` : "Only warnings";
  return `${head}:\n` + found.map((p) => `line ${p.line}: ${p.severity}: ${p.message}`).join("\n");
}

/** The document's first heading, if it has one. */
const titleOf = (text) => /^#\s+(.+)$/m.exec(text)?.[1]?.trim() ?? "";

/** Whether the document holds nothing but, perhaps, a title. */
const empty = (text) => !text.replace(/^#\s+.*$/m, "").trim();

async function newPipeline(ctx, title) {
  const d = await ctx.read();
  if (!empty(d.text)) return { message: "This document already has text in it. Make a new document, then choose New Steposaurus pipeline in it." };
  await ctx.replace(d, await call("new_pipeline", title || titleOf(d.text)));
  return { message: "A new pipeline, with its copy lines. Fill in each section; the Steposaurus panel checks it as you go." };
}

/** Where a new step section goes: before the Results section, or at the end. */
function stepPlace(text) {
  const m = /^##\s+Results\s*$/m.exec(text);
  return m ? m.index : text.length;
}

/** The inputs block's closing fence, if there is an inputs block. */
function inputsEnd(text) {
  const open = /^```inputs\s*$/m.exec(text);
  if (!open) return null;
  const close = /^```\s*$/m.exec(text.slice(open.index + open[0].length));
  return close ? open.index + open[0].length + close.index : null;
}

/** An input's YAML, indented as the inputs block has it. */
function inputYaml(f) {
  const lines = [`${f.name}:`, `  label: ${JSON.stringify(f.label || f.name)}`, `  type: ${f.type}${f.optional ? "?" : ""}`];
  if (f.unit) lines.push(`  unit: ${f.unit}`);
  if (f.default !== undefined && f.default !== "") lines.push(`  default: ${JSON.stringify(f.default)}`);
  if (f.symbols?.length) lines.push(`  symbols: [${f.symbols.map((s) => JSON.stringify(s)).join(", ")}]`);
  if (f.format) lines.push(`  format: ${f.format}`);
  if (f.names) lines.push(`  names: ${JSON.stringify(f.names)}`);
  if (f.key) lines.push(`  key: ${JSON.stringify(f.key)}`);
  if (f.env) lines.push(`  env: ${f.env}`);
  return lines.join("\n") + "\n";
}

// ---------------------------------------------------- the real Steposaurus

/** What the real Steposaurus said of the text last described, and how it's going. */
const real = { text: null, described: null, busy: null, error: null, ready: false };

/** The text described by bin/steposaurus `check --json`, with its packs'
 *  actions. The text is written to the add-on's folder first, so changes not
 *  yet saved count. */
async function describeNow(text, document, storage) {
  const dir = path.join(storage, "check");
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, path.basename(document || "pipeline.md").replace(/(\.md)?$/, ".md"));
  fs.writeFileSync(file, text);
  const r = await exec("steposaurus", ["check", "--json", file]);
  try {
    return JSON.parse(r.stdout);
  } catch {
    throw new Error(lastLine(r.stderr) || r.error || `Steposaurus stopped (exit ${r.code})`);
  }
}

const lastLine = (s) => String(s || "").trim().split("\n").filter(Boolean).at(-1) ?? "";

/** Start describing `text` unless it is already described or being; tells
 *  the panel when done. */
function describeSoon(text, document, ctx) {
  if (real.text === text && (real.described || real.busy)) return;
  if (real.busy) return; // the next look starts it for the newest text
  real.busy = describeNow(text, document, ctx.storage)
    .then((d) => Object.assign(real, { text, described: d, error: null, ready: true }))
    .catch((e) => Object.assign(real, { text, described: null, error: e.message }))
    .finally(() => {
      real.busy = null;
      ctx.post({ real: realState() });
    });
}

const realState = () => ({ ready: real.ready, busy: !!real.busy, error: real.error, described: real.described });

// ---------------------------------------------------------------- a run

/** The run going on, or the last one: what the panel shows. */
let run = null;
/** Secrets typed in the panel this session: kept in memory only, never written. */
const secrets = {};

function runState() {
  if (!run) return null;
  const { process: _p, out: _o, ...shown } = run;
  return { ...shown, log: run.log.slice(-400) };
}

/** Run the document's pipeline in its folder: `steposaurus run --events`. */
async function startRun(ctx, inputs, { yes = false, onEnd } = {}) {
  if (run && !run.ended) throw new Error("A run is going on: stop it first.");
  if (!ctx.document) throw new Error("No document is open.");
  for (const [k, v] of Object.entries(inputs.secrets ?? {})) if (v) secrets[k] = v;
  const given = { ...(inputs.values ?? {}), ...secrets };
  run = { state: "running", log: [], step: "", ask: null, done: null, error: null, ended: false, began: Date.now(), out: "", yes };
  const tell = () => ctx.post({ run: runState() });
  const say = (text) => {
    run.log.push(text);
    if (run.log.length > 2000) run.log.splice(0, run.log.length - 2000);
  };
  const event = (e) => {
    if (e.t === "log") {
      say(e.text);
      if (/^Step \d+\/\d+/.test(e.text)) run.step = e.text;
    } else if (e.t === "ask") {
      if (run.yes) {
        say(`${e.question} yes (answered for you)`);
        void run.process.write(JSON.stringify({ answer: true }) + "\n");
      } else Object.assign(run, { state: "ask", ask: { question: e.question, show: e.show } });
    } else if (e.t === "done") Object.assign(run, { state: "done", done: e });
    else if (e.t === "stopped") Object.assign(run, { state: "stopped", error: e.error });
    tell();
  };
  const file = path.basename(ctx.document).replace(/(\.md)?$/, ".md");
  const p = await startProgram("steposaurus", ["run", file, "--events"], {
    cwd: "document-folder",
    onOutput: (data, stream) => {
      if (stream === "stderr") {
        for (const l of data.split("\n")) if (l.trim()) say(l.trimEnd());
        return tell();
      }
      run.out += data;
      let at;
      while ((at = run.out.indexOf("\n")) >= 0) {
        const line = run.out.slice(0, at);
        run.out = run.out.slice(at + 1);
        try {
          event(JSON.parse(line));
        } catch {
          if (line.trim()) say(line);
        }
      }
    },
  });
  run.process = p;
  await p.write(JSON.stringify({ inputs: given }) + "\n");
  p.done.then(({ code, error }) => {
    run.ended = true;
    if (run.state === "running" || run.state === "ask") Object.assign(run, { state: "failed", error: error || lastLine(run.log.join("\n")) || `Steposaurus stopped (exit ${code})` });
    tell();
    onEnd?.(run);
  });
  tell();
  return runState();
}

/** Why the real Steposaurus can't be started here, in the person's words. */
const cannot = (e) =>
  /bubblewrap/.test(e.message)
    ? "Running needs bubblewrap, which keeps the program in a sandbox: install it (on Ubuntu or Debian: sudo apt install bubblewrap), then try again."
    : /no sandbox/.test(e.message)
      ? "Simplesaurus can't run programs for add-ons on this system yet, so pipelines can be written and checked here but not run."
      : e.message;

addon({
  commands: {
    "new-pipeline": (ctx) => newPipeline(ctx, ctx.args.join(" ")),
    check: async (ctx) => {
      const d = await ctx.read();
      // The real Steposaurus, with the packs' actions; Pyodide's check if it can't run here.
      try {
        return { message: said((await describeNow(d.text, ctx.document, ctx.storage)).problems) };
      } catch (e) {
        return { message: `${said(await problems(d.text))}\n(Checked without the packs the pipeline names: ${cannot(e)})` };
      }
    },
    run: async (ctx) => {
      const yes = ctx.args.includes("--yes");
      const values = Object.fromEntries(ctx.args.filter((a) => a.includes("=")).map((a) => [a.slice(0, a.indexOf("=")), a.slice(a.indexOf("=") + 1)]));
      const ended = new Promise((resolve) => startRun(ctx, { values }, { yes, onEnd: resolve }).catch((e) => resolve({ state: "failed", error: cannot(e), log: [] })));
      // A question with no one to answer it: no, so the run stops there.
      const watch = setInterval(() => {
        if (run?.state === "ask" && !run.yes) {
          run.log.push(`${run.ask.question} (stopped: give --yes to answer yes, or answer it in the Steposaurus panel)`);
          void run.process.write(JSON.stringify({ answer: false }) + "\n");
          run.state = "running";
        }
      }, 200);
      const r = await ended;
      clearInterval(watch);
      const tail = r.log.slice(-15).join("\n");
      if (r.state === "done") return { message: `Done: results in ${r.done.folder}\n${r.done.saved.map((f) => `  ${f}`).join("\n")}` };
      return { message: `The run ${r.state === "stopped" ? "stopped" : "failed"}: ${r.error ?? ""}\n${tail}` };
    },
    "copy-lines": async (ctx) => {
      const d = await ctx.read();
      const has = /steposaurus ([a-z0-9]{6,32})\b/.exec(d.text);
      if (has) return { message: `It has its copy lines already (id ${has[1]}).` };
      const lines = await call("copy_lines", await call("new_id"));
      const title = /^#\s+.*\n/m.exec(d.text);
      const at = title ? title.index + title[0].length : 0;
      await ctx.edit(d.version, [{ from: at, to: at, insert: `\n${lines}\n` }]);
      return { message: "Copy lines added under the title." };
    },
  },

  // What the panel page asks.
  panel: async (data, ctx) => {
    const d = await ctx.read();
    switch (data?.do) {
      case "look": {
        const pipeline = await call("is_pipeline", d.text);
        const id = /steposaurus ([a-z0-9]{6,32})\b/.exec(d.text)?.[1] ?? null;
        if (pipeline) describeSoon(d.text, ctx.document, ctx);
        // The real Steposaurus's problems once it has described this text (packs and all), Pyodide's until then.
        const fresh = real.text === d.text && real.described;
        return {
          document: ctx.document, empty: empty(d.text), pipeline, id,
          problems: pipeline ? (fresh ? real.described.problems : await problems(d.text)) : [],
          real: realState(), run: runState(), saved: Object.keys(secrets),
        };
      }
      case "actions":
        // With the packs' actions, once the real Steposaurus has described the pipeline.
        return real.described ? Object.fromEntries(real.described.actions.map(({ name, ...a }) => [name, a])) : call("actions", ["/apps"]);
      case "run":
        try {
          return await startRun(ctx, { values: data.values ?? {}, secrets: data.secrets ?? {} });
        } catch (e) {
          throw new Error(cannot(e));
        }
      case "answer":
        if (!run || run.state !== "ask") return runState();
        await run.process.write(JSON.stringify({ answer: !!data.answer }) + "\n");
        Object.assign(run, { state: "running", ask: null });
        ctx.post({ run: runState() });
        return runState();
      case "stop":
        if (run && !run.ended) await run.process.kill();
        return runState();
      case "new":
        return newPipeline(ctx, data.title);
      case "add-step": {
        const block = await call("step_block", data.action, data.settings ?? {});
        const at = stepPlace(d.text);
        const lead = at && !d.text.slice(0, at).endsWith("\n\n") ? (d.text.slice(0, at).endsWith("\n") ? "\n" : "\n\n") : "";
        const section = `${lead}## ${data.heading || "A new step"}\n\n${data.sentence || "What the step does, and why."}\n\n${block}\n`;
        await ctx.edit(d.version, [{ from: at, to: at, insert: section }]);
        return { message: `Added the step “${data.heading || "A new step"}”.` };
      }
      case "add-input": {
        if (!/^[a-z][a-z0-9_]*$/.test(data.input?.name ?? "")) throw new Error("An input's name is lower-case letters, digits and _, starting with a letter: it's used in formulas as $name.");
        const end = inputsEnd(d.text);
        if (end !== null) {
          await ctx.edit(d.version, [{ from: end, to: end, insert: inputYaml(data.input) }]);
        } else {
          const at = (/^##\s/m.exec(d.text) ?? { index: d.text.length }).index;
          await ctx.edit(d.version, [{ from: at, to: at, insert: `## You'll need\n\n\`\`\`inputs\n${inputYaml(data.input)}\`\`\`\n\n` }]);
        }
        return { message: `Added the input ${data.input.name}.` };
      }
      default:
        throw new Error(`Nothing to do for ${JSON.stringify(data?.do)}`);
    }
  },
});
