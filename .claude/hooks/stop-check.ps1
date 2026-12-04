# Stop hook: exit 2 sends a failed check back to Claude. Runs only when Python files have uncommitted changes.
# Fast checks only (ruff, format, mypy); the full gate with tests is scripts/verify_project.py.
Set-Location (Resolve-Path "$PSScriptRoot\..\..").Path
$python = '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { exit 0 }
if (-not (git status --porcelain -- '*.py')) { exit 0 }

# Read the typed packages from the gate so this list never drifts from it.
$packages = & $python -c "import sys; sys.path.insert(0, 'scripts'); from verify_project import TYPED_PACKAGES; print(' '.join(TYPED_PACKAGES))"
if ($LASTEXITCODE -ne 0 -or -not $packages) {
    [Console]::Error.WriteLine("Fast check failed: could not read TYPED_PACKAGES from scripts/verify_project.py")
    exit 2
}

$checks = @(
    @('-m', 'ruff', 'check', '.'),
    @('-m', 'ruff', 'format', '--check', '.'),
    (@('-m', 'mypy') + ($packages -split ' '))
)
foreach ($check in $checks) {
    $output = & $python @check 2>&1 | ForEach-Object { "$_" } | Select-Object -Last 40
    if ($LASTEXITCODE -ne 0) {
        [Console]::Error.WriteLine("Fast check failed: python $check`n$($output -join "`n")")
        exit 2
    }
}
exit 0
