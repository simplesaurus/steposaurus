# Fix a problem

## Starting

**The terminal says *Couldn't find the pipeline file on this computer*.**
Steposaurus looks for the `.md` file in Downloads, Desktop and Documents
first, then the rest of your home folder, then USB sticks and network
drives. Save the file into one of those and paste the line again. A file
only in OneDrive or iCloud, not downloaded to the computer, can't be found.

**The terminal shows `∙`, `>` or `quote>` and waits.**
Part of the line is missing. Press ++ctrl+c++, then copy the whole line
again: from `powershell` or `(curl` to the end.

**The first run is slow, or fails while *getting the program ready*.**
The first run downloads about 200 MB: Python and the packages the
pipeline needs. On a slow or filtered network
(some university and hospital networks block downloads from scripts) it
can fail. Try another network once; after that, runs work offline.

**The page says *Not connected*, or *This page has closed*.**
The terminal window was closed. Paste the line again: the page remembers
the inputs you chose.

## Before the run

**The page lists *Problems*.**
The pipeline file has a mistake, and each message says which line and
what's wrong. If you didn't write the pipeline, send the messages to
whoever did.

**The Items list says some files were *left out* because their names don't
fit.**
The pipeline expects names like `plate07.jpg`. Rename the files, or ask
the pipeline's author to change its `names:` setting.

**Run stays greyed out.**
An input that has no default still needs a value.

## During the run

**An item failed.**
The page shows the error and offers **Try again**, **Leave out** or
**End run here**. See [Leave items out](leave-out.md).

**The run stopped with *The run stopped unexpectedly*.**
The computer may have run out of memory, which happens with very large
images. Close other programs and run it again. **Full details** shows
what Steposaurus last printed, for whoever looks after it.

**It's slow.**
The run screen shows the speed and the time left for each step. Photo and
image steps take about a second for each large picture. Runs on a laptop
on battery power can be much slower.

## After the run

**Where are the results?**
In a `results` folder next to the pipeline file, unless you chose another
output folder. Each run has its own folder, named with its date and time.
**Open results folder** on the results screen opens it.

**Something was left out and I don't know why.**
Open `left-out.csv` in the run's folder: it lists each item left out, the
step, and the reason.

## Still stuck

Open an issue on [GitHub](https://github.com/simplesaurus/steposaurus/issues)
with what you did, what you expected, and what the terminal and page said.
Attach the run's `run.json` if there is one. It holds the settings, file
names and versions used, not the data inside your files.
