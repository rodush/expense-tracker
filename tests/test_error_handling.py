from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.base import Base
from app.main import create_app
from app.services import gemini_service


async def _categorize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "category": "Food"} for row in rows]


def _app(tmp_path, *, migrated: bool):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path}/ledger.db"),
        categorizer=_categorize,
    )
    if migrated:
        engine = app.state.db_engine
        assert engine is not None
        Base.metadata.create_all(engine)
    return app


@pytest.mark.parametrize(
    "path",
    [
        "/expenses",
        "/expenses/summary",
        "/expenses/filter-options",
        "/expenses/export",
        "/datasets/any/summary",
        "/datasets/any/export",
        "/download/any",
    ],
)
def test_reads_report_an_unavailable_ledger(tmp_path, path) -> None:
    with TestClient(_app(tmp_path, migrated=False)) as client:
        response = client.get(path)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The expense ledger is temporarily unavailable."
    }


def test_readiness_requires_a_usable_ledger(tmp_path) -> None:
    with TestClient(_app(tmp_path, migrated=False)) as client:
        assert client.get("/ready").status_code == 503
        assert client.get("/health").status_code == 200


def test_readiness_succeeds_with_a_migrated_ledger(tmp_path) -> None:
    with TestClient(_app(tmp_path, migrated=True)) as client:
        assert client.get("/ready").status_code == 200


@pytest.mark.parametrize("query", ["offset=99999999999999999999", "offset=-1"])
def test_rejects_out_of_range_paging(tmp_path, query) -> None:
    with TestClient(_app(tmp_path, migrated=True)) as client:
        assert client.get(f"/expenses?{query}").status_code == 422


def test_accepts_the_largest_allowed_statement(tmp_path) -> None:
    rows = b"".join(b"2026-07-01,-1,row %d\n" % index for index in range(20_000))

    with TestClient(_app(tmp_path, migrated=True)) as client:
        response = client.post(
            "/upload",
            files={"file": ("a.csv", b"date,amount,description\n" + rows)},
        )

    assert response.status_code == 200
    assert response.json()["new_transaction_count"] == 20_000


def test_download_writes_no_copy_of_the_ledger_to_disk(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path, migrated=True)
    monkeypatch.chdir(tmp_path)

    with TestClient(app) as client:
        download_id = client.post(
            "/upload",
            files={"file": ("a.csv", b"date,amount,description\n2026-07-01,-1,x\n")},
        ).json()["download_id"]
        response = client.get(f"/download/{download_id}")

    assert response.status_code == 200
    assert f"categorized_{download_id}.csv" in response.headers["content-disposition"]
    assert {path.name for path in tmp_path.iterdir()} == {"ledger.db"}


def test_limits_concurrent_categorization_requests(monkeypatch) -> None:
    import asyncio
    import threading
    import time

    lock = threading.Lock()
    active = 0
    peak = 0

    def fake_call(batch, *_args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return {item["record_index"]: "Food" for item in batch}

    monkeypatch.setattr(gemini_service, "_call_gemini_batch", fake_call)
    rows = [{"description": "x"}] * (gemini_service.BATCH_SIZE * 12)

    categorized = asyncio.run(gemini_service.categorize_dataframe_async(rows))

    assert len(categorized) == len(rows)
    assert peak <= gemini_service.MAX_CONCURRENT_BATCHES
