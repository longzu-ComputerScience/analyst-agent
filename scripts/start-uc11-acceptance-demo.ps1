$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '_local/venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Backend virtual environment not found at $python. See docs/guide/BACKEND.md."
}

# Keep these overrides scoped to the API and worker launched for this demo.
$previous = @{
    UC11_COVERAGE_START = $env:UC11_COVERAGE_START
    UC11_DATA_CUTOFF = $env:UC11_DATA_CUTOFF
    UC11_NARRATION = $env:UC11_NARRATION
    MCP_EXECUTOR_ENABLED = $env:MCP_EXECUTOR_ENABLED
}
Push-Location -LiteralPath $repo
try {
    $env:UC11_COVERAGE_START = '2025-01-06'
    $env:UC11_DATA_CUTOFF = '2026-08-05'
    $env:UC11_NARRATION = 'model'
    $env:MCP_EXECUTOR_ENABLED = 'true'
    Write-Host 'UC11 acceptance demo: 06/01/2025 - 05/08/2026 (inclusive).'
    & $python -m analytics_backend.dev
    $backendExitCode = $LASTEXITCODE
} finally {
    foreach ($name in $previous.Keys) {
        if ($null -eq $previous[$name]) {
            Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
        } else {
            Set-Item -LiteralPath "Env:$name" -Value $previous[$name]
        }
    }
    Pop-Location
}
exit $backendExitCode
