param([int]$Port = 8427, [switch]$SkipSetup)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Assert-OrbitCommand { if ($LASTEXITCODE -ne 0) { throw "Orbit command failed with exit code $LASTEXITCODE" } }
if (-not $SkipSetup) {
    uv sync --locked --python 3.12
    Assert-OrbitCommand
    uv run --no-sync playwright install chromium
    Assert-OrbitCommand
    Push-Location web
    try {
        pnpm install --frozen-lockfile
        Assert-OrbitCommand
        pnpm build
        Assert-OrbitCommand
    } finally { Pop-Location }
}
uv run --no-sync python -m orbit --port $Port
Assert-OrbitCommand
