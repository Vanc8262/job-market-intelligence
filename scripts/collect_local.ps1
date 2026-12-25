<#
.SYNOPSIS
  Collect the local (Workday watchlist) boards from this computer and push their Bronze data.

.DESCRIPTION
  Design: docs/design/2026-12-03-local-workday-watchlist.md, section 7.

  Works in a dedicated clone of the data repository that only this script writes
  (default %LOCALAPPDATA%\jmip\jmip-data-collector). It is never the sibling ..\jmip-data
  clone, which holds private Gold files and must not be reset or committed.

  Steps: clone on first use; fetch and hard reset to origin/main; run
  scripts\collect_candidates.py --local with JMIP_PIPELINE_DATA_DIR set to the clone; refuse
  to commit unless every changed path is under bronze/, checkpoints/ or gold/collection/local/;
  commit; push, rebasing and retrying 3 times like .github/workflows/collect.yml.

  Exit code 0 means the collection and the push both succeeded. Any other code is a failure:
  a local board failed, a path outside the allowed ones changed, or the push did not land.
  Data collected before a board failed is still committed and pushed.

  Stall guard: collect_candidates.py stops itself at local_collection.stop_after_minutes (300),
  but a closed lid suspends the laptop mid-run, and on 2026-12-23 and 12-24 the run never
  reached its commit after waking (the task limit stopped it). So the script waits for Python by
  the wall clock and, past -CollectTimeoutMinutes (330) since the script started, stops it,
  drops any changed JSON file the stop cut short (it would fail every later run), and saves the
  rest. Fetch and push give up on a dead connection after a minute
  (http.lowSpeedLimit/lowSpeedTime). Git never prompts (GIT_TERMINAL_PROMPT=0,
  GCM_INTERACTIVE=never): a sign-in problem fails the push instead of hanging the task.

  Step log: logs\collect_local_<date>_steps.log gets one line per step with the time, written
  at once (the transcript is only complete when the script ends), so a stalled run shows the
  last step it reached. It names no board.

  Windows PowerShell 5.1 compatible. The transcript goes to logs\collect_local_<date>.log. The
  error text of git and Python goes to the console and to logs\jmip.log / logs\errors.log, not
  to the transcript (stderr is deliberately not redirected). The registered task runs only while
  the owner is logged on; that is intended, it uses their git sign-in (Git Credential Manager).
