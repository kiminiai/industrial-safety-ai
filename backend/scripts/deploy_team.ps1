# Run on the existing Windows team host, using its existing private runtime directory.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$RuntimeDir,
    [switch]$InspectOnly,
    [switch]$BackendOnly
)
$ErrorActionPreference = 'Stop'

function Read-Git([string]$Directory, [string[]]$Arguments) {
    $result = & git -C $Directory @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Git failed in $Directory" }
    return ($result -join "`n").Trim()
}

function Confirm-Checkout([string]$Directory, [string]$Branch) {
    if ((Read-Git $Directory @('branch','--show-current')) -ne $Branch) { throw "Expected $Branch in $Directory" }
    if ((Read-Git $Directory @('status','--porcelain'))) { throw "Uncommitted changes in $Directory" }
    $remote = Read-Git $Directory @('remote','get-url','origin')
    if ($remote -notmatch '^(https://github\.com/|git@github\.com:)kiminiai/industrail-safety-ai(\.git)?$') {
        throw "Unexpected origin in $Directory"
    }
}

function Find-ManagedListener([string]$Name, [int]$Port, [string]$CommandPattern) {
    $listeners = @(Get-NetTCPConnection -State Listen | Where-Object LocalPort -EQ $Port)
    if (!$listeners.Count) { return }
    if ($listeners.Count -ne 1 -or $listeners[0].LocalAddress -ne '127.0.0.1') { throw "Unexpected bind for $Name" }
    $idFile = Join-Path $RuntimeDir "$Name.pid"
    if (!(Test-Path -LiteralPath $idFile -PathType Leaf)) { throw "Identify the owner of $Name before restarting it." }
    $recorded = [int](Get-Content -Raw -LiteralPath $idFile)
    $ownerId = $listeners[0].OwningProcess
    $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$ownerId"
    if (!$owner -or $owner.Name -notmatch '^python(w)?\.exe$' -or $owner.CommandLine -notmatch $CommandPattern) {
        throw "Unexpected process listening on $Port"
    }
    if ($recorded -ne $ownerId) {
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$recorded"
        if ($owner.ParentProcessId -ne $recorded -or !$parent -or $parent.CommandLine -notmatch $CommandPattern) {
            throw "Runtime PID disagrees with the listener on $Port"
        }
    }
    return Get-Process -Id $ownerId
}

$RuntimeDir = (Resolve-Path -LiteralPath $RuntimeDir).Path
$paths = Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $RuntimeDir 'runtime-paths.json') | ConvertFrom-Json
$team = Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $RuntimeDir 'team-server.json') | ConvertFrom-Json
$backend = (Resolve-Path -LiteralPath $paths.backend_path).Path
$frontend = (Resolve-Path -LiteralPath $paths.frontend_path).Path
if ($backend -ne (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path) { throw 'Use the deployment script from the configured backend checkout.' }
if ([IO.Path]::GetFullPath($team.frontend_dist) -ne [IO.Path]::Combine($frontend,'dist')) { throw 'Configured gateway dist differs from the frontend build output.' }
$tailscale = (Get-Command tailscale.exe).Source
$tail = & $tailscale status --json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$tail.Self.DNSName -or $tail.BackendState -ne 'Running') {
    throw 'Cannot read an active Tailscale identity on this device.'
}
$origin = "https://" + $tail.Self.DNSName.TrimEnd('.')
if ($team.public_origin.TrimEnd('/') -ne $origin) {
    throw 'This device is not the configured online team HTTPS host.'
}
$serve = & $tailscale serve status --json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$serve.Web) { throw 'Cannot read an existing HTTPS Serve mapping.' }
$port = if ($team.gateway_port) { [int]$team.gateway_port } else { 8040 }
if ($port -lt 1024 -or $port -gt 65535 -or $port -in 3307,5173,8000,8001 -or
    $team.api_origin.TrimEnd('/') -ne 'http://127.0.0.1:8000') { throw 'Unexpected team gateway or API port.' }
$web = $serve.Web.PSObject.Properties[([uri]$origin).Host + ':443']
if (!$web -or !$web.Value.Handlers.'/'.Proxy -or $web.Value.Handlers.'/'.Proxy.TrimEnd('/') -ne "http://127.0.0.1:$port") {
    throw 'The existing HTTPS Serve mapping does not point at the configured gateway.'
}
$backBranch = 'integration/safemate-handoff-1111'
$frontBranch = 'integration/safemate-ui-1111'
$storeHost = $paths.runtime_profile -eq 'store'
if ($BackendOnly -and !$storeHost) { throw 'Backend-only rollout currently requires the store runtime profile.' }
Confirm-Checkout $backend $backBranch
Confirm-Checkout $frontend $frontBranch
$services = @(
    @{Name='team-gateway'; Port=$port; Pattern='-m\s+scripts\.team_gateway\s+--config'},
    @{Name='api'; Port=8000; Pattern='-m\s+uvicorn\s+app\.main:create_app\s+--factory'}
)
if (!$storeHost) { $services += @{Name='model-python'; Port=8001; Pattern='[\\/]scripts[\\/]local_model_server\.py'} }
foreach ($s in $services) {
    $p = Find-ManagedListener $s.Name $s.Port $s.Pattern
    Write-Host "$($s.Name) port $($s.Port) $(if ($p) {'managed'} else {'not listening'})"
}
if ($InspectOnly) { Write-Host 'Inspection complete. No files or processes changed.'; return }

