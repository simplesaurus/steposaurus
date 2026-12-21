// The Simplesaurus add-on library: copy this file into your add-on's folder
// and start your program with
//
//   import { addon } from "./sdk.mjs";
//   addon({
//     blocks: { gantt: ({ source, theme }) => ({ svg: "<svg …>", text: "…" }) },
//     commands: { sort: async (ctx) => { const d = await ctx.read(); … } },
//   });
//
// SDK_VERSION is this copy's version: Simplesaurus warns when an add-on's
// copy is older than the one it ships, so copy the new file over it.
//
// It speaks the add-on protocol (version 1, src/addons/protocol.ts in
// Simplesaurus) on standard input and output, so don't print to standard
// output yourself: console.log is sent to standard error, which is the
// add-on's log.
//
// A command gets `ctx`:
//   ctx.args            the words given after the command
//   ctx.document        the document's name, or null
//   await ctx.read()    { name, text, version } (needs document:read)
//   await ctx.edit(version, [{ from, to, insert }])   (needs document:edit)
//   await ctx.replace(read, newText)   the whole text, as one edit
//   await ctx.insert(markdown, { sources, diagrams, at | section (nth) | after })   (needs document:edit)
//                       put in Markdown that cites [^ref] for each
//                       sources[ref] = { url or doi, title, authors: [],
//                       container, publisher, date, version }: each becomes a
//                       proper reference entry (an existing one if it cites
//                       the same address). `at`: an offset in the text;
//                       or `section`: a heading's text, to go at the end of
//                       its section, inside it (`nth`: which of several
//                       headings the same, from 1); or `after`: text in a
//                       paragraph, to go after that paragraph. Placed either
//                       way, its headings go one level under the section's.
//                       None: the end, above the references.
//                       A line [[diagram:name]] is Simplesaurus's diagram
//                       diagrams[name] = { kind: "flow" | "tree" | "bar" |
//                       …, source, caption }: with a caption, a numbered
//                       figure. [[fig:name]] refers to it ("Figure 2"), or
//                       [[fig:<id>]] to a figure already in the document.
//                       Gives { version, keys: { ref: key }, figures:
//                       { name: id }, warnings }.
//   await ctx.notify("Done")          (needs notify)
//   ctx.storage         the add-on's own folder, to keep files in
//   await ctx.blocks(language)        the document's blocks of yours, as
//                       [{ source }] (needs document:read)
//   await ctx.updateBlocks(language, (source, i) => newSource)
//                       change them: return a new source, or undefined to
//                       leave one; each is drawn again (needs document:edit).
//                       Gives how many changed.
//
// Your blocks are kept in the file as one code block in your language: your
// text drawing (`text` from the block's draw function), a "── source ──"
// line, then the source, so the file shows the chart and its source in any
// editor. Use ctx.blocks and ctx.updateBlocks rather than editing them as
// text, so the drawing and the source agree.
// and returns nothing, or { message } to show.
//
// Programs (add-on API 3): an add-on can't start a program itself, but it
// can ask Simplesaurus to start one its addon.json lists under "programs"
// ({ id, file | command, why, access }). It runs in a sandbox of its own:
// it sees the computer's own folders read-only, your folder, and storage
// (its home), and writes only storage (and the open document's folder, with
// "access": ["document-folder"]); the network only as the add-on may.
//   const p = await ctx.start("tool", ["--flag"], { cwd: "document-folder",
//                 onOutput: (data, stream) => … })
//                       { cwd, document, write(data), close(), kill(),
//                         done: Promise<{ code, error }> }. `document` is the
//                       open document's file name when cwd is its folder.
//   const r = await ctx.exec("tool", ["--json"], { cwd, input })
//                       runs it to the end: { code, stdout, stderr, cwd,
//                       document }. Both work outside a request too (start
//                       and exec are also exported).
//
// A panel page (contributes.panel, an .html file in your folder) is drawn
// beside the document under Tools. It can't reach the network or this
// computer; it asks your program:
//
//   In the page:   const answer = await simplesaurus.ask({ step: "run", … })
//                  simplesaurus.onPost((data) => …)
//   Here:          addon({ panel: async (data, ctx) => answer, … })
//                  ctx.post(data)    sends data to the page (progress, results)
//
// `ctx` in `panel` is a command's, without args. Data goes through as JSON.
//
// An add-on runs sandboxed: it can read its own folder, read and write
// `storage` (also given to `init`), and reach the network if its addon.json
// asks for "network" and the person allows it, and nothing else on the
// computer. Reading or writing anywhere else, starting a program, or
// connecting without the network permission fails with ERR_ACCESS_DENIED.

