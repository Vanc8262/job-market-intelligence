"""The gate's retired-word check (scripts/verify_project.py)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.verify_project import (
    RETIRED_WORD,
    RETIRED_WORD_ALLOWED,
    RETIRED_WORD_PATTERN,
    retired_word_command,
    retired_word_passed,
)


def test_retired_word_passes_only_when_git_grep_finds_nothing() -> None:
    assert retired_word_passed(1) is True  # git grep: no match
    assert retired_word_passed(0) is False  # at least one hit
    assert retired_word_passed(2) is False  # git grep error


def test_retired_word_command_searches_case_insensitively_outside_the_docs() -> None:
    command = retired_word_command("git")

    assert command[:5] == ["git", "grep", "-n", "-i", "-E"]
    assert command[-len(RETIRED_WORD_ALLOWED) - 1 :] == ["--", *RETIRED_WORD_ALLOWED]
    assert set(RETIRED_WORD_ALLOWED) == {":!docs", ":!README.md", ":!CLAUDE.md", ":!.gitignore"}


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_retired_word_pattern_is_anchored_at_a_word_start(tmp_path: Path) -> None:
    git = shutil.which("git")
    assert git is not None
    subprocess.run([git, "init", "-q"], cwd=tmp_path, check=True)  # noqa: S603
    (tmp_path / "ok.txt").write_text("We presume this; presumably fine.\n")
    (tmp_path / "hit.txt").write_text(f"Old {RETIRED_WORD.title()} code\n")
    subprocess.run([git, "add", "."], cwd=tmp_path, check=True)  # noqa: S603
    result = subprocess.run(  # noqa: S603
        retired_word_command(git), cwd=tmp_path, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0
    assert "hit.txt" in result.stdout
    assert "ok.txt" not in result.stdout
    assert RETIRED_WORD_PATTERN.startswith("(^|[^a-z])")
