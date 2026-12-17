$ErrorActionPreference = 'Stop'
$workspaceRoot = Split-Path -Parent $PSScriptRoot
$modelConfigPath = Join-Path $workspaceRoot 'private\config\workspace_intelligence.json'
$usesLocalModel = $true
if (Test-Path -LiteralPath $modelConfigPath) {
    $workspaceModel = Get-Content -LiteralPath $modelConfigPath -Raw | ConvertFrom-Json
    $usesLocalModel = $workspaceModel.provider -eq 'local'
}
if ($usesLocalModel -and (Test-Path -LiteralPath (Join-Path $workspaceRoot 'private\config\local_model_runtime.json'))) {
    try { & (Join-Path $PSScriptRoot 'start_local_qwen.ps1') }
    catch {
        Write-Warning 'Local AI is not ready. Opening the workspace for saved documents and discovery; model requests will report their current status.'
    }
}
$launcher = Join-Path $workspaceRoot 'private\research-8016\OPEN_DASHBOARD.html'
$listeners = Get-NetTCPConnection -LocalPort 8016 -State Listen -ErrorAction SilentlyContinue
if ($listeners) {
    $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($listeners[0].OwningProcess)"
    if ($owner.CommandLine -notmatch 'scripts[/\\]research_workspace\.py') {
        throw 'Port 8016 belongs to another process. No process was changed.'
    }
} else {
    $logs = Join-Path $workspaceRoot 'private\conversational_workspace'
    New-Item -ItemType Directory -Path $logs -Force | Out-Null
    Start-Process -FilePath (Join-Path $workspaceRoot '.venv\Scripts\python.exe') `
        -ArgumentList 'scripts/research_workspace.py' -WorkingDirectory $workspaceRoot `
        -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'host.stdout.log') `
        -RedirectStandardError (Join-Path $logs 'host.stderr.log') | Out-Null
    $deadline = (Get-Date).AddSeconds(25)
    do {
        Start-Sleep -Milliseconds 400
        $listeners = Get-NetTCPConnection -LocalPort 8016 -State Listen -ErrorAction SilentlyContinue
    } while (-not $listeners -and (Get-Date) -lt $deadline)
    if (-not $listeners) { throw 'Private workspace did not start. Check its private error log.' }
}
if (-not (Test-Path -LiteralPath $launcher)) { throw 'Private launcher is unavailable.' }
Start-Process -FilePath $launcher
