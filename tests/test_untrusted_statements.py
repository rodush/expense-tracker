from __future__ import annotations

import csv
import zipfile
from io import BytesIO, StringIO
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.dataset_store import DatasetStore
from app.services.statement_reader import MAX_COLUMNS, MAX_EXPANDED_BYTES, MAX_ROWS


async def _categorize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "category": "Food"} for row in rows]


@pytest.fixture
def client():
    app = create_app(data_store=DatasetStore(), categorizer=_categorize)
    with TestClient(app) as test_client:
        yield test_client


def _upload(client: TestClient, content: bytes, filename: str = "a.csv"):
    return client.post("/upload", files={"file": (filename, content)})


def _workbook(**columns: list[Any]) -> bytes:
    output = BytesIO()
    pd.DataFrame(columns).to_excel(output, index=False)
    return output.getvalue()


def test_accepts_xlsx_statements(client) -> None:
    content = _workbook(
        date=[pd.Timestamp("2026-07-01")], amount=[-4.5], description=["Coffee"]
    )

    response = _upload(client, content, "a.xlsx")

    assert response.status_code == 200
    assert response.json()["preview"][0]["date"] == "2026-07-01"


def test_rejects_a_blank_date_cell_in_a_workbook(client) -> None:
    content = _workbook(
        date=[pd.Timestamp("2026-07-01"), None],
        amount=[-1, -2],
        description=["x", "y"],
    )

    response = _upload(client, content, "a.xlsx")

    assert response.status_code == 400
    assert client.get("/expenses").json()["total_count"] == 0


def test_rejects_a_workbook_that_expands_too_far(client) -> None:
    output = BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/bomb.xml", b"0" * (MAX_EXPANDED_BYTES + 1))

    response = _upload(client, output.getvalue(), "a.xlsx")

    assert response.status_code == 413


@pytest.mark.parametrize("filename", ["a.xlsx", "a.xls"])
def test_rejects_a_damaged_workbook(client, filename) -> None:
    assert _upload(client, b"PK\x03\x04 damaged", filename).status_code == 400


def test_rejects_a_statement_with_too_many_rows(client) -> None:
    content = b"date,amount,description\n" + b"2026-07-01,-1,x\n" * (MAX_ROWS + 1)

    response = _upload(client, content)

    assert response.status_code == 413
    assert "rows" in response.json()["detail"]


def test_rejects_a_statement_with_too_many_columns(client) -> None:
    extra = ",".join(f"c{index}" for index in range(MAX_COLUMNS))
    content = f"date,amount,description,{extra}\n".encode()

    assert _upload(client, content).status_code == 400


@pytest.mark.parametrize(
    "header",
    ["date,Transactiedatum,amount,description", "date,amount,Amount,description"],
)
def test_rejects_ambiguous_duplicate_columns(client, header) -> None:
    content = f"{header}\n2026-07-01,-1,-1,x\n".encode()

    response = _upload(client, content)

    assert response.status_code == 400
    assert "Duplicate columns" in response.json()["detail"]


@pytest.mark.parametrize("amount", ["-1e20", "-10000000000", "-1e999999"])
def test_rejects_amounts_the_ledger_cannot_hold(client, amount) -> None:
    content = f"date,amount,description\n2026-07-01,{amount},x\n".encode()

    assert _upload(client, content).status_code == 400


def test_stores_non_finite_extra_values_as_empty(client) -> None:
    content = b"date,amount,description,balance\n2026-07-01,-1,x,inf\n"

    assert _upload(client, content).status_code == 200
    assert client.get("/expenses").json()["items"][0]["balance"] is None
    assert "inf" not in client.get("/expenses/export").text


FORMULAS = ["=1+1", "+cmd|' /C calc'!A0", "-2+3", "@SUM(A1)", "\t=1", "\r=1"]


@pytest.mark.parametrize("formula", FORMULAS)
def test_every_csv_export_neutralizes_spreadsheet_formulas(client, formula) -> None:
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["date", "amount", "description", "=header"])
    writer.writerow(["2026-07-01", "-1", formula, "-12,50"])
    dataset_id = _upload(client, output.getvalue().encode()).json()["dataset_id"]

    for url in (
        "/expenses/export",
        f"/datasets/{dataset_id}/export",
        f"/download/{dataset_id}",
    ):
        header, row = csv.reader(StringIO(client.get(url).text, newline=""))
        exported = dict(zip(header, row, strict=True))
        assert exported["description"] == f"'{formula}", url
        assert "'=header" in header, url
        # Plain signed numbers are data, not formulas.
        assert exported["'=header"] == "-12,50", url
        assert exported["amount"] == "1.0", url
