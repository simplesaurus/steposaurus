# steposaurus bootstrap for Windows.
#
# A pipeline file's copy line runs this (it works pasted into PowerShell,
# Command Prompt, or the Win+R box, since it has no $ for a shell to take):
#   powershell -NoProfile -ExecutionPolicy Bypass -c "irm <base>/run.ps1 | iex; steposaurus <pipeline-id>"
#
# It needs nothing installed. The first time, it puts uv
# (https://docs.astral.sh/uv/) and a copy of Python in %USERPROFILE%\.steposaurus:
# no admin rights, nothing else on the computer is changed. Then it fetches
# the latest runner and starts it with the pipeline's id; the runner finds the
# .md file.
#
# This file only defines the function `steposaurus`; the copy line calls it.

function steposaurus {
  param([string]$Id)

  $ErrorActionPreference = 'Stop'
  $ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is slow with its progress bar
  # Windows PowerShell 5 may default to old TLS versions.
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

  $base = if ($env:STEPOSAURUS_BASE) { $env:STEPOSAURUS_BASE } else { 'https://simplesaurus.github.io/steposaurus' }
  $userHome = if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }
  $root = if ($env:STEPOSAURUS_HOME) { $env:STEPOSAURUS_HOME } else { Join-Path $userHome '.steposaurus' }
  $uvVersion = '0.12.5'
  $pythonVersion = '3.12'
  $onWindows = ($PSVersionTable.PSVersion.Major -lt 6) -or $IsWindows

  if (-not $Id) {
    Write-Host 'steposaurus: no pipeline id. Copy the whole line from the top of the pipeline file.' -ForegroundColor Red
    return
  }

  $bin = Join-Path $root 'bin'
  New-Item -ItemType Directory -Force -Path $bin | Out-Null
  $uv = Join-Path $bin $(if ($onWindows) { 'uv.exe' } else { 'uv' })

  if (-not (Test-Path $uv)) {
    Write-Host 'First run on this computer: setting up (once, about a minute)...'
    $installer = Join-Path $root 'uv-install.ps1'
    Invoke-WebRequest -UseBasicParsing "https://astral.sh/uv/$uvVersion/install.ps1" -OutFile $installer
    # In its own process, so the installer's `exit` can't close this window.
    $env:UV_UNMANAGED_INSTALL = $bin
    $env:UV_PRINT_QUIET = '1'
    & powershell -NoProfile -ExecutionPolicy Bypass -File $installer
    Remove-Item Env:UV_UNMANAGED_INSTALL, Env:UV_PRINT_QUIET -ErrorAction SilentlyContinue
    Remove-Item $installer -ErrorAction SilentlyContinue
    if (-not (Test-Path $uv)) {
      Write-Host 'steposaurus: setting up uv failed (see above).' -ForegroundColor Red
      return
    }
  }

  # The latest runner; offline, the copy from last time.
  $runner = Join-Path $root 'runner.py'
  try {
    Invoke-WebRequest -UseBasicParsing "$base/runner.py" -OutFile "$runner.new"
    Move-Item -Force "$runner.new" $runner
  } catch {
    Remove-Item "$runner.new" -ErrorAction SilentlyContinue
    if (Test-Path $runner) {
      Write-Host '(Offline: using the runner from last time.)'
    } else {
      Write-Host "steposaurus: couldn't download the runner from $base. Are you connected to the internet?" -ForegroundColor Red
      return
    }
  }

  $env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'python'
  $env:UV_CACHE_DIR = Join-Path $root 'cache'
  & $uv run --quiet --no-project --managed-python --python $pythonVersion $runner $Id
}
