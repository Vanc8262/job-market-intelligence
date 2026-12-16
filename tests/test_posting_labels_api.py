"""The posting label API: queue, labels, withdrawals and the write guards."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from urllib.request import Request

import pytest

from dashboard.app import create_server
from dashboard.posting_labels import PostingLabelService
from labeling.postings import posting_label_store
from tests.test_dashboard import _json_call, _running
from tests.test_posting_labels import make_posting
from utils.config import Config

ANSWERS: dict[str, object] = {
    "family_correct": True,
    "seniority": "correct",
    "country_correct": True,
}


class Api:
    """A running dashboard with a synthetic Silver folder and a temporary label log."""

    def __init__(self, base: str, silver: Path, log: Path) -> None:
        self.base = base
        self.silver = silver
        self.log = log

    def get(self) -> tuple[int, dict[str, object]]:
        status, body = _json_call(Request(f"{self.base}/api/posting-labels"))
        assert isinstance(body, dict)
        return status, body

    def post(
        self, body: object, path: str = "/api/posting-labels", **headers: str
    ) -> tuple[int, dict[str, object]]:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        request = Request(
            f"{self.base}{path}",
            data=data,
            headers={"Content-Type": "application/json", **headers},
            method="POST",
        )
        status, parsed = _json_call(request)
        assert isinstance(parsed, dict)
        return status, parsed

    def head(self) -> dict[str, object]:
        queue = self.get()[1]["queue"]
        assert isinstance(queue, dict)
        head = queue["next"]
        assert isinstance(head, dict)
        return head

    def lines(self) -> list[dict[str, object]]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]


def write_posting(silver: Path, job_id: str, **kwargs: object) -> None:
    posting = make_posting(job_id, **kwargs)  # type: ignore[arg-type]
    (silver / f"{job_id}.json").write_text(posting.model_dump_json(), encoding="utf-8")


@pytest.fixture
def api(tmp_path: Path) -> Iterator[Api]:
    silver = tmp_path / "silver"
    silver.mkdir()
    for job_id in ("a", "b"):
        write_posting(silver, job_id)
    write_posting(silver, "watch", watchlist=True)
    (silver / "broken.json").write_text("{not json", encoding="utf-8")
    config = Config()
    log = tmp_path / "labels" / "postings.jsonl"
    store = posting_label_store(config)
    store.path = log
    service = PostingLabelService(config, silver_dir=silver, store=store)
    server = create_server(port=0, gold_root=tmp_path / "gold", label_service=service)
    with _running(server) as base:
        yield Api(base, silver, log)


def test_get_posting_labels_serves_queue_and_scorecard(api: Api) -> None:
    status, payload = api.get()
    config = Config()

    assert status == 200
    assert set(payload) == {
        "queue",
        "scorecard",
        "log",
        "invalid_silver",
        "config_version",
        "families",
        "seniority_levels",
        "no_seniority_value",
    }
    queue = payload["queue"]
    assert isinstance(queue, dict)
    assert "heads" not in queue
    assert queue["target"] == min(2, config.labels.queue.target_per_group)
    head = queue["next"]
    assert isinstance(head, dict)
    assert head["job_id"] in {"a", "b"}
    assert isinstance(head["predicted_skills"], list)
    assert {"url", "location", "description_excerpt", "titles_version"} <= set(head)
    assert payload["invalid_silver"] == 1
    assert payload["log"] == {"path": "postings.jsonl", "lines": 0}
    assert payload["config_version"] == config.labels.version
    assert payload["families"] == sorted({*config.titles.families, config.titles.fallback_family})
    assert payload["seniority_levels"] == list(config.titles.seniority_keywords)
    assert payload["no_seniority_value"] == "none"
    scorecard = payload["scorecard"]
    assert isinstance(scorecard, dict)
    assert scorecard["sampled"] == 0


def test_label_for_queue_head_is_sampled_and_advances_the_queue(api: Api) -> None:
    head = api.head()

    status, payload = api.post({"job_id": head["job_id"], **ANSWERS, "note": " fine  "})

    assert status == 200
    (line,) = api.lines()
    assert line["sampled"] is True
    assert line["source"] == "queue"
    assert line["sample_seed"] == Config().labels.queue.seed
    assert line["posting_source"] == "greenhouse"
    assert line["note"] == "fine"
    assert payload["log"] == {"path": "postings.jsonl", "lines": 1}
    queue = payload["queue"]
    assert isinstance(queue, dict)
    assert queue["labeled"] == 1
    assert queue["next"] is None or queue["next"]["job_id"] != head["job_id"]  # type: ignore[index]


def test_label_for_non_head_is_rejected(api: Api) -> None:
    head = api.head()
    other = "b" if head["job_id"] == "a" else "a"

    results = [
        api.post({"job_id": other, **ANSWERS}),
        api.post({"job_id": "nope", **ANSWERS}),
        api.post({"job_id": "watch", **ANSWERS}),
    ]

    assert [status for status, _ in results] == [409, 409, 409]
    assert not api.log.exists()


def test_label_fields_come_from_the_server_item(api: Api) -> None:
    head = api.head()
    forged = {"job_id": head["job_id"], **ANSWERS, "predicted_family": "forged"}

    status, _ = api.post(forged)

    assert status == 400
    assert not api.log.exists()
    assert api.post({"job_id": head["job_id"], **ANSWERS})[0] == 200
    (line,) = api.lines()
    assert line["predicted_family"] == head["predicted_family"] == "data_engineering"
    assert line["title"] == head["title"]


@pytest.mark.parametrize(
    "answers",
    [
        {"family_correct": False, "seniority": "correct", "country_correct": True},
        {
            "family_correct": False,
            "correct_family": "nonsense",
            **{"seniority": "correct", "country_correct": True},
        },
        {"family_correct": True, "seniority": "wrong", "country_correct": True},
        {
            "family_correct": True,
            "seniority": "wrong",
            "correct_seniority": "bogus",
            "country_correct": True,
        },
        {"family_correct": True, "seniority": "correct"},
        {
            "family_correct": True,
            "seniority": "correct",
            "country_correct": True,
            "wrong_skills": ["NotPredicted"],
        },
    ],
    ids=["no-family", "bad-family", "no-level", "bad-level", "missing", "unpredicted-skill"],
)
def test_invalid_answers_are_rejected_with_400(api: Api, answers: dict[str, object]) -> None:
    head = api.head()

    status, body = api.post({"job_id": head["job_id"], **answers})

    assert status == 400
    assert isinstance(body["error"], str)
    assert not api.log.exists()


def test_bad_bodies(api: Api) -> None:
    head = api.head()
    assert api.post(b"{nope")[0] == 400
    assert api.post([1, 2])[0] == 400
    assert api.post({**ANSWERS})[0] == 400
    big = {"job_id": head["job_id"], **ANSWERS, "note": "x" * 20000}
    assert api.post(big)[0] == 413
    assert api.post({"job_id": "zzz"}, "/api/posting-labels/withdraw")[0] == 404
    assert api.post({}, "/api/posting-labels/withdraw")[0] == 400


def test_withdraw_reopens_the_item(api: Api) -> None:
    head = api.head()
    api.post({"job_id": head["job_id"], **ANSWERS})
    assert api.head()["job_id"] != head["job_id"]

    status, payload = api.post({"job_id": head["job_id"]}, "/api/posting-labels/withdraw")

    assert status == 200
    assert api.lines()[-1]["action"] == "withdraw"
    queue = payload["queue"]
    assert isinstance(queue, dict)
    assert queue["labeled"] == 0
    assert api.head()["job_id"] == head["job_id"]


def test_cross_origin_label_post_is_rejected(api: Api) -> None:
    head = api.head()
    body = {"job_id": head["job_id"], **ANSWERS}

    foreign = api.post(body, Origin="https://attacker.example")
    rebinding = api.post(body, Host="attacker.example:8765")
    withdraw = api.post(body, "/api/posting-labels/withdraw", Origin="https://attacker.example")

    assert foreign[0] == 403
    assert rebinding[0] == 403
    assert withdraw[0] == 403
    assert not api.log.exists()


def test_other_writes_still_404(api: Api) -> None:
    for method, path in [
        ("POST", "/api/posting-labels/other"),
        ("POST", "/api/labels"),
        ("PUT", "/api/posting-labels"),
        ("PATCH", "/api/posting-labels/withdraw"),
    ]:
        request = Request(
            f"{api.base}{path}",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method=method,
        )
        assert _json_call(request) == (404, {"error": "Endpoint not found"})
    assert not api.log.exists()


def test_watchlist_posting_is_never_served(api: Api) -> None:
    for _ in range(3):
        queue = api.get()[1]["queue"]
        assert isinstance(queue, dict)
        head = queue["next"]
        if head is None:
            break
        assert head["job_id"] != "watch"
        api.post({"job_id": head["job_id"], **ANSWERS})

    payload = api.get()[1]
    assert "watch" not in json.dumps(payload)


def test_silver_changes_are_picked_up(api: Api) -> None:
    config = Config()
    write_posting(api.silver, "c", family="data_analytics")

    queue = api.get()[1]["queue"]
    assert isinstance(queue, dict)

    assert queue["target"] == min(2, config.labels.queue.target_per_group) + 1