#>
[CmdletBinding()]
param(
    [string]$DataDir = (Join-Path $env:LOCALAPPDATA 'jmip\jmip-data-collector'),
    [string]$Remote = 'https://github.com/Vanc8262/jmip-data.git',
    # Minutes after the script starts past which a still-running collection is stopped so the
    # data can be saved. Above the 300-minute run cap, under the task's 6-hour limit.
    [int]$CollectTimeoutMinutes = 330
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$AllowedPrefixes = @('bronze/', 'checkpoints/', 'gold/collection/local/')
$ScriptStarted = Get-Date
$StepLog = $null
# A connection that died while the laptop slept fails within a minute instead of hanging.
$GitNetwork = @('-c', 'http.lowSpeedLimit=1000', '-c', 'http.lowSpeedTime=60')
$DataIdentity = @('-c', 'user.name=Vanc8262', '-c', 'user.email=86838787+Vanc8262@users.noreply.github.com')

function Write-Step([string]$Message) {
    # One line per step, appended at once so it survives a run the task limit stops.
    $now = Get-Date
    $elapsed = [int]($now - $ScriptStarted).TotalMinutes
    $line = '{0} (+{1} min) {2}' -f $now.ToString('yyyy-MM-dd HH:mm:ss'), $elapsed, $Message
    Write-Host $line
    if ($StepLog) {
        try { Add-Content -LiteralPath $StepLog -Value $line -Encoding UTF8 } catch { }
    }
}

function Invoke-Collection([string]$Python, [string]$WorkingDir, [datetime]$Deadline) {
    # Runs collect_candidates.py --local and waits by the wall clock (a suspended laptop's
    # sleep counts). Past the deadline it stops the process tree and returns 124. Standard
    # output (the redacted summary) is shown afterwards; standard error stays on the console.
    $out = Join-Path $env:TEMP ('jmip_collect_local_{0}.out' -f $PID)
    if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Force }
    $proc = Start-Process -FilePath $Python -ArgumentList @('scripts\collect_candidates.py', '--local') `
        -WorkingDirectory $WorkingDir -NoNewWindow -PassThru -RedirectStandardOutput $out
    $null = $proc.Handle  # Windows PowerShell 5.1 reports ExitCode only if the handle was read.
    $timedOut = $false
    while (-not $proc.HasExited) {
        if ((Get-Date) -ge $Deadline) {
            $timedOut = $true
            break
        }
        Start-Sleep -Seconds 30
    }
    if ($timedOut) {
        Write-Step "Collection still running at the $CollectTimeoutMinutes-minute guard; stopping it (pid $($proc.Id))."
        $null = Invoke-Native 'taskkill.exe' @('/PID', "$($proc.Id)", '/T', '/F')
        $null = $proc.WaitForExit(60000)
    }
    if (Test-Path -LiteralPath $out) {
        Get-Content -LiteralPath $out | Out-Host
        Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
    }
    if ($timedOut) { return 124 }
    $proc.WaitForExit()
    return $proc.ExitCode
}

function Get-FullPath([string]$Path) {
    $full = [System.IO.Path]::GetFullPath($Path)
    return $full.TrimEnd('\', '/')
}

function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    # Runs a native command, shows its output, and returns its exit code (never throws).
    & $Exe @Arguments | Out-Host
    return $LASTEXITCODE
}

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    $code = Invoke-Native $Exe $Arguments
    if ($code -ne 0) {
        throw "$Exe $($Arguments -join ' ') failed with exit code $code"
    }
}

function Get-GitText([string[]]$Arguments) {
    # Captures stdout of a git command; throws when git fails.
    $text = & git -C $DataDir @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "git $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
    }
    return @($text)
}

function Assert-SafeDataDir {
    $target = Get-FullPath $DataDir
    $personalClone = Get-FullPath (Join-Path (Split-Path -Parent $ProjectRoot) 'jmip-data')
    if ([string]::Equals($target, $personalClone, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to use ${target}: that is the personal ..\jmip-data clone. This script hard-resets its data folder; use a dedicated clone."
    }
    if ([string]::Equals($target, (Get-FullPath $ProjectRoot), [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to use the project folder as the data folder."
    }
    if (-not (Test-Path -LiteralPath $target)) { return }
    $entries = @(Get-ChildItem -LiteralPath $target -Force)
    if ($entries.Count -eq 0) { return }
    if (-not (Test-Path -LiteralPath (Join-Path $target '.git'))) {
        throw "Refusing to use ${target}: it exists and is not a git clone."
    }
    $origin = & git -C $target config --get remote.origin.url
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($origin)) {
        throw "Refusing to use ${target}: it has no origin remote."
    }
    if ($origin.Trim() -ne $Remote.Trim()) {
        throw "Refusing to use ${target}: its origin does not match -Remote."
    }
}

function Assert-ProjectBranch {
    # Lifecycle matches these observations to Silver built by master's code, so a feature
    # branch checked out here can collect data master cannot read. Warn, never fail.
    $branch = & git -C $ProjectRoot rev-parse --abbrev-ref HEAD
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($branch)) {
        Write-Warning 'Could not read the project checkout branch; expected master.'
    }
    elseif ($branch.Trim() -ne 'master') {
        Write-Warning "The project checkout is on branch '$($branch.Trim())', not master. Lifecycle matches this collection to Silver built by master's code; switch back to master."
    }
}

function Test-AllowedChange([string]$Line) {
    # One `git status --porcelain` line: XY, a space, then the path.
    if ($Line.Length -lt 4) { return $false }
    $status = $Line.Substring(0, 2)
    if ($status -match '[RC]') { return $false }
    $path = $Line.Substring(3)
    if ($path.Contains(' -> ')) { return $false }
    if ($path.StartsWith('"') -and $path.EndsWith('"') -and $path.Length -ge 2) {
        $path = $path.Substring(1, $path.Length - 2)
    }
    if (@($path -split '/') -contains '..') { return $false }
    foreach ($prefix in $AllowedPrefixes) {
        if ($path.StartsWith($prefix, [System.StringComparison]::Ordinal)) { return $true }
    }
    return $false
}

function Remove-InvalidJson([string[]]$Changes) {
    # After the guard stopped Python, a file it was writing may be cut short. A broken Bronze,
    # checkpoint or board-health file would fail every later run, so drop it: restore a tracked
    # file, delete a new one. Returns how many were dropped (names stay out of the logs).
    $dropped = 0
    foreach ($line in $Changes) {
        if ($line.Length -lt 4) { continue }
        $path = $line.Substring(3)
        if ($path.StartsWith('"') -and $path.EndsWith('"') -and $path.Length -ge 2) {
            $path = $path.Substring(1, $path.Length - 2)
        }
        if (-not $path.EndsWith('.json', [System.StringComparison]::OrdinalIgnoreCase)) { continue }
        $full = Join-Path $DataDir ($path -replace '/', '\')
        if (-not (Test-Path -LiteralPath $full)) { continue }
        try {
            $null = Get-Content -LiteralPath $full -Raw -Encoding UTF8 | ConvertFrom-Json
            continue
        }
        catch { }
        if ($line.StartsWith('??')) {
            Remove-Item -LiteralPath $full -Force
        }
        else {
            Invoke-Checked 'git' @('-C', $DataDir, 'checkout', '-q', '--', $path)
        }
        $dropped++
    }
    return $dropped
}

function Save-Data([bool]$CollectionStopped = $false) {
    $changes = Get-GitText @('-c', 'core.quotepath=false', 'status', '--porcelain', '-uall')
    $changes = @($changes | Where-Object { $_ -and $_.Trim().Length -gt 0 })
    if ($changes.Count -eq 0) {
        Write-Host 'No data changes.'
        return
    }
    if ($CollectionStopped) {
        $dropped = Remove-InvalidJson $changes
        Write-Step "Checked changed JSON files after the stop; dropped $dropped cut-short file(s)."
        if ($dropped -gt 0) {
            $changes = Get-GitText @('-c', 'core.quotepath=false', 'status', '--porcelain', '-uall')
            $changes = @($changes | Where-Object { $_ -and $_.Trim().Length -gt 0 })
            if ($changes.Count -eq 0) {
                Write-Host 'No data changes.'
                return
            }
        }
    }
    $outside = @($changes | Where-Object { -not (Test-AllowedChange $_) })
    if ($outside.Count -gt 0) {
        Write-Host 'Paths outside bronze/, checkpoints/ and gold/collection/local/ changed; not committing:'
        $outside | Select-Object -First 20 | ForEach-Object { Write-Host "  $_" }
        throw "$($outside.Count) changed path(s) are outside the allowed folders."
    }
    Write-Step "Committing $($changes.Count) changed path(s)."
    Invoke-Checked 'git' @('-C', $DataDir, 'add', '-A')
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm') + 'Z'
    Invoke-Checked 'git' (@('-C', $DataDir) + $DataIdentity + @('commit', '-q', '-m', "Local Workday watchlist collection $stamp"))
    # Another push (the GitHub run, a local sync) may land first: rebase onto it and retry.
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        $ok = $false
        if ((Invoke-Native 'git' (@('-C', $DataDir) + $GitNetwork + @('fetch', '-q', 'origin', 'main'))) -eq 0) {
            if ((Invoke-Native 'git' (@('-C', $DataDir) + $DataIdentity + @('rebase', '-q', 'origin/main'))) -eq 0) {
                if ((Invoke-Native 'git' (@('-C', $DataDir) + $GitNetwork + @('push', '-q', 'origin', 'HEAD:main'))) -eq 0) {
                    $ok = $true
                }
            }
        }
        if ($ok) {
            Write-Step "Pushed on attempt $attempt."
            return
        }
        $null = Invoke-Native 'git' @('-C', $DataDir, 'rebase', '--abort')
        Write-Step "Push attempt $attempt failed."
        if ($attempt -lt 3) { Start-Sleep -Seconds ($attempt * 5) }
    }
    throw 'Could not push collected data to jmip-data after 3 attempts.'
}

$exitCode = 1
$transcriptStarted = $false
try {
    $logDir = Join-Path $ProjectRoot 'logs'
    if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
    $logPath = Join-Path $logDir ("collect_local_{0}.log" -f (Get-Date -Format 'yyyy-MM-dd'))
    Start-Transcript -Path $logPath -Append | Out-Null
    $transcriptStarted = $true
    $StepLog = Join-Path $logDir ("collect_local_{0}_steps.log" -f (Get-Date -Format 'yyyy-MM-dd'))
    Write-Step "Started; collection guard at $CollectTimeoutMinutes minutes."
    # A sign-in problem must fail the push, not wait for a person at a prompt.
    $env:GIT_TERMINAL_PROMPT = '0'
    $env:GCM_INTERACTIVE = 'never'

    Assert-ProjectBranch
    Assert-SafeDataDir
    $DataDir = Get-FullPath $DataDir
    if (-not (Test-Path -LiteralPath (Join-Path $DataDir '.git'))) {
        $parent = Split-Path -Parent $DataDir
        if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Path $parent | Out-Null }
        Invoke-Checked 'git' @('clone', '-q', $Remote, $DataDir)
    }
    # Safe: only this script writes in this clone (Assert-SafeDataDir refused any other folder).
    Invoke-Checked 'git' (@('-C', $DataDir) + $GitNetwork + @('fetch', '-q', 'origin', 'main'))
    Invoke-Checked 'git' @('-C', $DataDir, 'reset', '--hard', '-q', 'origin/main')
    Invoke-Checked 'git' @('-C', $DataDir, 'clean', '-fdq')
    Write-Step 'Data clone reset to origin/main.'

    Set-Location -LiteralPath $ProjectRoot
    $env:JMIP_PIPELINE_DATA_DIR = $DataDir
    $python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
    Write-Step 'Collection started.'
    $collectCode = Invoke-Collection $python $ProjectRoot $ScriptStarted.AddMinutes($CollectTimeoutMinutes)
    Write-Step "Collection ended with exit code $collectCode."
    if ($collectCode -ne 0) {
        Write-Host "collect_candidates.py --local exited with $collectCode; saving what was collected."
    }

    Save-Data ($collectCode -eq 124)

    if ($collectCode -ne 0) {
        throw "Local collection reported a failure (exit code $collectCode)."
    }
    $exitCode = 0
    Write-Step 'Done.'
}
catch {
    Write-Host "ERROR: $($_.Exception.Message)"
    Write-Step 'Failed; see the transcript.'
    $exitCode = 1
}
finally {
    if ($transcriptStarted) { Stop-Transcript | Out-Null }
}
exit $exitCode
