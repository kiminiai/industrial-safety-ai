param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$PrivateConfig,
    [Parameter(Mandatory=$true)][string]$Corpus,
    [Parameter(Mandatory=$true)][string]$ModelKeyFile,
    [Parameter(Mandatory=$true)][string]$RuntimeDirectory,
    [Parameter(Mandatory=$true)][string]$TeamHost,
    [Parameter(Mandatory=$true)][string[]]$ApprovedUsers,
    [string]$ModelEndpoint='http://127.0.0.1:8052/v1/chat/completions',
    [string]$ModelAlias='tbm-qwen'
)
$ErrorActionPreference='Stop'
$tbmRoot=$PSScriptRoot
$repoRoot=Split-Path $tbmRoot -Parent
if ($ModelEndpoint -notmatch '^http://127\.0\.0\.1:805[24]/v1/chat/completions$') { throw 'Use an isolated local TBM model port.' }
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
$env:TBM_MVP_DB_NAME='tbm_reference_mvp_1116'
$env:TBM_MVP_PORT='8051'
$env:TBM_MVP_MODEL_ALIAS=$ModelAlias
$env:TBM_MVP_MODEL_ENDPOINT=$ModelEndpoint
$env:TBM_TEAM_HOST=$TeamHost
$env:TBM_TEAM_USERS=($ApprovedUsers -join ',').ToLowerInvariant()
$env:PYTHONUTF8='1'
$stdout=Join-Path $RuntimeDirectory 'tbm-api.stdout.log'
$stderr=Join-Path $RuntimeDirectory 'tbm-api.stderr.log'
$process=Start-Process -FilePath (Resolve-Path -LiteralPath $Python).Path -ArgumentList @('"'+(Join-Path $tbmRoot 'run.py')+'"') -WorkingDirectory $repoRoot -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
for ($attempt=0; $attempt -lt 20; $attempt++) {
    try {
        $status=Invoke-RestMethod -Uri 'http://127.0.0.1:8051/api/status' -TimeoutSec 2
        if ($status.database -eq 'mysql' -and $status.intake_prompt_version -eq 'tbm-condition-dialogue-v2' -and $status.model -eq $ModelAlias -and $status.education_prompt_version -eq 'tbm-rag-composition-v14-source-coverage') {
            $listener=Get-NetTCPConnection -LocalPort 8051 -State Listen
            $actual=Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
            if (-not $actual.CommandLine.Contains((Join-Path $tbmRoot 'run.py'))) { throw 'TBM listener command mismatch.' }
            $listener.OwningProcess | Set-Content -LiteralPath (Join-Path $RuntimeDirectory 'tbm-api.pid')
            Write-Output ('TBM API ready: '+$status.intake_prompt_version+' / '+$status.runtime_code_sha256.Substring(0,12))
            exit 0
        }
    } catch { Start-Sleep -Milliseconds 300 }
}
throw 'TBM startup did not finish. Inspect only the TBM log files.'
