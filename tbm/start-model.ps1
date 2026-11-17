param(
    [Parameter(Mandatory=$true)][string]$LlamaServer,
    [Parameter(Mandatory=$true)][string]$ModelDirectory,
    [Parameter(Mandatory=$true)][string]$ModelKeyFile,
    [Parameter(Mandatory=$true)][string]$RuntimeDirectory
)
$ErrorActionPreference='Stop'
if (Get-NetTCPConnection -LocalPort 8054 -State Listen -ErrorAction SilentlyContinue) { throw '8054 is occupied; inspect its owner first.' }
$modelRoot=(Resolve-Path -LiteralPath $ModelDirectory).Path
$receipt=Get-Content -LiteralPath (Join-Path $modelRoot 'receipt.json') -Raw | ConvertFrom-Json
if ($receipt.repository -ne 'Qwen/Qwen2.5-7B-Instruct-GGUF') { throw 'Unexpected TBM model repository.' }
foreach ($item in $receipt.files.PSObject.Properties) {
    if ($item.Name -notmatch '^qwen2\.5-7b-instruct-q4_k_m-0000[12]-of-00002\.gguf$') { throw 'Unexpected model filename.' }
    $file=Join-Path $modelRoot $item.Name
    if ((Get-Item -LiteralPath $file).Length -ne $item.Value[0] -or (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $item.Value[1]) { throw 'TBM model verification failed.' }
}
New-Item -ItemType Directory -Path $RuntimeDirectory -Force | Out-Null
$arguments=@('--model',('"'+(Join-Path $modelRoot 'qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf')+'"'),
    '--host','127.0.0.1','--port','8054','--alias','tbm-qwen7b-q4km','--ctx-size','8192',
    '--threads','4','--parallel','1','--jinja','--api-key-file',('"'+(Resolve-Path -LiteralPath $ModelKeyFile).Path+'"'))
Start-Process -FilePath (Resolve-Path -LiteralPath $LlamaServer).Path -ArgumentList $arguments -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $RuntimeDirectory 'model7b.stdout.log') `
    -RedirectStandardError (Join-Path $RuntimeDirectory 'model7b.stderr.log') | Out-Null
Write-Output 'Started isolated TBM model on loopback 8054; wait for its health check before using it.'
