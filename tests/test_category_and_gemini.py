from __future__ import annotations

import asyncio
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from fastapi.testclient import TestClient
from google.genai.errors import APIError
from pytest import MonkeyPatch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings, settings
from app.main import app, create_app
from app.services import gemini_service
from app.services.dataset_store import DatasetStore
from app.services.gemini_service import normalize_category

client = TestClient(app)


def test_missing_required_columns_returns_clear_validation_error() -> None:
    csv_content = "date,amount\n2026-07-01,15.50\n"

    response = client.post(
        "/upload",
        files={"file": ("expenses.csv", csv_content.encode("utf-8"), "text/csv")},
    )

    assert response.status_code == 400
    assert "missing required columns" in response.json()["detail"].lower()
    assert "description" in response.json()["detail"].lower()


def test_environment_file_is_loaded_into_process_environment() -> None:
    assert settings.allowed_categories
    assert "Other" in settings.allowed_categories
    assert normalize_category("Other") == "Other"


def test_category_settings_are_loaded_from_config() -> None:
    assert settings.allowed_categories
    assert (
        normalize_category(settings.allowed_categories[0])
        == settings.allowed_categories[0]
    )
    assert "Other" in settings.allowed_categories


def test_app_injects_categories_fallback_and_who_rules(
    monkeypatch: MonkeyPatch,
) -> None:
    configured_settings = Settings(
        allowed_categories=("Meals", "Unsorted"),
        fallback_category="Unsorted",
        who_rules=(gemini_service.rule_engine.WhoRule("card 1234", "Alex"),),
        unmatched_who="Household",
    )

    async def categorize(
        rows: list[dict[str, Any]], **kwargs: Any
    ) -> list[dict[str, Any]]:
        assert kwargs["allowed_categories"] == ("Meals", "Unsorted")
        assert kwargs["fallback_category"] == "Unsorted"
        return [{**row, "category": kwargs["fallback_category"]} for row in rows]

    monkeypatch.setattr("app.main.categorize_dataframe_async", categorize)
    # Injected, so a category list saved in the local database cannot apply.
    configured_app = create_app(
        app_settings=configured_settings, data_store=DatasetStore()
    )
    upload_service = configured_app.state.upload_service

    categorized_rows = asyncio.run(
        upload_service.categorize([{"description": "Coffee at cafe"}])
    )

    assert categorized_rows[0]["category"] == "Unsorted"
    assert upload_service.determine_who("Payment, card 1234") == "Alex"
    assert upload_service.determine_who("Unmatched") == "Household"


def test_categorize_dataframe_batches_records_and_maps_indices(
    monkeypatch: MonkeyPatch,
) -> None:
    captured_batch_sizes: list[int] = []

    def fake_call_gemini_batch(
        batch: list[dict[str, object]], *args: Any, **kwargs: Any
    ) -> dict[int, str]:
        captured_batch_sizes.append(len(batch))
        return {int(cast(int, item["record_index"])): "Other" for item in batch}

    monkeypatch.setattr(gemini_service, "_call_gemini_batch", fake_call_gemini_batch)

    rows = [{"description": f"Expense {index}"} for index in range(52)]
    categorized_rows = gemini_service.categorize_dataframe(rows)

    assert len(categorized_rows) == 52
    assert captured_batch_sizes == [50, 2]
    assert categorized_rows[0]["category"] == "Other"
    assert categorized_rows[51]["category"] == "Other"


def test_categorize_dataframe_async_sends_batches_concurrently(
    monkeypatch: MonkeyPatch,
) -> None:
    batch_barrier = threading.Barrier(2)

    def fake_classify_batch(
        batch: list[dict[str, object]], start_index: int, *args: Any, **kwargs: Any
    ) -> dict[int, str]:
        batch_barrier.wait(timeout=1)
        return {start_index + offset: "Other" for offset in range(len(batch))}

    monkeypatch.setattr(gemini_service, "_classify_batch", fake_classify_batch)

    rows = [{"description": f"Expense {index}"} for index in range(52)]
    categorized_rows = asyncio.run(gemini_service.categorize_dataframe_async(rows))

    assert len(categorized_rows) == 52
    assert categorized_rows[0]["category"] == "Other"
    assert categorized_rows[51]["category"] == "Other"


def test_normalize_category_rejects_unknown_values_and_falls_back_to_other() -> None:
    assert normalize_category("Mystery Category") == "Other"


def test_categorize_dataframe_falls_back_when_gemini_is_unavailable(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        gemini_service, "_call_gemini_batch", lambda batch, *args, **kwargs: None
    )
    rows = [{"description": "Coffee at the cafe"}]
    categorized_rows = gemini_service.categorize_dataframe(rows)

    assert categorized_rows[0]["category"] == normalize_category("Food")


def test_categorize_dataframe_falls_back_when_gemini_call_raises(
    monkeypatch: MonkeyPatch,
) -> None:
    def explode(
        batch: list[dict[str, object]], *args: Any, **kwargs: Any
    ) -> dict[int, str]:
        raise RuntimeError("transient gemini failure")

    monkeypatch.setattr(gemini_service, "_call_gemini_batch", explode)

    rows = [{"description": "Coffee at the cafe"}]
    categorized_rows = gemini_service.categorize_dataframe(rows)

    assert categorized_rows[0]["category"] == normalize_category("Food")


