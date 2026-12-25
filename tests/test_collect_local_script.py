"""Checks on scripts/collect_local.ps1 (the laptop task). CI has no PowerShell, so the script
text is checked for its safety rules; a real syntax check runs only when pwsh is on PATH."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "collect_local.ps1"


@pytest.fixture(scope="module")
def text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_script_allows_only_the_local_collection_paths(text: str) -> None:
    assert "@('bronze/', 'checkpoints/', 'gold/collection/local/')" in text
    assert "--porcelain" in text
    # Anything else (renames, odd statuses) is a stop, not a commit.
    assert "'[RC]'" in text


def test_script_refuses_the_personal_data_clone_and_foreign_folders(text: str) -> None:
    assert "'jmip-data'" in text
    assert "Split-Path -Parent $ProjectRoot" in text
    assert "OrdinalIgnoreCase" in text
    assert "is not a git clone" in text
    assert "does not match -Remote" in text
    # The refusal runs before the first reset --hard.
    assert text.index("Assert-SafeDataDir\n") < text.index("'reset', '--hard'")


def test_script_collects_locally_and_fails_loudly(text: str) -> None:
    assert "scripts\\collect_candidates.py', '--local'" in text
    assert "JMIP_PIPELINE_DATA_DIR" in text
    assert "Set-StrictMode -Version Latest" in text
    assert "$ErrorActionPreference = 'Stop'" in text
    assert "origin/main" in text
    assert "$attempt -le 3" in text
    assert "collect_local_" in text
    assert "&&" not in text


def test_script_parses_when_powershell_is_available() -> None:
    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("pwsh is not installed")
    command = f"[ScriptBlock]::Create((Get-Content -Raw '{SCRIPT}')) | Out-Null"
    result = subprocess.run(
        [pwsh, "-NoProfile", "-Command", command], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr


def test_no_variable_followed_by_colon_inside_double_quoted_strings(text: str) -> None:
    # PowerShell reads "$name:" as a scope-qualified variable; it must be "${name}:".
    bad = []
    for number, line in enumerate(text.splitlines(), start=1):
        for string in re.findall(r'"(?:[^"`]|`.)*"', line):
            if re.search(r"(?<!`)\$[A-Za-z_]\w*:(?![A-Za-z_{$])", string):
                bad.append(number)
    assert not bad, f"unbraced $name: in double-quoted strings on lines {bad}"


def test_script_defaults_to_the_https_remote_and_checks_dot_dot_by_segment(text: str) -> None:
    assert "'https://github.com/Vanc8262/jmip-data.git'" in text
    assert "git@github.com" not in text
    # Only a path segment equal to '..' is refused, so "file..json" is allowed.
    assert "@($path -split '/') -contains '..'" in text
    assert "Contains('..')" not in text
    assert "2>&1" not in text


def test_script_warns_but_does_not_fail_off_master(text: str) -> None:
    assert "function Assert-ProjectBranch" in text
    assert "rev-parse --abbrev-ref HEAD" in text
    assert "Write-Warning" in text
    assert "-ne 'master'" in text
    # The check runs before the data clone is touched, and never throws.
    assert text.index("    Assert-ProjectBranch\n") < text.index("    Assert-SafeDataDir\n")
    body = text[
        text.index("function Assert-ProjectBranch") : text.index("function Test-AllowedChange")
    ]
    assert "throw" not in body


def test_script_guards_a_stalled_collection_by_the_wall_clock(text: str) -> None:
    # 2026-12-23 and 12-24: a closed lid suspended the run and it never reached its commit.
    assert "[int]$CollectTimeoutMinutes = 330" in text
    assert "function Invoke-Collection" in text
    body = text[text.index("function Invoke-Collection") : text.index("function Get-FullPath")]
    assert "Start-Process" in body
    assert "-RedirectStandardOutput" in body
    assert "-RedirectStandardError" not in body
    assert "$null = $proc.Handle" in body
    assert "(Get-Date) -ge $Deadline" in body
    assert "'/T', '/F'" in body
    assert "return 124" in body
    # The guard counts from the script's start and the data is still saved after it fires.
    assert "$ScriptStarted.AddMinutes($CollectTimeoutMinutes)" in text
    assert text.index("Invoke-Collection $python") < text.index("    Save-Data ($collectCode")


def test_guard_sits_between_the_run_cap_and_the_task_limit(text: str) -> None:
    from utils.config import Config

    cap = Config().collection.local_collection.stop_after_minutes
    guard = int(re.search(r"\[int\]\$CollectTimeoutMinutes = (\d+)", text).group(1))  # type: ignore[union-attr]
    task_limit_minutes = 6 * 60
    assert cap is not None
    assert cap < guard < task_limit_minutes - 15


def test_script_writes_a_step_log_and_git_never_prompts(text: str) -> None:
    assert "function Write-Step" in text
    assert "collect_local_{0}_steps.log" in text
    assert "Add-Content -LiteralPath $StepLog" in text
    assert "$env:GIT_TERMINAL_PROMPT = '0'" in text
    assert "$env:GCM_INTERACTIVE = 'never'" in text
    # Prompts are off before the first git command touches the network.
    assert text.index("GIT_TERMINAL_PROMPT") < text.index("$GitNetwork + @('fetch'")
    for step in ("Collection started.", "Collection ended with exit code", "Pushed on attempt"):
        assert step in text


def test_a_stopped_collection_drops_cut_short_json_before_committing(text: str) -> None:
    assert "function Remove-InvalidJson" in text
    body = text[text.index("function Remove-InvalidJson") : text.index("function Save-Data")]
    assert "ConvertFrom-Json" in body
    assert "'checkout', '-q', '--', $path" in body
    assert "Remove-Item -LiteralPath $full" in body
    assert "Save-Data ($collectCode -eq 124)" in text
    save = text[text.index("function Save-Data") :]
    assert save.index("Remove-InvalidJson $changes") < save.index("Test-AllowedChange $_")


def test_git_network_calls_give_up_on_a_dead_connection(text: str) -> None:
    assert "'http.lowSpeedLimit=1000', '-c', 'http.lowSpeedTime=60'" in text
    assert text.count("$GitNetwork + @('fetch'") == 2
    assert text.count("$GitNetwork + @('push'") == 1
