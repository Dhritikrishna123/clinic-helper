# Manage only processes whose launch identity matches our private manifest.
function Get-ClinicProcessRecord($Process, [switch]$AllowExited) {
    $info = Get-CimInstance Win32_Process -Filter "ProcessId=$($Process.Id)"
    if (!$info -and $AllowExited) { return $null }
    if (!$info) { throw 'App process exited during startup. Check .dev-logs.' }
    @{ id=$Process.Id; created=$info.CreationDate.ToUniversalTime().Ticks.ToString(); command=$info.CommandLine }
}

function Stop-ClinicServers {
    if (!(Test-Path $PidFile)) { return }
    $manifest = Get-Content -Raw $PidFile | ConvertFrom-Json
    foreach ($entry in $manifest.servers) {
        $proc = Get-Process -Id $entry.id -ErrorAction SilentlyContinue
        if (!$proc) { continue }
        $now = Get-ClinicProcessRecord $proc -AllowExited
        if (!$now) { continue }
        if ($now.created -ne $entry.created -or $now.command -ne $entry.command) { continue }
        $api = $now.command.Contains("$RepoRoot\backend\.venv\Scripts\python.exe") -and $now.command.Contains('-m uvicorn app.main:app --host 127.0.0.1 --port 8000')
        $web = $now.command.Contains("$RepoRoot\frontend\node_modules\next\dist\bin\next") -and $now.command.Contains('dev -H 127.0.0.1 -p 3000')
        if (!$api -and !$web) { throw 'Unexpected server identity. No process stopped.' }
        $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($entry.id)"
        $proc.Kill()
        $proc.WaitForExit(5000) | Out-Null
        foreach ($child in $children) {
            if (($api -and $child.CommandLine.Contains('-m uvicorn app.main:app --host 127.0.0.1 --port 8000')) -or
                ($web -and $child.CommandLine.Contains("$RepoRoot\frontend\node_modules\next\dist\server\lib\start-server.js"))) {
                $running = Get-Process -Id $child.ProcessId -ErrorAction SilentlyContinue
                if ($running -and (Get-ClinicProcessRecord $running -AllowExited).created -eq $child.CreationDate.ToUniversalTime().Ticks.ToString()) {
                    $running.Kill()
                    $running.WaitForExit(5000) | Out-Null
                }
            }
        }
    }
    Remove-Item -LiteralPath $PidFile
}

function Assert-ClinicPorts {
    $busy = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() |
        Where-Object { $_.Port -in 3000,8000 }
    if ($busy) { throw "Port already in use ($($busy.Port)). Close the conflicting app manually." }
}
