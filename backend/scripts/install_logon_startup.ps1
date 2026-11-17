param(
    [Parameter(Mandatory=$true)][string]$RuntimeDirectory,
    [string]$TaskName='SafeMate Main Server',
    [switch]$CheckOnly
)
$ErrorActionPreference='Stop'
if($TaskName -notmatch '^SafeMate [A-Za-z0-9 -]{1,60}$'){throw 'Use a dedicated SafeMate task name'}
$runtime=(Resolve-Path -LiteralPath $RuntimeDirectory).Path
if($runtime -match '["\r\n]'){throw 'Unsupported runtime path'}
$paths=Get-Content -LiteralPath (Join-Path $runtime 'runtime-paths.json') -Raw | ConvertFrom-Json
$backend=(Resolve-Path -LiteralPath $paths.backend_path).Path
$python=(Resolve-Path -LiteralPath $paths.backend_python).Path
$pythonw=Join-Path (Split-Path $python -Parent) 'pythonw.exe'
foreach($file in @($pythonw,(Join-Path $backend 'scripts/start_team_store.py'),(Join-Path $runtime 'team-server.json'),(Join-Path $runtime 'private-config.json'))){
    if(-not(Test-Path -LiteralPath $file -PathType Leaf)){throw 'Required existing runtime file missing'}
}
$ancestor=[IO.DirectoryInfo]$runtime
while($ancestor){
    if(Test-Path -LiteralPath (Join-Path $ancestor.FullName '.git')){throw 'Keep the private runtime outside Git'}
    $ancestor=$ancestor.Parent
}
$arguments='-X utf8 -m scripts.start_team_store --runtime-dir "'+$runtime+'" --log'
$existing=Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if($existing){
    if(-not $existing.Description.StartsWith('SafeMate managed startup v1;') -or $existing.Actions.Count -ne 1 -or
       $existing.Actions[0].Execute -ne $pythonw -or $existing.Actions[0].Arguments -ne $arguments -or
       $existing.Actions[0].WorkingDirectory -ne $backend){
        throw 'Existing task differs; leave it unchanged'
    }
}
if($CheckOnly){
    Write-Output 'Logon startup configuration checked. No task or service was changed.'
    exit 0
}
if($existing){
    $backup=Join-Path $runtime ('startup-task-before-'+[guid]::NewGuid().ToString('N')+'.xml')
    Export-ScheduledTask -TaskName $TaskName | Set-Content -LiteralPath $backup -Encoding utf8
}
$identity=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$action=New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $backend
$trigger=New-ScheduledTaskTrigger -AtLogOn -User $identity
$principal=New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'SafeMate managed startup v1; starts the configured reviewed backend at this user logon; no credentials in arguments; no unattended boot claim.' -Force | Out-Null
Write-Output 'SafeMate logon startup task registered. This does not verify reboot or start before Windows login.'
