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
