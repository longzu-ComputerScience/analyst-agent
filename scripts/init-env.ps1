$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $projectRoot '.env'
$examplePath = Join-Path $projectRoot '.env.example'

if (Test-Path -LiteralPath $envPath) {
    Write-Output '.env already exists; no passwords were changed.'
    exit 0
}

$generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try {
    $lines = foreach ($line in [System.IO.File]::ReadAllLines($examplePath)) {
        if ($line -match '^((?!DEMO_)[A-Z_]+_PASSWORD)=$') {
            $key = $Matches[1]
            $bytes = New-Object byte[] 24
            $generator.GetBytes($bytes)
            $password = -join ($bytes | ForEach-Object { $_.ToString('x2') })
            '{0}={1}' -f $key, $password
        } else {
            $line
        }
    }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    # CreateNew prevents overwriting credentials if another process created .env.
    $stream = [System.IO.File]::Open($envPath, [System.IO.FileMode]::CreateNew)
    try {
        $content = $utf8.GetBytes(($lines -join "`n") + "`n")
        $stream.Write($content, 0, $content.Length)
    } finally {
        $stream.Dispose()
    }
} finally {
    $generator.Dispose()
}

Write-Output 'Created local .env with independent random passwords. Values were not printed.'
Write-Output 'ALL_PASSWORD is for demo application users only; individual demo passwords are left empty.'
Write-Output 'Next: docker compose config --quiet'
Write-Output 'Then: docker compose up -d --wait'
