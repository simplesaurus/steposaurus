# App integrations

Each file here teaches Steposaurus to use one app: which bold phrases a
pipeline can write to call it, what it takes and makes, how to call it, and how
to get it. A file is a [CWL](https://www.commonwl.org/user_guide/)
`CommandLineTool`, so it is checked by CWL's own validator and works in other
CWL runners, plus a few `stego:` fields for what CWL doesn't cover.

A lab's own apps (in-house or proprietary tools) go in the same format in the
`apps/` folder of the lab's pack, which can be a private repository.

## Adding one

1. Copy [`fastp.cwl`](fastp.cwl) to `apps/<app>.cwl`.
2. Describe the command in plain CWL: `baseCommand`, `arguments`, and
   `inputs` and `outputs`, each with a `label` (it's what the form and the
   results page show). Give files an [EDAM](https://edamontology.org) `format`
   where one exists, so the runner can check a file is the right kind before
   it runs.
3. Add the `stego:` fields below.
4. Check it:

   ```
   uvx --from cwltool cwltool --validate apps/<app>.cwl
   uvx --with pyyaml python tools/check_apps.py apps/*.cwl
   ```

5. Open a pull request. CI runs both checks.

## The stego: fields

Declare the namespace at the top:

```yaml
$namespaces:
  stego: https://simplesaurus.github.io/steposaurus/ns#
```

**`stego:phrases`** (required): what pipelines write, in bold, to use the app.
Name the lab work, not the software operation ("Trim the reads", not "Run
fastp"). A phrase can't be used by two apps.

**`stego:install`** (required): ways to get the app, tried in order. Each entry
has exactly one of:

| Key | Gets it from | Example |
|---|---|---|
| `conda` | conda-forge or Bioconda, through the runner's own conda | `conda: bioconda::fastp` |
| `pip` | PyPI, into the pipeline's Python | `pip: <package>==<version>` |
| `winget` | Windows Package Manager | `winget: <package id>` |
| `brew`, `brew-cask` | Homebrew on a Mac | `brew-cask: <name>` |
| `download` | a file to download and unpack; needs `sha256` | `download: <url>`, `sha256: <hash>` |
| `guided` | nothing: shows the person what to do, for apps that need a licence or admin rights | `guided: Ask IT to install MATLAB R2025b`, `url: <page>` |

An entry can add `system: windows`, `mac` or `linux` (or a list) when it only
works on some systems; with none it is for all three. A system with no entry
is shown as unsupported before the run starts. Pin the version wherever the
installer allows, and give the same version in CWL's `SoftwareRequirement`.

**`stego:find`** (optional): how to find an app that's already installed.
`version:` is a command that prints its version; `windows:`, `mac:`, `linux:`
list paths where it's usually installed.

## What the runner doesn't support

The runner works on a PC with nothing installed, so it reads a subset of CWL:
no JavaScript expressions (`InlineJavascriptRequirement`), no containers
(`DockerRequirement`), no shell command lines (`ShellCommandRequirement`). CWL parameter references such as
`$(inputs.reads.nameroot)` need no JavaScript and will be supported. (Running apps isn't written yet: the runner only finds and reads pipeline files so far.)
