#!/bin/sh
# steposaurus bootstrap for Mac and Linux.
#
# A pipeline file's copy line runs this:
#   (curl -LsSf <base>/run.sh || wget -qO- <base>/run.sh ) | sh -s -- <pipeline-id>
#
# It needs nothing installed beyond curl or wget. The first time, it puts uv
# (https://docs.astral.sh/uv/) and a copy of Python in ~/.steposaurus: no admin
# rights, nothing else on the computer is changed. Then it fetches the latest
# runner and starts it with the pipeline's id; the runner finds the .md file.
#
# Everything is inside main(), called on the last line, so a download cut off
# half way runs nothing.

main() {
  set -eu
  id="${1:-}"
  base="${STEPOSAURUS_BASE:-https://simplesaurus.github.io/steposaurus}"
  home="${STEPOSAURUS_HOME:-$HOME/.steposaurus}"
  uv_version="0.12.5"
  python_version="3.12"

  if [ -z "$id" ]; then
    echo "steposaurus: no pipeline id. Copy the whole line from the top of the pipeline file." >&2
    exit 2
  fi

  mkdir -p "$home/bin"

  if [ ! -x "$home/bin/uv" ]; then
    echo "First run on this computer: setting up (once, about a minute)..."
    fetch "https://astral.sh/uv/$uv_version/install.sh" "$home/uv-install.sh"
    # Its output (wget's is long) is shown only if it fails.
    if ! UV_UNMANAGED_INSTALL="$home/bin" sh "$home/uv-install.sh" --quiet >"$home/setup.log" 2>&1; then
      cat "$home/setup.log" >&2
      echo "steposaurus: setting up uv failed (see above)." >&2
      exit 1
    fi
    rm -f "$home/uv-install.sh" "$home/setup.log"
  fi

  # The latest runner; offline, the copy from last time.
  if fetch "$base/runner.py" "$home/runner.py.new" 2>/dev/null; then
    mv "$home/runner.py.new" "$home/runner.py"
  elif [ -f "$home/runner.py" ]; then
    rm -f "$home/runner.py.new"
    echo "(Offline: using the runner from last time.)"
  else
    echo "steposaurus: couldn't download the runner from $base. Are you connected to the internet?" >&2
    exit 1
  fi

  export UV_PYTHON_INSTALL_DIR="$home/python"
  export UV_CACHE_DIR="$home/cache"
  set -- "$home/bin/uv" run --quiet --no-project --managed-python \
    --python "$python_version" "$home/runner.py" "$id"

  # This script arrives on standard input, so give the runner the keyboard
  # back for its questions (when there is one).
  if (: </dev/tty) 2>/dev/null; then
    exec "$@" </dev/tty
  else
    exec "$@"
  fi
}

fetch() {
  # A local folder as the base (for testing): STEPOSAURUS_BASE=/path/to/site
  case "$1" in
    file://*) cp "${1#file://}" "$2"; return ;;
    /*) cp "$1" "$2"; return ;;
  esac
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 2 "$1" -o "$2"
  elif command -v wget >/dev/null 2>&1; then
    wget -q "$1" -O "$2"
  else
    echo "steposaurus: this computer has neither curl nor wget to download with." >&2
    return 1
  fi
}

main "$@"
