# What happens when you paste the line

The copy line looks long, but it does three simple things.

```
(curl -LsSf https://simplesaurus.github.io/steposaurus/run.sh || wget -qO- https://simplesaurus.github.io/steposaurus/run.sh ) | sh -s -- qfgar34do3
```

1. **It downloads a short setup script**, [`run.sh`](https://simplesaurus.github.io/steposaurus/run.sh)
   (or [`run.ps1`](https://simplesaurus.github.io/steposaurus/run.ps1) on
   Windows), with whichever download tool the computer has.
2. **The script installs [uv](https://docs.astral.sh/uv/)**, a tool that
   manages Python, into `.steposaurus` in your home folder, if it isn't
   there already. uv then fetches a private copy of Python. Nothing outside
   `.steposaurus` is touched, and no administrator rights are needed.
3. **It runs the runner** ([`runner.py`](https://simplesaurus.github.io/steposaurus/runner.py))
   with the pipeline's id, `qfgar34do3`. The runner looks through your
   Downloads, Desktop and Documents, then the rest of your home folder,
   for the `.md` file with that id in it. If there are several copies, it
   uses the one changed last.

The runner then installs the published version of Steposaurus (once for
each new version), and opens the page.

## The page

The page is served by Steposaurus on your own computer, at an address
only your computer can reach (`127.0.0.1`), with a random key in the
address. Nothing you choose or see in it goes over the internet.

When you run the pipeline, the work is done by a separate process, in an
environment with the packages the pipeline needs. If that process crashes,
for example running out of memory on a huge image, the page stays up and
says what happened.

```
terminal window ─ runner ─ page server ─── your browser
                               │
                               └── run process ─ actions, Python steps, apps
```

## Environments

Different pipelines need different packages: an ELISA needs curve
fitting, colony counting needs image analysis. Steposaurus keeps an
environment for each combination, in `.steposaurus/envs`, made the first
time a pipeline needs it. Each package's exact version is fixed by the
published release, so the same pipeline gives the same numbers on every
computer.

## Offline

Once a pipeline has run, its line works without the internet: the runner
uses the copy of Steposaurus and the environments it already has.

## The pipeline file is the program

Nothing about the pipeline is stored anywhere else. What runs is what the
file says, and each run's folder keeps a copy of the file
(`pipeline.txt`) beside the results and a record of the versions used
(`run.json`). To see how a result was made, even years later, open those
two files.
