from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.db.base import Base
from app.db.session import create_session_factory
from app.main import create_app
from app.services.database_dataset_store import DatabaseDatasetStore
from app.services.dataset_store import DatasetStore

STATEMENT = (
    b"date,amount,description\n2026-06-01,-10.00,Grocery\n2026-07-04,-20.00,Bakery\n"
)


async def _categorize_as_food(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "category": "Food"} for row in rows]


@pytest.fixture(params=["memory", "database"])
def app(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[FastAPI]:
    engine = None
    if request.param == "database":
        engine, factory = create_session_factory(f"sqlite:///{tmp_path / 'ledger.db'}")
        Base.metadata.create_all(engine)
        store = DatabaseDatasetStore(factory)
    else:
        store = DatasetStore()
    app = create_app(
        data_store=store,
        categorizer=_categorize_as_food,
        who_resolver=lambda _description: "Household",
        downloads_dir=tmp_path / "downloads",
    )
    yield app
    if engine is not None:
        engine.dispose()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _upload(client: TestClient, content: bytes = STATEMENT) -> dict[str, Any]:
    response = client.post("/upload", files={"file": ("bank.csv", content, "text/csv")})
    assert response.status_code == 200
    return response.json()


def _expense(client: TestClient, description: str) -> dict[str, Any]:
    items = client.get("/expenses").json()["items"]
    return next(item for item in items if item["description"] == description)


def _recategorize(client: TestClient, description: str, category: str) -> Any:
    expense_id = _expense(client, description)["expense_id"]
    return client.patch(f"/expenses/{expense_id}", json={"category": category})


def test_lists_the_configured_categories(client: TestClient) -> None:
    assert client.get("/categories").json() == {
        "categories": ["Food", "Transport", "Utilities", "Shopping", "Other"]
    }


def test_recategorizing_updates_history_reports_and_export(client: TestClient) -> None:
    _upload(client)
    expense_id = _expense(client, "Grocery")["expense_id"]

    response = _recategorize(client, "Grocery", "Shopping")

    assert response.status_code == 200
    assert response.json()["expense_id"] == expense_id
    assert response.json()["category"] == "Shopping"
    assert _expense(client, "Grocery")["category"] == "Shopping"
    assert _expense(client, "Bakery")["category"] == "Food"
    filtered = client.get("/expenses", params={"category": "Shopping"}).json()
    assert [item["description"] for item in filtered["items"]] == ["Grocery"]
    summary = client.get("/expenses/summary").json()
    assert {item["name"]: item["amount"] for item in summary["categories"]} == {
        "Food": 20.0,
        "Shopping": 10.0,
    }
    export = client.get("/expenses/export").text
    assert "Shopping" in export
    assert "expense_id" not in export


@pytest.mark.parametrize("category", ["Unknown", "", "food"])
def test_rejects_a_category_that_is_not_configured(
    client: TestClient, category: str
) -> None:
    _upload(client)

    response = _recategorize(client, "Grocery", category)

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid category."
    assert _expense(client, "Grocery")["category"] == "Food"


def test_rejects_an_unknown_expense(client: TestClient) -> None:
    response = client.patch("/expenses/999", json={"category": "Food"})

    assert response.status_code == 404
    assert response.json()["detail"] == "Expense not found."


@pytest.mark.parametrize("expense_id", ["abc", "0", "99999999999999999999"])
def test_rejects_a_malformed_expense_id(client: TestClient, expense_id: str) -> None:
    response = client.patch(f"/expenses/{expense_id}", json={"category": "Food"})

    assert response.status_code == 422


def test_reimporting_keeps_the_manual_category(client: TestClient) -> None:
    _upload(client)
    _recategorize(client, "Grocery", "Shopping")

    repeated = _upload(client)
    _upload(client, STATEMENT + b"2026-08-04,-30.00,Coffee\n")

    assert repeated["new_transaction_count"] == 0
    assert _expense(client, "Grocery")["category"] == "Shopping"
    assert client.get("/expenses").json()["total_count"] == 3


def test_download_reflects_a_category_changed_after_an_earlier_download(
    app: FastAPI, client: TestClient
) -> None:
    download_id = _upload(client)["download_id"]
    if not getattr(
        app.state.upload_service.dataset_store,
        "supports_download_regeneration",
        False,
    ):
        pytest.skip("Only persistent ledgers regenerate downloads")
    assert "Shopping" not in client.get(f"/download/{download_id}").text

    _recategorize(client, "Grocery", "Shopping")

    assert "Shopping" in client.get(f"/download/{download_id}").text
    assert not list(app.state.upload_service.downloads_dir.glob("*.tmp"))


def test_reports_an_unavailable_ledger(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_args: object) -> None:
        raise SQLAlchemyError("database is locked")

    store = app.state.expense_history_service.ledger_store
    monkeypatch.setattr(store, "update_category", fail)

    response = client.patch("/expenses/1", json={"category": "Food"})

    assert response.status_code == 503
    assert response.json()["detail"] == "The expense ledger is temporarily unavailable."