import { createInterface } from "node:readline";

export const API = 3;
/** Counted up with each option or method added (Simplesaurus SDK_VERSION). */
export const SDK_VERSION = 3;

let askHost = null; // set by addon(): a request to Simplesaurus
const programs = new Map(); // handle -> { onOutput, end }
const early = new Map(); // handle -> notifications that came before start answered

/** Start one of the programs in addon.json (see the top of this file). */
export async function start(program, args = [], { cwd = "storage", onOutput } = {}) {
  if (!askHost) throw new Error("start() works once addon() is running");
  const got = await askHost("process/start", { program, args: args.map(String), cwd });
  let end;
  const done = new Promise((resolve) => (end = resolve));
  const p = { onOutput: onOutput ?? (() => {}), end };
  programs.set(got.handle, p);
  for (const n of early.get(got.handle) ?? []) take(n.method, n.params);
  early.delete(got.handle);
  return {
    cwd: got.cwd,
    document: got.document,
    write: (data) => askHost("process/write", { handle: got.handle, data: String(data) }),
    close: () => askHost("process/close", { handle: got.handle }),
    kill: () => askHost("process/kill", { handle: got.handle }),
    done,
  };
}

/** Run one of the programs to its end: { code, stdout, stderr, cwd, document }. */
export async function exec(program, args = [], { cwd = "storage", input } = {}) {
  let stdout = "";
  let stderr = "";
  const p = await start(program, args, { cwd, onOutput: (d, s) => (s === "stderr" ? (stderr += d) : (stdout += d)) });
  if (input !== undefined) await p.write(input);
  await p.close();
  const { code, error } = await p.done;
  return { code, error, stdout, stderr, cwd: p.cwd, document: p.document };
}

/** A program's output or end, told by Simplesaurus. */
function take(method, params) {
  const p = programs.get(params.handle);
  if (!p) {
    if (!early.has(params.handle)) early.set(params.handle, []);
    early.get(params.handle).push({ method, params });
    return;
  }
  if (method === "process/output") p.onOutput(String(params.data ?? ""), params.stream === "stderr" ? "stderr" : "stdout");
  else if (method === "process/exit") {
    programs.delete(params.handle);
    p.end({ code: typeof params.code === "number" ? params.code : null, error: params.error ?? null });
  }
}

// --- Blocks in the file (src/addons/file-form.ts in Simplesaurus) ---------
//
// One code block in your language: your text drawing, a "── source ──"
// line, then the source. A block with no such line is all source.

export const SOURCE_LINE = "── source ──";

/** A drawing as text for the file: the text form, never a line that would
 *  end the code block or be taken for the source line. */
