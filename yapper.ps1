# yapper.ps1 — Windows PowerShell helper for Mattermost WebSocket Yapper
# Usage:
#   .\yapper.ps1 start    # launch yapper as a background process
#   .\yapper.ps1 stop     # terminate the background process
#   .\yapper.ps1 status   # check if yapper is running
#   .\yapper.ps1 run      # run in the foreground (for debugging)

param(
    [Parameter(Mandatory=$true, Position=0)]
    [ValidateSet("start","stop","status","run")]
    [string]$Command
)

$ScriptDir    = Split-Path -Parent $MyInvocation.MyCommand.Definition
$PythonScript = Join-Path $ScriptDir "yapper.py"
$PidFile      = Join-Path $ScriptDir "yapper.pid"
$LogFile      = Join-Path $ScriptDir "yapper.log"

function Get-YapperProcess {
    if (Test-Path $PidFile) {
        $yapperPid = [int](Get-Content $PidFile -Raw).Trim()
        $proc = Get-Process -Id $yapperPid -ErrorAction SilentlyContinue
        if ($proc -and -not $proc.HasExited) { return $proc }
    }
    return $null
}

switch ($Command) {
    "run" {
        $PythonExe = (Get-Command python.exe).Source
        & $PythonExe $PythonScript
    }
    "start" {
        $existing = Get-YapperProcess
        if ($existing) {
            Write-Host "Yapper is already running (PID $($existing.Id))."
            exit 0
        }

        # Prefer pythonw.exe for no-console-window background execution
        $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
        if ($cmd) { $PythonExe = $cmd.Source } else { $PythonExe = (Get-Command python.exe).Source }

        $proc = Start-Process -FilePath $PythonExe `
            -ArgumentList $PythonScript `
            -WindowStyle Hidden `
            -RedirectStandardOutput $LogFile `
            -RedirectStandardError $LogFile `
            -PassThru

        $proc.Id | Out-File -FilePath $PidFile -Encoding ascii -NoNewline
        Write-Host "Yapper started (PID $($proc.Id)). Logs: $LogFile"
    }
    "stop" {
        $proc = Get-YapperProcess
        if (-not $proc) {
            Write-Host "Yapper is not running."
            if (Test-Path $PidFile) { Remove-Item $PidFile -Force }
            exit 0
        }

        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        # Wait briefly for exit
        for ($i = 0; $i -lt 10; $i++) {
            Start-Sleep -Milliseconds 500
            if ($proc.HasExited) { break }
        }
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        Write-Host "Yapper stopped (PID $($proc.Id))."
    }
    "status" {
        $proc = Get-YapperProcess
        if ($proc) {
            Write-Host "Yapper is running (PID $($proc.Id))."
        } else {
            if (Test-Path $PidFile) {
                Write-Host "PID file exists but process is not running. Run 'stop' to clean up."
            } else {
                Write-Host "Yapper is not running."
            }
        }
    }
}
