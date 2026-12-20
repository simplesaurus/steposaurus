// Steposaurus pipelines, a Simplesaurus add-on: helps write pipeline files.
//
// The work is Steposaurus's own Python (steposaurus/authoring.py), run here
// compiled to WebAssembly by Pyodide, so the check is exactly the one the
// copy line does. Everything it needs is in this folder (scripts/
// build-addon.py puts it there): it never reaches the internet, and asks
// for no network permission.

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { addon } from "./sdk.mjs";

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

addon({
  commands: {
    "new-pipeline": (ctx) => newPipeline(ctx, ctx.args.join(" ")),
    check: async (ctx) => ({ message: said(await problems((await ctx.read()).text)) }),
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
        return { document: ctx.document, empty: empty(d.text), pipeline, id, problems: pipeline ? await problems(d.text) : [] };
      }
      case "actions":
        return call("actions", ["/apps"]);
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
