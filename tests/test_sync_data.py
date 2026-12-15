"""sync_data refuses to reset a data clone that holds labels not yet pushed."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sync_data

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(  # noqa: S603
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """Return a clone of a bare "origin" whose main branch holds one Silver file."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(origin))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", "--quiet", str(origin), str(seed))
    git(seed, "checkout", "--quiet", "-B", "main")
    (seed / "silver").mkdir()
    (seed / "silver" / "a.json").write_text("{}\n", encoding="utf-8")
    git(seed, "add", ".")
    git(seed, "commit", "--quiet", "-m", "seed")
    git(seed, "push", "--quiet", "origin", "main")
    data = tmp_path / "jmip-data"
    git(tmp_path, "clone", "--quiet", "--branch", "main", str(origin), str(data))
    return data


def test_uncommitted_labels_refuse_the_reset(clone: Path) -> None:
    labels = clone / "labels" / "postings.jsonl"
    labels.parent.mkdir()
    labels.write_text('{"job_id": "synthetic-1"}\n', encoding="utf-8")
    with pytest.raises(sync_data.SyncRefused, match="labels"):
        sync_data.update_clone(clone, "main")
    assert labels.read_text(encoding="utf-8") == '{"job_id": "synthetic-1"}\n'


def test_modified_committed_labels_refuse_the_reset(clone: Path) -> None:
    labels = clone / "labels" / "postings.jsonl"
    labels.parent.mkdir()
    labels.write_text("one\n", encoding="utf-8")
    git(clone, "add", ".")
    git(clone, "commit", "--quiet", "-m", "labels")
    git(clone, "push", "--quiet", "origin", "main")
    labels.write_text("one\ntwo\n", encoding="utf-8")
    with pytest.raises(sync_data.SyncRefused, match="labels"):
        sync_data.update_clone(clone, "main")
    assert labels.read_text(encoding="utf-8") == "one\ntwo\n"


def test_unpushed_local_commit_refuses_the_reset(clone: Path) -> None:
    labels = clone / "labels" / "postings.jsonl"
    labels.parent.mkdir()
    labels.write_text("one\n", encoding="utf-8")
    git(clone, "add", ".")
    git(clone, "commit", "--quiet", "-m", "local labels")
    head = git(clone, "rev-parse", "HEAD")
    with pytest.raises(sync_data.SyncRefused, match="not on origin/main"):
        sync_data.update_clone(clone, "main")
    assert git(clone, "rev-parse", "HEAD") == head
    assert labels.exists()


def test_clean_clone_is_reset_to_origin(clone: Path) -> None:
    # Derived Gold edits are discarded as before.
    (clone / "silver" / "a.json").write_text("edited\n", encoding="utf-8")
    (clone / "gold").mkdir()
    (clone / "gold" / "stray.json").write_text("{}\n", encoding="utf-8")
    commit = sync_data.update_clone(clone, "main")
    assert commit.endswith("seed")
    assert (clone / "silver" / "a.json").read_text(encoding="utf-8") == "{}\n"
    assert not (clone / "gold" / "stray.json").exists()


def test_main_prints_the_refusal_and_skips_gold(
    clone: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (clone / "labels").mkdir()
    (clone / "labels" / "postings.jsonl").write_text("x\n", encoding="utf-8")
    fake = SimpleNamespace(settings=SimpleNamespace(paths=SimpleNamespace(gold_dir=clone / "gold")))
    monkeypatch.setenv("JMIP_PIPELINE_DATA_DIR", str(clone))
    monkeypatch.setattr(sync_data, "Config", lambda: fake)
    monkeypatch.setattr(sync_data, "configure_logging", lambda _config: None)

    def no_gold(_config: object) -> object:
        raise AssertionError("Gold must not be rebuilt after a refusal")

    monkeypatch.setattr(sync_data, "SilverToGoldRunner", no_gold)
    assert sync_data.main([]) == 1
    output = json.loads(capsys.readouterr().out)
    assert "labels" in output["error"]
    assert "pull --rebase" in output["error"]
    assert output["error"].endswith("push")
    assert (clone / "labels" / "postings.jsonl").exists()
