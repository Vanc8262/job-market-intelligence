"""The gate's retired-word check (scripts/verify_project.py)."""

from __future__ import annotations

from scripts.verify_project import (
    RETIRED_WORD_ALLOWED,
    retired_word_command,
    retired_word_passed,
)


def test_retired_word_passes_only_when_git_grep_finds_nothing() -> None:
    assert retired_word_passed(1) is True  # git grep: no match
    assert retired_word_passed(0) is False  # at least one hit
    assert retired_word_passed(2) is False  # git grep error


def test_retired_word_command_searches_case_insensitively_outside_the_docs() -> None:
    command = retired_word_command("git")

    assert command[:4] == ["git", "grep", "-n", "-i"]
    assert command[-len(RETIRED_WORD_ALLOWED) - 1 :] == ["--", *RETIRED_WORD_ALLOWED]
    assert set(RETIRED_WORD_ALLOWED) == {":!docs", ":!README.md", ":!CLAUDE.md", ":!.gitignore"}
