#!/bin/sh
# Puts the steposaurus package into site/, for copy lines to run:
#   site/package.json               what the runner reads first
#   site/pkg/<commit>/*.whl         the package
#   site/pkg/<commit>/constraints.txt, apps/*.cwl
# Each commit gets its own folder, so a cached download is never stale.
set -eu
cd "$(dirname "$0")/.."
sha=$(git rev-parse --short=12 HEAD)
out=site/pkg/$sha
rm -rf site/pkg site/package.json
mkdir -p "$out/apps"
uv build -q --wheel -o "$out"
rm -f "$out/.gitignore"
cp src/steposaurus/constraints.txt "$out/"
cp apps/*.cwl "$out/apps/"
uv run -q --no-project python - "$out" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
rel = lambda p: p.relative_to("site").as_posix()
wheel = next(out.glob("*.whl"))
info = {"version": wheel.name.split("-")[1], "wheel": rel(wheel), "constraints": rel(out / "constraints.txt"),
        "apps": [rel(p) for p in sorted((out / "apps").glob("*.cwl"))]}
Path("site/package.json").write_text(json.dumps(info, indent=1) + "\n")
print(json.dumps(info))
PY
