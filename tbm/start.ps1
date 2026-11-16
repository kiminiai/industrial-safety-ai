param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$PrivateConfig,
    [Parameter(Mandatory=$true)][string]$Corpus,
    [Parameter(Mandatory=$true)][string]$ModelKeyFile,
    [Parameter(Mandatory=$true)][string]$RuntimeDirectory,
    [Parameter(Mandatory=$true)][string]$TeamHost,
    [Parameter(Mandatory=$true)][string[]]$ApprovedUsers
)
$ErrorActionPreference='Stop'
$tbmRoot=$PSScriptRoot
$repoRoot=Split-Path $tbmRoot -Parent
if ($TeamHost -notmatch '^[a-z0-9-]+\.[a-z0-9-]+\.ts\.net:8443$') { throw 'Use the private TBM host on 8443.' }
foreach ($file in @($Python,$PrivateConfig,$Corpus,$ModelKeyFile)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw 'A required TBM runtime file is missing.' }
}
if (Get-NetTCPConnection -LocalPort 8051 -State Listen -ErrorAction SilentlyContinue) {
    throw '8051 is already running. Inspect the existing TBM process; do not stop another service.'
}
New-Item -ItemType Directory -Force -Path $RuntimeDirectory | Out-Null
$env:TBM_MVP_PRIVATE_CONFIG=(Resolve-Path -LiteralPath $PrivateConfig).Path
$env:TBM_MVP_CORPUS=(Resolve-Path -LiteralPath $Corpus).Path
$env:TBM_MVP_MODEL_KEY_FILE=(Resolve-Path -LiteralPath $ModelKeyFile).Path
$env:TBM_TEAM_HOST=$TeamHost
$env:TBM_TEAM_USERS=($ApprovedUsers -join ',').ToLowerInvariant()
$env:PYTHONUTF8='1'
$stdout=Join-Path $RuntimeDirectory 'tbm-api.stdout.log'
$stderr=Join-Path $RuntimeDirectory 'tbm-api.stderr.log'
$process=Start-Process -FilePath (Resolve-Path -LiteralPath $Python).Path -ArgumentList @('"'+(Join-Path $tbmRoot 'run.py')+'"') -WorkingDirectory $repoRoot -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
$process.Id | Set-Content -LiteralPath (Join-Path $RuntimeDirectory 'tbm-api.pid')
for ($attempt=0; $attempt -lt 20; $attempt++) {
    try {
        $status=Invoke-RestMethod -Uri 'http://127.0.0.1:8051/api/status' -TimeoutSec 2
        if ($status.database -eq 'mysql') { Write-Output 'TBM API ready on loopback 8051; private sharing can be configured separately.'; exit 0 }
    } catch { Start-Sleep -Milliseconds 300 }
}
throw 'TBM startup did not finish. Inspect only the TBM log files.'