export const artOf = (r) =>
  ((r && r.text) || "")
    .replace(/\s+$/, "")
    .replace(/^```/gm, "``\u200b`")
    .split("\n")
    .map((l) => (l === SOURCE_LINE ? l + " " : l))
    .join("\n");

/** `language`'s blocks in a document's text, in order, with where each is. */
export function blocksIn(text, language) {
  const re = new RegExp("^```" + language + "[ \\t]*\\n([\\s\\S]*?)^```[ \\t]*$", "gm");
  return [...text.matchAll(re)].map((m) => {
    const lines = m[1].replace(/\n$/, "").split("\n");
    const at = lines.indexOf(SOURCE_LINE);
    const source = (at < 0 ? lines : lines.slice(at + 1)).join("\n").replace(/\n+$/, "");
    return { source, art: at < 0 ? null : lines.slice(0, at).join("\n"), from: m.index, to: m.index + m[0].length };
  });
}

export function addon({ blocks = {}, commands = {}, panel, init } = {}) {
  // Whatever the add-on prints goes to the log, never into the protocol.
  console.log = (...a) => console.error(...a);
  console.info = console.log;

  let next = 1;
  let storage = null;
  const pending = new Map();
  const write = (msg) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...msg }) + "\n");
  const ask = (method, params) =>
    new Promise((resolve, reject) => {
      const id = next++;
      pending.set(id, { resolve, reject });
      write({ id, method, params });
    });
  askHost = ask;

  const drawText = async (language, source) => {
    const draw = blocks[language];
    const r = draw ? await draw({ source, theme: "light", language }) : null;
    if (r && r.error) throw new Error(r.error);
    return artOf(r);
  };
  const ctxFor = (p) => ({
    args: Array.isArray(p.args) ? p.args.map(String) : [],
    document: typeof p.document === "string" ? p.document : null,
    read: () => ask("document/read", {}),
    edit: (version, edits) => ask("document/edit", { version, edits }),
    replace: (read, text) => ask("document/edit", { version: read.version, edits: [{ from: 0, to: read.text.length, insert: text }] }),
    insert: async (markdown, { sources = {}, diagrams = {}, at = null, section, after, nth } = {}) => {
      const d = await ask("document/read", {});
      return ask("document/insert", { version: d.version, markdown, sources, diagrams, at, section, after, nth });
    },
    notify: (message) => ask("notify", { message }),
    post: (data) => write({ method: "panel/post", params: { data: data === undefined ? null : data } }),
    start,
    exec,
    storage,
    blocks: async (language) => blocksIn((await ask("document/read", {})).text, language).map((b) => ({ source: b.source })),
    updateBlocks: async (language, change) => {
      const d = await ask("document/read", {});
      const edits = [];
      let i = 0;
      for (const b of blocksIn(d.text, language)) {
        const next = await change(b.source, i++);
        if (next === undefined || next === null) continue;
        const art = await drawText(language, next);
        if (next === b.source && art === b.art) continue;
        edits.push({ from: b.from, to: b.to, insert: "```" + language + "\n" + art + "\n" + SOURCE_LINE + "\n" + next.replace(/\n+$/, "") + "\n```" });
      }
      if (edits.length) await ask("document/edit", { version: d.version, edits });
      return edits.length;
    },
  });

  const methods = {
    initialize: async (p) => {
      storage = typeof p.storage === "string" ? p.storage : null;
      if (init) await init(p);
      // Simplesaurus says when this copy is older than its own.
      return { sdk: SDK_VERSION };
    },
    "block/render": async (p) => {
      const draw = blocks[p.language];
      if (!draw) throw Object.assign(new Error(`this add-on doesn't draw ${p.language}`), { code: -32602 });
      return (await draw({ source: String(p.source ?? ""), theme: p.theme === "dark" ? "dark" : "light", language: p.language })) ?? {};
    },
    "command/run": async (p) => {
      const run = commands[p.command];
      if (!run) throw Object.assign(new Error(`no command ${p.command}`), { code: -32601 });
      return (await run(ctxFor(p))) ?? {};
    },
    "panel/message": async (p) => {
      if (!panel) throw Object.assign(new Error("this add-on has no panel"), { code: -32601 });
      const r = await panel(p.data, ctxFor({ document: p.document }));
      return r === undefined ? null : r;
    },
    shutdown: async () => {
      setTimeout(() => process.exit(0), 10);
      return {};
    },
  };

  const lines = createInterface({ input: process.stdin });
  lines.on("line", async (line) => {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return;
    }
    if (typeof msg.method === "string") {
      const h = methods[msg.method];
      if (msg.id === undefined || msg.id === null) {
        if (msg.method === "process/output" || msg.method === "process/exit") take(msg.method, msg.params ?? {});
        return;
      }
      if (!h) return write({ id: msg.id, error: { code: -32601, message: `no method ${msg.method}` } });
      try {
        write({ id: msg.id, result: await h(msg.params ?? {}) });
      } catch (e) {
        write({ id: msg.id, error: { code: typeof e?.code === "number" ? e.code : -32603, message: e?.message ?? String(e) } });
      }
    } else if (pending.has(msg.id)) {
      const p = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) p.reject(Object.assign(new Error(msg.error.message), { code: msg.error.code }));
      else p.resolve(msg.result);
    }
  });
  // Simplesaurus closed its end: nothing more will come.
  lines.on("close", () => process.exit(0));
}
