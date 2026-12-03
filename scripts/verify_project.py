"""Run the local quality gate: Ruff, strict mypy, pytest, dashboard JS syntax, retired word."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TYPED_PACKAGES = [
    "analytics",
    "bayesian",
    "dashboard",
    "enrichment",
    "extractors",
    "labeling",
    "models",
    "pipeline",
    "processors",
    "storage",
    "utils",
]

# Milestone 4 retired the candidate side: its word may appear only in the docs, the README,
# CLAUDE.md and .gitignore. Built from parts so this file does not match itself.
RETIRED_WORD = "res" + "ume"
# Anchored at a word start so "presume" and "presumably" do not match.
RETIRED_WORD_PATTERN = "(^|[^a-z])" + RETIRED_WORD
RETIRED_WORD_ALLOWED = [":!docs", ":!README.md", ":!CLAUDE.md", ":!.gitignore"]


def retired_word_command(git: str) -> list[str]:
    """Return the git grep that lists every tracked line still naming the retired word."""
    return [git, "grep", "-n", "-i", "-E", RETIRED_WORD_PATTERN, "--", *RETIRED_WORD_ALLOWED]


def retired_word_passed(returncode: int) -> bool:
    """Pass only when git grep found nothing (exit 1); a hit (0) or an error (2+) fails."""
    return returncode == 1


def _checks() -> list[tuple[str, list[str]]]:
    python = sys.executable
    checks = [
        ("ruff", [python, "-m", "ruff", "check", "."]),
        ("mypy", [python, "-m", "mypy", *TYPED_PACKAGES]),
        ("pytest", [python, "-m", "pytest", "-q"]),
    ]
    node = shutil.which("node")
    if node:
        checks.append(("dashboard-js:app.js", [node, "--check", "dashboard/static/app.js"]))
    else:
        print("[skip] dashboard-js: Node.js is not installed")
    git = shutil.which("git")
    if git is None:
        print("[skip] retired-word: git is not installed")
    elif not (PROJECT_ROOT / ".git").exists():
        print("[skip] retired-word: not a git checkout")
    else:
        checks.append(("retired-word", retired_word_command(git)))
    return checks


# Generous limits: a hung tool (for example a Node.js shim waiting on a prompt) fails
# the check instead of blocking the whole gate forever.
TIMEOUT_SECONDS = {"ruff": 300, "mypy": 900, "pytest": 900}
DEFAULT_TIMEOUT_SECONDS = 60


def main() -> int:
    """Run each check from the project root and return nonzero if any fail."""
    failed: list[str] = []
    try:
        for name, command in _checks():
            print(f"[run ] {name}: {' '.join(command[1:])}", flush=True)
            timeout = TIMEOUT_SECONDS.get(name, DEFAULT_TIMEOUT_SECONDS)
            try:
                result = subprocess.run(  # noqa: S603
                    command, cwd=PROJECT_ROOT, check=False, timeout=timeout
                )
                passed = (
                    retired_word_passed(result.returncode)
                    if name == "retired-word"
                    else result.returncode == 0
                )
            except subprocess.TimeoutExpired:
                print(f"[FAIL] {name}: no result after {timeout} seconds", flush=True)
                failed.append(name)
                continue
            except OSError as exc:
                print(f"[FAIL] {name}: could not start ({exc})", flush=True)
                failed.append(name)
                continue
            print(f"[{'pass' if passed else 'FAIL'}] {name}", flush=True)
            if not passed:
                failed.append(name)
    except KeyboardInterrupt:
        print("\nVerification interrupted.", flush=True)
        return 130
    if failed:
        print(f"Verification failed: {', '.join(failed)}")
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
