$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path

if ($env:AUTOREG_PYTHON) {
    $py = $env:AUTOREG_PYTHON
    & $py "$dir\scripts\autoreg.py" @args
    exit $LASTEXITCODE
}

$pyLauncher = Get-Command py -ErrorAction SilentlyContinue
if ($pyLauncher) {
    & $pyLauncher.Source -3 "$dir\scripts\autoreg.py" @args
    exit $LASTEXITCODE
}

$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if ($pyCmd) {
    & $pyCmd.Source "$dir\scripts\autoreg.py" @args
    exit $LASTEXITCODE
}

$localCandidates = @(Get-ChildItem -Path "$env:LOCALAPPDATA\Programs\Python\Python*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending)
if ($localCandidates.Count -gt 0) {
    & $localCandidates[0].FullName "$dir\scripts\autoreg.py" @args
    exit $LASTEXITCODE
}

Write-Error "autoreg: python not found; set AUTOREG_PYTHON"
exit 127
