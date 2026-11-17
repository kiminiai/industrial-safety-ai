param(
 [string]$MainRuntime='C:/Users/jhj12/SafeMate/MainServer',
 [Parameter(Mandatory=$true)][string]$PrivateConfig,
 [Parameter(Mandatory=$true)][string]$ModelKeyFile,
 [Parameter(Mandatory=$true)][string]$LogDirectory
)
$ErrorActionPreference='Stop'
$paths=Get-Content -LiteralPath (Join-Path $MainRuntime 'runtime-paths.json') -Raw | ConvertFrom-Json
$python=$paths.backend_python
$backend=$paths.backend_path
$team=Join-Path $MainRuntime 'team-server.json'
$runner=Join-Path $PSScriptRoot 'run-integrated.py'
foreach($file in @($python,$team,$runner,$PrivateConfig,$ModelKeyFile)){
 if(-not(Test-Path -LiteralPath $file -PathType Leaf)){throw 'Required runtime file missing'}
}
$logRoot=[IO.Path]::GetFullPath($LogDirectory)
New-Item -ItemType Directory -Force -Path $logRoot | Out-Null
$pidPath=Join-Path $MainRuntime 'team-gateway.pid'
if(Test-Path -LiteralPath $pidPath){
 $priorId=[int](Get-Content -LiteralPath $pidPath -Raw)
 $prior=Get-CimInstance Win32_Process -Filter "ProcessId=$priorId" -ErrorAction SilentlyContinue
 if($prior){
  if($prior.CommandLine -notmatch 'scripts\.team_gateway|run-integrated\.py'){throw 'Unexpected gateway owner; leave it running'}
  $children=@(Get-CimInstance Win32_Process -Filter "ParentProcessId=$priorId" | Where-Object { $_.Name -ne 'conhost.exe' })
  foreach($child in $children){
   if($child.CommandLine -notmatch 'scripts\.team_gateway|run-integrated\.py'){throw 'Unexpected gateway child; leave it running'}
  }
  foreach($child in $children){Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue}
  Stop-Process -Id $priorId -ErrorAction SilentlyContinue
 }
}
$arguments=@('"'+$runner+'"','--backend','"'+$backend+'"','--team-config','"'+$team+'"','--private-config','"'+[IO.Path]::GetFullPath($PrivateConfig)+'"','--model-key-file','"'+[IO.Path]::GetFullPath($ModelKeyFile)+'"','--port','8040')
$p=Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $backend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logRoot 'gateway.stdout.log') -RedirectStandardError (Join-Path $logRoot 'gateway.stderr.log') -PassThru
$p.Id | Set-Content -LiteralPath $pidPath
for($i=0;$i -lt 30;$i++){
 try{
  $status=Invoke-RestMethod -Uri 'http://127.0.0.1:8040/tbm/api/status' -TimeoutSec 2
  if($status.education_prompt_version -eq 'tbm-rag-composition-v14-source-coverage'){Write-Output 'Main /tbm integration ready';exit 0}
 }catch{Start-Sleep -Milliseconds 400}
}
$children=@(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id)" | Where-Object { $_.Name -ne 'conhost.exe' })
foreach($child in $children){
 if($child.CommandLine -notmatch 'run-integrated\.py'){throw 'Unexpected child during rollback; inspect gateway manually'}
 Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue
}
Stop-Process -Id $p.Id -ErrorAction SilentlyContinue
$legacy=Start-Process -FilePath $python -ArgumentList @('-m','scripts.team_gateway','--config','"'+$team+'"') -WorkingDirectory $backend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logRoot 'rollback.stdout.log') -RedirectStandardError (Join-Path $logRoot 'rollback.stderr.log') -PassThru
$legacy.Id | Set-Content -LiteralPath $pidPath
throw 'Integration startup failed; original gateway restart requested. Verify the main origin before team testing.' 
