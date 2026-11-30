param(
    [string]$Python = 'python',
    [int]$Port = 8765
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    if (!(Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
        & $Python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python virtual environment.' }
    }
    & '.venv/Scripts/python.exe' -m buzz_brain.server --port $Port
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
