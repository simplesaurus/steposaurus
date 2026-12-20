# Safety

A pipeline can do anything its actions and Python steps do on your
computer. So Steposaurus shows you what a pipeline will do before anything
runs, the first time and whenever the file changes.

## Allowing a pipeline

The first time a pipeline runs on a computer, the page lists:

- **what it does**: each step, and where the step comes from (a built-in
  action, an app file, or Python written in the pipeline);
- **the Python code itself**, for every Python step;
- **the software it needs**: each package, its version, and where it comes
  from;
- **what it can reach**: the files and folders you choose, the output
  folder, and the internet only while installing.

Nothing runs until you click **Allow and continue**. Steposaurus records
the file's fingerprint (a SHA-256 hash). If the file changes in any way,
you're asked again.

Run pipelines only from people you trust, as you would a spreadsheet with
macros. If you can't tell what a Python step does, ask someone who can
before allowing it.

## The copy line

The copy line runs a script from `simplesaurus.github.io`. The scripts
are short and readable: [`run.sh`](https://simplesaurus.github.io/steposaurus/run.sh),
[`run.ps1`](https://simplesaurus.github.io/steposaurus/run.ps1) and
[`runner.py`](https://simplesaurus.github.io/steposaurus/runner.py). They're
published from the [public repository](https://github.com/simplesaurus/steposaurus),
and a check after each publish confirms that the site serves exactly
what's in it.

## What stays on your computer

- The page is served only to your own computer (`127.0.0.1`), and every
  request needs a random key, so other websites and other computers can't
  use it.
- Your data never leaves the computer. Steposaurus sends nothing anywhere;
  the internet is used only to download Steposaurus and packages.
- Photo upload from a phone works over your local network only, with its
  own random key, and only while you have the QR code open.

## Packages

Python steps can name packages to install from PyPI. Only plain names and
versions are accepted, not web addresses or `pip` options, so a pipeline
can't install from somewhere you can't see. Packages are installed into
`.steposaurus`, not into your computer's Python.
