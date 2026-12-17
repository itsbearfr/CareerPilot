$ErrorActionPreference = 'Stop'
$workspaceRoot = Split-Path -Parent $PSScriptRoot
$runtimeConfig = Join-Path $workspaceRoot 'private\config\local_model_runtime.json'
if (-not (Test-Path -LiteralPath $runtimeConfig)) { throw 'Approved local model installation is unavailable.' }
$runtime = Get-Content -LiteralPath $runtimeConfig -Raw | ConvertFrom-Json
$executable = [IO.Path]::GetFullPath((Join-Path $workspaceRoot $runtime.executable))
$toolsRoot = [IO.Path]::GetFullPath((Join-Path $workspaceRoot 'private\tools\ollama')) + [IO.Path]::DirectorySeparatorChar
if (-not $executable.StartsWith($toolsRoot, [StringComparison]::OrdinalIgnoreCase)) { throw 'Local runtime path is outside approved private storage.' }
if ((Get-FileHash -LiteralPath $executable -Algorithm SHA256).Hash.ToLowerInvariant() -ne $runtime.executable_sha256) { throw 'Local runtime integrity changed.' }
$listeners = @(Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue)
if ($listeners.Count) {
    if ($listeners | Where-Object { $_.LocalAddress -ne '127.0.0.1' }) { throw 'Model listener is not loopback-only.' }
    $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($listeners[0].OwningProcess)"
    if ($owner.ExecutablePath -ne $executable) { throw 'Port 11434 belongs to another runtime; no process was changed.' }
    Write-Output 'CareerPilot local model runtime is already running.'
    return
}
$logRoot = Join-Path $workspaceRoot 'private\local_model_runtime'
New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_MODELS = Join-Path $workspaceRoot 'private\models\ollama'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_CONTEXT_LENGTH = '8192'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_MAX_QUEUE = '2'
$env:OLLAMA_KEEP_ALIVE = '5m'
$env:OLLAMA_DEBUG = 'false'
$env:OLLAMA_FLASH_ATTENTION = '1'
$env:OLLAMA_KV_CACHE_TYPE = 'q8_0'
$env:OLLAMA_KV_CACHE_DISK_SIZE = '0'
$process = Start-Process -FilePath $executable -ArgumentList 'serve' -WorkingDirectory $workspaceRoot `
    -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logRoot 'stdout.log') `
    -RedirectStandardError (Join-Path $logRoot 'stderr.log') -PassThru
$deadline = (Get-Date).AddSeconds(25)
do {
    Start-Sleep -Milliseconds 300
    try { $version = Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 2; break } catch {}
} while ((Get-Date) -lt $deadline -and -not $process.HasExited)
if (-not $version) { throw 'Local runtime failed health check; no model request sent.' }
[pscustomobject]@{ pid=$process.Id; started_utc=(Get-Date).ToUniversalTime().ToString('o'); cloud_disabled=$true; address='127.0.0.1:11434'; version=$version.version } |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $logRoot 'process.json')
Write-Output 'CareerPilot local-only model runtime started.'
