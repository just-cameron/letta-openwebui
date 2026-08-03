$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RootDir = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $RootDir ".env"
$SecretsDir = Join-Path $RootDir ".secrets"
$TokenFile = Join-Path $SecretsDir "app-server-token"

foreach ($CommandName in @("docker", "letta")) {
    if (-not (Get-Command $CommandName -ErrorAction SilentlyContinue)) {
        throw "Missing required command: $CommandName"
    }
}

docker compose version | Out-Null

if ((Test-Path $EnvFile) -or (Test-Path $TokenFile)) {
    throw "Setup already exists. Remove .env and .secrets to regenerate it."
}

function New-HexSecret {
    $Bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Fill($Bytes)
    return (($Bytes | ForEach-Object { $_.ToString("x2") }) -join "")
}

New-Item -ItemType Directory -Path $SecretsDir -Force | Out-Null
$AppServerToken = New-HexSecret
$WebUISecretKey = New-HexSecret

[IO.File]::WriteAllText($TokenFile, "$AppServerToken`n")
[IO.File]::WriteAllText($EnvFile, @"
APP_SERVER_TOKEN=$AppServerToken
WEBUI_SECRET_KEY=$WebUISecretKey
OPENWEBUI_HOST=127.0.0.1
OPENWEBUI_PORT=3000
OPENWEBUI_IMAGE=ghcr.io/open-webui/open-webui:v0.11.0
WEBUI_AUTH=False
ENABLE_SIGNUP=False
"@)

Write-Host @"
Setup complete.

Next:
  Terminal 1: .\scripts\start-letta.ps1
  Terminal 2: docker compose up -d
  Verify:     .\scripts\verify.ps1
  Open:       http://localhost:3000
"@
