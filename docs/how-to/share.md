# Share a pipeline

A pipeline is one `.md` file, so you share it like any document: by
email, on a shared drive, in Teams or Slack, or in a lab notebook. Whoever
gets it saves it, copies the line for their computer from the top, and
pastes it. They don't need to install anything first.

## Make the copy lines

Every pipeline has its own copy lines, with an id Steposaurus uses to find
the file on the computer. Click the button for a new pair, and paste them
under the pipeline's title.

<div id="maker" markdown>
<p><button type="button" class="md-button md-button--primary" id="make">Make copy lines</button>
<button type="button" class="md-button" id="copy" hidden>Copy</button></p>
<pre id="lines" hidden></pre>
</div>

<script>
(() => {
  const TEMPLATE = "> **To run this pipeline**, copy the line for your computer, paste it into the window named below, and press Enter. You don't need to install anything first.\n>\n> **Windows**: open the Start menu, type `PowerShell`, open it, and paste:\n>\n> ```\n> powershell -NoProfile -ExecutionPolicy Bypass -c \"irm https://simplesaurus.github.io/steposaurus/run.ps1 | iex; steposaurus ID\"\n> ```\n>\n> **Mac**: open the *Terminal* app (Applications \u2192 Utilities) and paste the line below.\n>\n> **Linux**: open a terminal and paste the line below.\n>\n> ```\n> (curl -LsSf https://simplesaurus.github.io/steposaurus/run.sh || wget -qO- https://simplesaurus.github.io/steposaurus/run.sh ) | sh -s -- ID\n> ```\n>\n> The first run sets things up and takes about a minute. Keep this file saved on the computer; the command finds it by itself.\n";
  const make = document.getElementById("make"), copy = document.getElementById("copy"), out = document.getElementById("lines");
  make.addEventListener("click", () => {
    const abc = "abcdefghijklmnopqrstuvwxyz0123456789", bytes = crypto.getRandomValues(new Uint8Array(10));
    const id = Array.from(bytes, b => abc[b % abc.length]).join("");
    out.textContent = TEMPLATE.replaceAll("ID", id);
    out.hidden = copy.hidden = false;
  });
  copy.addEventListener("click", async () => { await navigator.clipboard.writeText(out.textContent); copy.textContent = "Copied"; setTimeout(() => copy.textContent = "Copy", 1500); });
})();
</script>

Give each pipeline its own id. If you copy a pipeline to make a new one,
make new copy lines for the copy: two files with the same id would be
confused with each other. The newest one is used, and the terminal
lists the others.

## Before you send it

- **Run it once yourself**, from the copy line, so you've seen it work on a
  computer other people will use.
- **Write a sentence under each heading.** It's what the person running
  it reads on the page, beside each step.
- **Give every input a clear label.** The label is the question the page
  asks: *the plate reader's export, read at 450 nm* is better than *file*.
- **Say what to check** when a step asks a question, in the sentence above
  it.

## When you change it

The person running it is told when the file has changed since they last
allowed it, and asked to allow it again after looking at what it does now.
Each run's folder keeps a copy of the pipeline as it was run
(`pipeline.txt`), so older results always say how they were made.