# Bootstrap this script with a fast-forward backend pull before launching it.
$remoteBack = ((Read-Git $backend @('ls-remote','--heads','origin',"refs/heads/$backBranch")) -split '\s+')[0]
if ((Read-Git $backend @('rev-parse','HEAD')) -ne $remoteBack) { throw "Pull $backBranch with --ff-only and rerun this script." }
if (!$BackendOnly) {
Read-Git $frontend @('pull','--ff-only','--no-tags','origin',$frontBranch) | Write-Host
if ((Read-Git $frontend @('rev-parse','HEAD')) -ne (Read-Git $frontend @('rev-parse','FETCH_HEAD'))) {
    throw 'The frontend checkout is ahead of the approved remote branch.'
}
$vite = Join-Path $frontend 'node_modules/vite/bin/vite.js'
$stage = Join-Path $RuntimeDir ('release-build-' + [guid]::NewGuid().ToString('N'))
Push-Location -LiteralPath $frontend
try {
    & node $vite build --outDir $stage
    if ($LASTEXITCODE -ne 0) { throw 'Staged frontend build failed; running services have not been stopped.' }
} finally {
    Pop-Location
    if (Test-Path -LiteralPath $stage) {
        $built = Get-Item -LiteralPath $stage
        if ($built.Parent.FullName -ne $RuntimeDir -or $built.Name -notmatch '^release-build-[a-f0-9]{32}$' -or
            $built.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {
            throw 'Unexpected staging directory; leaving it in place.'
        }
        Remove-Item -LiteralPath $built.FullName -Recurse -Force
    }
}
}
Push-Location -LiteralPath $backend
try {
    if ($BackendOnly) {
        $distBefore = & $paths.backend_python -X utf8 -c "from pathlib import Path; import sys; from app.team_gateway import frontend_build_id; print(frontend_build_id(Path(sys.argv[1]).resolve()))" $team.frontend_dist
        if ($LASTEXITCODE -ne 0 -or $distBefore -notmatch '^[a-f0-9]{64}$') { throw 'Cannot fingerprint the existing frontend build.' }
        & $paths.backend_python -X utf8 -m scripts.team_ops backup --config (Join-Path $RuntimeDir 'store.json')
        if ($LASTEXITCODE -ne 0) { throw 'Backup failed; running services have not been stopped.' }
        if ($paths.access_enabled) {
            $accessBackup = Join-Path $RuntimeDir ('backups/access-' + [guid]::NewGuid().ToString('N') + '.json')
            & $paths.backend_python -X utf8 -m scripts.access_admin backup --private-config (Join-Path $RuntimeDir 'private-config.json') --output $accessBackup
            if ($LASTEXITCODE -ne 0) { throw 'Access DB backup failed; running services have not been stopped.' }
        }
    }
    & $paths.backend_python -c "from app.main import create_app; from app.tbm_adaptation import install_adaptation"
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependency check failed.' }
    # Touch only listeners belonging to the existing launcher; MySQL and Serve keep running.
    foreach ($s in $services) {
        $p = Find-ManagedListener $s.Name $s.Port $s.Pattern
        if ($p) {
            Stop-Process -InputObject $p -ErrorAction Stop
            if (!$p.WaitForExit(15000)) { throw "Timed out stopping $($s.Name)" }
        }
    }
    if ($BackendOnly) { & $paths.backend_python -X utf8 -m scripts.start_team_store --runtime-dir $RuntimeDir }
    elseif ($storeHost) { & $paths.backend_python -m scripts.start_team_store --runtime-dir $RuntimeDir --rebuild }
    else { & $paths.backend_python scripts/start_local_stack.py --runtime-dir $RuntimeDir }
    if ($LASTEXITCODE -ne 0) { throw 'Startup failed. Consult the existing private runtime logs.' }
    if ($BackendOnly) {
        & $paths.backend_python -X utf8 -m scripts.check_team_release --url $origin --served-dist $team.frontend_dist --expected-build $distBefore
    } else {
        & $paths.backend_python -m scripts.check_team_release --url $origin --frontend $frontend
    }
    if ($LASTEXITCODE -ne 0) { throw 'HTTPS release verification failed.' }
    $env:SAFEMATE_TEST_PYTHON = $paths.backend_python
    $workflowOptions = @()
    if ($storeHost -and $paths.search_backend -eq 'disabled') { $workflowOptions += '--awaiting-corpus' }
    & node scripts/check_team_workflow.cjs $origin $frontend (Join-Path $RuntimeDir 'deploy-verifications') @workflowOptions
    if ($LASTEXITCODE -ne 0) { throw 'Browser acceptance failed. See verification.json for the last reached stage.' }
    Write-Host "Team verification passed: $origin"
} finally { Pop-Location }
