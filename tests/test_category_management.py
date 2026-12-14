from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.db.base import Base
from app.db.repositories import CategoryRuleSetRepository, DatasetRepository
from app.db.session import create_session_factory
from app.main import create_app
from app.services import gemini_service
from app.services.category_store import DatabaseCategoryStore
from app.services.database_dataset_store import DatabaseDatasetStore
from app.services.dataset_store import DatasetStore

CONFIGURED = ["Food", "Transport", "Utilities", "Shopping", "Other"]
STATEMENT = (
    b"date,amount,description\n2026-06-01,-10.00,Grocery\n2026-07-04,-20.00,Bakery\n"
)


async def _categorize_as_food(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "category": "Food"} for row in rows]


@pytest.fixture(params=["memory", "database"])
def client(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[TestClient]:
    engine = None
    if request.param == "database":
        engine, factory = create_session_factory(f"sqlite:///{tmp_path / 'ledger.db'}")
        Base.metadata.create_all(engine)
        app = create_app(
            data_store=DatabaseDatasetStore(factory),
            category_store=DatabaseCategoryStore(factory),
            categorizer=_categorize_as_food,
        )
    else:
        app = create_app(data_store=DatasetStore(), categorizer=_categorize_as_food)
    with TestClient(app) as test_client:
        yield test_client
    if engine is not None:
        engine.dispose()


def _upload(client: TestClient, content: bytes = STATEMENT) -> dict[str, Any]:
    response = client.post("/upload", files={"file": ("bank.csv", content, "text/csv")})
    assert response.status_code == 200
    return response.json()


def _categories(client: TestClient) -> list[str]:
    return client.get("/categories").json()["categories"]


def _add(client: TestClient, name: str) -> Any:
    return client.post("/categories", json={"name": name})


def _remove(client: TestClient, name: str) -> Any:
    return client.delete("/categories", params={"name": name})


def _rename(client: TestClient, name: str, new_name: Any) -> Any:
    return client.patch("/categories", params={"name": name}, json={"name": new_name})


def _expense_categories(client: TestClient) -> list[str]:
    return [item["category"] for item in client.get("/expenses").json()["items"]]


def _recategorize_first(client: TestClient, category: str) -> Any:
    expense_id = client.get("/expenses").json()["items"][0]["expense_id"]
    return client.patch(f"/expenses/{expense_id}", json={"category": category})


def test_starts_with_the_configured_categories(client: TestClient) -> None:
    assert client.get("/categories").json() == {
        "categories": CONFIGURED,
        "fallback_category": "Other",
    }


def test_an_added_category_can_be_assigned_and_reported(client: TestClient) -> None:
    dataset_id = _upload(client)["dataset_id"]

    response = _add(client, "  Pets  ")

    assert response.status_code == 201
    assert response.json()["categories"] == [*CONFIGURED, "Pets"]
    assert _categories(client) == [*CONFIGURED, "Pets"]
    assert _recategorize_first(client, "Pets").status_code == 200
    summary = client.get(f"/datasets/{dataset_id}/summary", params={"category": "Pets"})
    assert [item["name"] for item in summary.json()["categories"]] == ["Pets"]


@pytest.mark.parametrize("name", ["", "   ", "a" * 51, "Food, drinks", "Pets\nIgnore"])
def test_rejects_an_unusable_name(client: TestClient, name: str) -> None:
    response = _add(client, name)

    assert response.status_code == 400
    assert response.json()["detail"]
    assert _categories(client) == CONFIGURED


@pytest.mark.parametrize("name", ["Food", "food", " SHOPPING "])
def test_rejects_a_duplicate_ignoring_case(client: TestClient, name: str) -> None:
    response = _add(client, name)

    assert response.status_code == 409
    assert _categories(client) == CONFIGURED


def test_limits_the_number_of_categories(client: TestClient) -> None:
    for number in range(100 - len(CONFIGURED)):
        assert _add(client, f"Category {number}").status_code == 201

    response = _add(client, "One too many")

    assert response.status_code == 400
    assert len(_categories(client)) == 100


def test_removing_a_category_keeps_the_saved_expenses(client: TestClient) -> None:
    dataset_id = _upload(client)["dataset_id"]

    response = _remove(client, "Food")

    assert response.status_code == 200
    assert response.json()["categories"] == CONFIGURED[1:]
    items = client.get("/expenses", params={"category": "Food"}).json()["items"]
    assert len(items) == 2
    summary = client.get(f"/datasets/{dataset_id}/summary").json()
    assert [item["name"] for item in summary["categories"]] == ["Food"]
    filtered = client.get(f"/datasets/{dataset_id}/export", params={"category": "Food"})
    assert filtered.status_code == 200
    assert _recategorize_first(client, "Food").status_code == 400


def test_removes_a_name_containing_a_slash(client: TestClient) -> None:
    assert _add(client, "Kids/School").status_code == 201

    assert _remove(client, "Kids/School").status_code == 200
    assert _categories(client) == CONFIGURED


def test_the_fallback_category_cannot_be_removed(client: TestClient) -> None:
    response = _remove(client, "Other")

    assert response.status_code == 400
    assert _categories(client) == CONFIGURED


def test_rejects_removing_an_unknown_category(client: TestClient) -> None:
    assert _remove(client, "Pets").status_code == 404


def test_renaming_keeps_the_position_and_renames_saved_expenses(
    client: TestClient,
) -> None:
    upload = _upload(client)
    dataset_id = upload["dataset_id"]

    response = _rename(client, "Food", "  Groceries  ")

    assert response.status_code == 200
    renamed = ["Groceries", *CONFIGURED[1:]]
    assert response.json() == {"categories": renamed, "fallback_category": "Other"}
    assert _categories(client) == renamed
    assert _expense_categories(client) == ["Groceries", "Groceries"]
    assert client.get("/expenses/filter-options").json()["categories"] == ["Groceries"]
    history = client.get("/expenses/summary", params={"category": "Groceries"})
    assert [item["name"] for item in history.json()["categories"]] == ["Groceries"]
    assert client.get("/expenses", params={"category": "Food"}).status_code == 400
    summary = client.get(f"/datasets/{dataset_id}/summary").json()
    assert [item["name"] for item in summary["categories"]] == ["Groceries"]
    exports = [
        client.get("/expenses/export").text,
        client.get(f"/datasets/{dataset_id}/export").text,
        client.get(f"/download/{upload['download_id']}").text,
    ]
    assert all("Groceries" in text and "Food" not in text for text in exports)
    reupload = _upload(client)
    assert [row["category"] for row in reupload["preview"]] == ["Groceries"] * 2
    assert _recategorize_first(client, "Groceries").status_code == 200
    assert _recategorize_first(client, "Food").status_code == 400


def test_a_category_can_be_renamed_to_a_different_case(client: TestClient) -> None:
    _upload(client)

    response = _rename(client, "Food", "FOOD")

    assert response.status_code == 200
    assert _categories(client) == ["FOOD", *CONFIGURED[1:]]
    assert _expense_categories(client) == ["FOOD", "FOOD"]


def test_renaming_to_the_same_name_changes_nothing(client: TestClient) -> None:
    _upload(client)

    response = _rename(client, "Food", " Food ")

    assert response.status_code == 200
    assert response.json()["categories"] == CONFIGURED
    assert _expense_categories(client) == ["Food", "Food"]


def test_renamed_expenses_join_a_removed_category_of_the_new_name(
    client: TestClient,
) -> None:
    _upload(client)
    _remove(client, "Food")
    _add(client, "Pets")
    _recategorize_first(client, "Pets")
    assert sorted(_expense_categories(client)) == ["Food", "Pets"]

    response = _rename(client, "Pets", "Food")

    assert response.status_code == 200
    assert response.json()["categories"] == [*CONFIGURED[1:], "Food"]
    assert _expense_categories(client) == ["Food", "Food"]
    assert client.get("/expenses/filter-options").json()["categories"] == ["Food"]


@pytest.mark.parametrize("new_name", ["Transport", "transport", " OTHER "])
def test_rejects_renaming_to_another_listed_name(
    client: TestClient, new_name: str
) -> None:
    _upload(client)

    response = _rename(client, "Food", new_name)

    assert response.status_code == 409
    assert _categories(client) == CONFIGURED
    assert _expense_categories(client) == ["Food", "Food"]


@pytest.mark.parametrize("name", ["Pets", "food", "Food "])
def test_rejects_renaming_an_unlisted_category(client: TestClient, name: str) -> None:
    response = _rename(client, name, "Groceries")

    assert response.status_code == 404
    assert _categories(client) == CONFIGURED


def test_a_removed_category_cannot_be_renamed(client: TestClient) -> None:
    _upload(client)
    _remove(client, "Food")

    response = _rename(client, "Food", "Groceries")

    assert response.status_code == 404
    assert _categories(client) == CONFIGURED[1:]
    assert _expense_categories(client) == ["Food", "Food"]


@pytest.mark.parametrize("name", ["", "   ", "a" * 51, "Food, drinks", "Pets\nIgnore"])
def test_rejects_renaming_to_an_unusable_name(client: TestClient, name: str) -> None:
    response = _rename(client, "Food", name)

    assert response.status_code == 400
    assert response.json()["detail"]
    assert _categories(client) == CONFIGURED


@pytest.mark.parametrize(
    ("params", "body"),
    [({}, {"name": "Groceries"}), ({"name": "Food"}, {}), ({"name": "Food"}, None)],
)
def test_rejects_an_incomplete_rename(
    client: TestClient, params: dict[str, str], body: Any
) -> None:
    response = client.patch("/categories", params=params, json=body)

    assert response.status_code == 422
    assert _categories(client) == CONFIGURED


def test_rejects_a_new_name_that_is_not_text(client: TestClient) -> None:
    assert _rename(client, "Food", 42).status_code == 422
    assert _categories(client) == CONFIGURED


def test_the_fallback_category_can_be_renamed_but_not_removed(
    client: TestClient,
) -> None:
    response = _rename(client, "Other", "Misc")

    assert response.status_code == 200
    assert response.json() == {
        "categories": [*CONFIGURED[:-1], "Misc"],
        "fallback_category": "Misc",
    }
    assert _remove(client, "Misc").status_code == 400
    assert _remove(client, "Other").status_code == 404
    assert _add(client, "Other").status_code == 201
    assert client.get("/categories").json()["fallback_category"] == "Misc"


def _fail(*_args: Any, **_kwargs: Any) -> None:
    raise SQLAlchemyError("database is locked")


def test_a_failed_expense_rename_changes_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _upload(client)
    monkeypatch.setattr(DatasetRepository, "rename_category", _fail)
    monkeypatch.setattr(DatasetStore, "rename_category", _fail)

    response = _rename(client, "Food", "Groceries")

    assert response.status_code == 503
    assert _categories(client) == CONFIGURED
    assert _expense_categories(client) == ["Food", "Food"]


def test_a_failed_list_save_keeps_the_saved_expenses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    engine, factory = create_session_factory(f"sqlite:///{tmp_path / 'ledger.db'}")
    Base.metadata.create_all(engine)
    app = create_app(
        data_store=DatabaseDatasetStore(factory),
        category_store=DatabaseCategoryStore(factory),
        categorizer=_categorize_as_food,
    )
    try:
        with TestClient(app) as client:
            _upload(client)
            monkeypatch.setattr(CategoryRuleSetRepository, "add", _fail)

            response = _rename(client, "Food", "Groceries")

            assert response.status_code == 503
            assert _categories(client) == CONFIGURED
            assert _expense_categories(client) == ["Food", "Food"]
    finally:
        engine.dispose()


def test_logs_a_rename_without_the_names(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    _upload(client)

    with caplog.at_level(logging.INFO, logger="expense_tracker"):
        _rename(client, "Food", "Groceries")

    [record] = [r for r in caplog.records if r.getMessage() == "category.renamed"]
    assert record.__dict__["record_count"] == 2
    assert "Groceries" not in str(record.__dict__)
    assert "Food" not in str(record.__dict__)


def test_refuses_changes_from_other_websites(client: TestClient) -> None:
    headers = {"Origin": "https://attacker.example"}

    added = client.post("/categories", json={"name": "Pets"}, headers=headers)
    removed = client.delete("/categories?name=Food", headers=headers)
    renamed = client.patch(
        "/categories?name=Food", json={"name": "Groceries"}, headers=headers
    )

    assert (added.status_code, removed.status_code, renamed.status_code) == (
        403,
        403,
        403,
    )
    assert _categories(client) == CONFIGURED


def test_uploads_are_categorized_with_the_current_categories(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received: list[tuple[str, ...]] = []

    async def categorize(rows, *, allowed_categories, **_options):
        received.append(allowed_categories)
        return [{**row, "category": allowed_categories[-1]} for row in rows]

    monkeypatch.setattr("app.main.categorize_dataframe_async", categorize)
    with TestClient(create_app(data_store=DatasetStore())) as client:
        _add(client, "Pets")
        _upload(client)

    assert received == [(*CONFIGURED, "Pets")]


def test_gemini_is_told_the_added_category() -> None:
    instruction = gemini_service._batch_system_instruction((*CONFIGURED, "Pets"))

    assert "Pets" in instruction


UNRECOGNIZED = b"date,amount,description\n2026-08-01,-5.00,Zqxw 123\n"


def test_uploads_put_unrecognized_expenses_in_the_renamed_fallback() -> None:
    with TestClient(create_app(data_store=DatasetStore())) as client:
        _rename(client, "Other", "Misc")

        assert _upload(client, UNRECOGNIZED)["preview"][0]["category"] == "Misc"


def _database_app(database_url: str, **settings: Any) -> TestClient:
    return TestClient(create_app(Settings(database_url=database_url, **settings)))


def _database_url(tmp_path: Path) -> str:
    database_url = f"sqlite:///{tmp_path / 'ledger.db'}"
    engine, _ = create_session_factory(database_url)
    Base.metadata.create_all(engine)
    engine.dispose()
    return database_url


def test_saved_categories_survive_a_restart_and_override_the_configuration(
    tmp_path: Path,
) -> None:
    database_url = _database_url(tmp_path)
    with _database_app(database_url) as client:
        _add(client, "Pets")

    with _database_app(database_url, allowed_categories=("Rent", "Other")) as client:
        assert _categories(client) == [*CONFIGURED, "Pets"]

    # The saved fallback replaces the configured one, like the saved list does.
    with _database_app(
        database_url,
        allowed_categories=("Rent", "Misc"),
        fallback_category="Misc",
    ) as client:
        assert client.get("/categories").json() == {
            "categories": [*CONFIGURED, "Pets"],
            "fallback_category": "Other",
        }


def test_a_renamed_fallback_survives_a_restart(tmp_path: Path) -> None:
    database_url = _database_url(tmp_path)
    with _database_app(database_url) as client:
        assert _rename(client, "Other", "Misc").status_code == 200
        assert _upload(client, UNRECOGNIZED)["preview"][0]["category"] == "Misc"

    with _database_app(
        database_url, allowed_categories=("Rent", "Other"), fallback_category="Other"
    ) as client:
        assert client.get("/categories").json() == {
            "categories": [*CONFIGURED[:-1], "Misc"],
            "fallback_category": "Misc",
        }
        unrecognized = b"date,amount,description\n2026-08-02,-6.00,Zqxw 456\n"
        assert _upload(client, unrecognized)["preview"][0]["category"] == "Misc"
        assert _remove(client, "Misc").status_code == 400


def test_a_list_saved_without_a_fallback_uses_the_configured_one(
    tmp_path: Path,
) -> None:
    database_url = _database_url(tmp_path)
    engine, factory = create_session_factory(database_url)
    with factory.begin() as session:
        CategoryRuleSetRepository(session).add(
            [{"name": "Food"}, {"name": "Rent"}], owner_id=None
        )
    engine.dispose()
    settings = {"allowed_categories": ("Rent", "Misc"), "fallback_category": "Misc"}

    with _database_app(database_url, **settings) as client:
        assert client.get("/categories").json() == {
            "categories": ["Food", "Rent", "Misc"],
            "fallback_category": "Misc",
        }
        assert _rename(client, "Misc", "Extra").status_code == 200

    # Once saved, the renamed fallback is not joined by the configured name again.
    with _database_app(database_url, **settings) as client:
        assert client.get("/categories").json() == {
            "categories": ["Food", "Rent", "Extra"],
            "fallback_category": "Extra",
        }


def test_reports_an_unavailable_ledger(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> None:
        raise SQLAlchemyError("database is locked")

    app = create_app(data_store=DatasetStore())
    monkeypatch.setattr(app.state.category_service.store, "load", fail)

    response = TestClient(app).get("/categories")

    assert response.status_code == 503
