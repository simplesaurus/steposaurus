# Run your first pipeline

In this tutorial you'll work out the protein concentration of three samples
from an ELISA plate, using example files. It takes about ten minutes,
most of it the first-time setup. By the end you'll have run a pipeline,
checked a result while it ran, and found the results folder.

You need a computer running Windows, macOS or Linux, and an internet
connection for the first run. You don't need administrator rights.

## 1. Download the example

Download [elisa-example.zip](../examples/files/elisa-example.zip) and
unzip it into your **Downloads** or **Documents** folder. It holds three files:

| File | What it is |
|---|---|
| `elisa.md` | the pipeline |
| `reading.xlsx` | a plate reader's export: the absorbance of each well at 450 nm |
| `plate-map.csv` | which wells hold standards, blanks and samples |

Open `elisa.md` in any text editor, or in a Markdown app like
Simplesaurus or Obsidian. It reads as a short protocol: what you'll need,
then each step in a sentence or two.

## 2. Paste the line for your computer

Near the top of `elisa.md` there's a line for each kind of computer.
Copy the one for yours.

=== "Windows"

    Open the Start menu, type `PowerShell`, and open it. Paste the line
    (right-click pastes) and press ++enter++.

=== "Mac"

    Open the **Terminal** app (in Applications → Utilities). Paste the
    line with ++cmd+v++ and press ++enter++.

=== "Linux"

    Open a terminal. Paste the line with ++ctrl+shift+v++ and press
    ++enter++.

The first time, Steposaurus downloads what it needs into a folder called
`.steposaurus` in your home folder. This takes about a minute. Then it
finds `elisa.md` by itself and opens a page in your web browser.

!!! note "Keep the terminal window open"
    The page works only while the window you pasted into is open. The
    window also shows what the run is doing, line by line.

## 3. Allow the pipeline

The first time a pipeline runs on a computer, the page shows what it does
before anything runs: its steps, the software it needs, and what it can
read and write.

![The page before a pipeline is allowed](../images/allow.png)

This one needs a curve-fitting package. Click **Allow and continue**. The
package is installed into the `.steposaurus` folder, so nothing else on the
computer changes. You won't be asked again unless the file changes.

## 4. Choose the inputs

The **Setup** tab asks for what the pipeline needs.

1. Next to *the plate reader's export*, click **Browse...** and choose
   `reading.xlsx`.
2. Next to *which wells are standards, blanks and samples*, choose
   `plate-map.csv`.
3. Leave the units as they are.

The **Items** list fills in: one row for each well with a reading. You
could untick a well to leave it out, but leave them all ticked this time.

![The setup screen with the inputs chosen](../images/setup.png)

Click **Run**.

## 5. Check the standard curve

The run stops after fitting the standard curve and asks
*Does the curve look right?*, showing the curve and the standards.

![The run waiting for the curve to be checked](../images/check.png)

The points should sit on the line. Click **Yes, continue**. If they
didn't, you'd click **No, stop the run** and look at the plate.

## 6. Look at the results

The **Results** tab opens when the run finishes. It shows the
concentration of each sample, and *How the run went*: the time each step
took and how many rows went in and out.

![The results screen](../images/results.png)

Sample S3 is flagged *outside the standards' range*: its reading is above
the highest standard, so its number can't be trusted. The pipeline marks
it rather than leaving it out, so you can see it.

Click **Open results folder**. It's in a `results` folder next to the
pipeline, named with the date and time of the run, and holds:

- `concentrations.xlsx`, the table you saw;
- `standard-curve.png`, the curve you checked;
- `run.json`, a record of the run: inputs, versions, times, and who ran it;
- `pipeline.txt`, the pipeline exactly as it was run.

## What you did

You ran a pipeline without installing anything, checked a result
part-way, and got a results folder that records exactly how it was made.
Running it again tomorrow makes a new folder beside this one.

Next, [write your own pipeline](first-pipeline.md), or read
[how this pipeline is written](../examples/elisa.md).