def test_categorize_dataframe_retries_transient_gemini_failure(
    monkeypatch: MonkeyPatch,
) -> None:
    attempts = 0

    def fail_once(
        batch: list[dict[str, object]], *args: Any, **kwargs: Any
    ) -> dict[int, str]:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise TimeoutError("temporary timeout")
        return {int(cast(int, batch[0]["record_index"])): "Shopping"}

    monkeypatch.setattr(gemini_service, "_call_gemini_batch", fail_once)
    monkeypatch.setattr(gemini_service.time, "sleep", lambda _: None)

    categorized_rows = gemini_service.categorize_dataframe(
        [{"description": "Amazon store"}]
    )

    assert attempts == 2
    assert categorized_rows[0]["category"] == "Shopping"


def test_categorize_dataframe_uses_fallback_after_retry_limit(
    monkeypatch: MonkeyPatch,
) -> None:
    attempts = 0

    def always_times_out(
        batch: list[dict[str, object]], *args: Any, **kwargs: Any
    ) -> dict[int, str]:
        nonlocal attempts
        attempts += 1
        raise TimeoutError("temporary timeout")

    monkeypatch.setattr(gemini_service, "_call_gemini_batch", always_times_out)
    monkeypatch.setattr(gemini_service.time, "sleep", lambda _: None)

    categorized_rows = gemini_service.categorize_dataframe(
        [{"description": "Amazon store"}]
    )

    assert attempts == gemini_service.GEMINI_MAX_RETRIES + 1
    assert categorized_rows[0]["category"] == "Shopping"


def test_categorize_dataframe_falls_back_when_gemini_deadline_expires(
    monkeypatch: MonkeyPatch,
) -> None:
    attempts = 0

    def deadline_exceeded(
        batch: list[dict[str, object]], *args: Any, **kwargs: Any
    ) -> dict[int, str]:
        nonlocal attempts
        attempts += 1
        raise APIError(504, {"message": "Gemini request timed out"})

    monkeypatch.setattr(gemini_service, "_call_gemini_batch", deadline_exceeded)
    monkeypatch.setattr(gemini_service.time, "sleep", lambda _: None)

    categorized_rows = gemini_service.categorize_dataframe(
        [{"description": "Amazon store"}]
    )

    assert attempts == gemini_service.GEMINI_MAX_RETRIES + 1
    assert categorized_rows[0]["category"] == "Shopping"


def test_call_gemini_batch_uses_google_genai_client(
    monkeypatch: MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeModels:
        def generate_content(
            self, *, model: str, contents: str, config: Any
        ) -> SimpleNamespace:
            captured["model"] = model
            captured["contents"] = json.loads(contents)
            captured["config"] = config
            return SimpleNamespace(text='[{"record_index": 3, "category": "Shopping"}]')

    class FakeClient:
        def __init__(self, *, api_key: str, http_options: Any) -> None:
            captured["api_key"] = api_key
            captured["http_options"] = http_options
            self.models = FakeModels()

        def close(self) -> None:
            captured["closed"] = True

    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key")
    monkeypatch.setattr(gemini_service.genai, "Client", FakeClient)

    batch = [{"record_index": 3, "description": "Amazon store"}]
    assert gemini_service._call_gemini_batch(batch) == {3: "Shopping"}

    assert captured["api_key"] == "test-api-key"
    assert captured["model"] == gemini_service.GEMINI_MODEL
    assert captured["contents"] == batch
    assert (
        captured["http_options"].timeout == gemini_service.GEMINI_TIMEOUT_SECONDS * 1000
    )
    assert captured["closed"] is True
    config = captured["config"]
    assert config.temperature == 0.0
    assert config.response_mime_type == "application/json"
    assert config.system_instruction == gemini_service._batch_system_instruction()


def test_categorize_dataframe_async_falls_back_when_batch_times_out(
    monkeypatch: MonkeyPatch,
) -> None:
    async def timeout(awaitable: Any, **kwargs: Any) -> dict[int, str]:
        awaitable.close()
        raise TimeoutError

    monkeypatch.setattr(asyncio, "wait_for", timeout)

    categorized_rows = asyncio.run(
        gemini_service.categorize_dataframe_async([{"description": "Amazon store"}])
    )

    assert categorized_rows[0]["category"] == "Shopping"


def test_ui_route_serves_the_browser_page() -> None:
    response = cast(Any, client).get("/ui")

    assert response.status_code == 200
    assert "<title>Expense tracker · Spending insights</title>" in response.text
    assert '<div id="app"></div>' in response.text
    assert '<link rel="stylesheet" href="/static/frontend/app.css">' in response.text
    assert (
        '<script type="module" src="/static/frontend/app.js"></script>' in response.text
    )


def test_upload_returns_downloadable_csv_file() -> None:
    csv_content = "date,amount,description\n2026-07-01,-15.50,PAS543 Coffee Shop\n"

    async def categorize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{**row, "category": "Food"} for row in rows]

    upload_app = create_app(data_store=DatasetStore(), categorizer=categorize)
    with TestClient(upload_app) as upload_client:
        response = upload_client.post(
            "/upload",
            files={"file": ("expenses.csv", csv_content.encode("utf-8"), "text/csv")},
        )

        assert response.status_code == 200
        payload = response.json()
        download_id = payload["download_id"]
        assert download_id
        assert payload["preview"][0]["who"] == "Roman"

        download_response = upload_client.get(f"/download/{download_id}")
        assert download_response.status_code == 200
        assert "who" in download_response.text
        assert "category" in download_response.text
