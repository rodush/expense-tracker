from __future__ import annotations

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.dataset_store import DatasetStore
from app.services.upload_service import MAX_UPLOAD_SIZE_BYTES

STATEMENT = b"date,amount,description\n2026-07-01,-15.50,Coffee\n"


async def _categorize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "category": "Food"} for row in rows]


@pytest.fixture
def client():
    app = create_app(data_store=DatasetStore(), categorizer=_categorize)
    with TestClient(app) as test_client:
        yield test_client


def _upload(client: TestClient, headers: dict[str, str] | None = None):
    return client.post(
        "/upload", files={"file": ("a.csv", STATEMENT)}, headers=headers or {}
    )


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://attacker.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site", "Origin": "http://localhost:5500"},
    ],
)
def test_rejects_writes_from_other_websites(client, headers) -> None:
    response = _upload(client, headers)

    assert response.status_code == 403
    assert client.get("/expenses").json()["total_count"] == 0


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "http://testserver"},
        {"Sec-Fetch-Site": "same-origin", "Origin": "https://behind.proxy.example"},
    ],
)
def test_accepts_writes_from_the_application_itself(client, headers) -> None:
    assert _upload(client, headers).status_code == 200


def test_rejects_unconfigured_host_names(client) -> None:
    response = client.get("/expenses", headers={"Host": "attacker.example"})

    assert response.status_code == 400


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1", "[::1]:8000"])
def test_accepts_loopback_host_names(client, host) -> None:
    assert client.get("/expenses", headers={"Host": host}).status_code == 200


def test_allowed_hosts_are_configurable(monkeypatch) -> None:
    monkeypatch.setenv("ALLOWED_HOSTS", " expenses.home.example , localhost ")

    assert Settings().allowed_hosts == ("expenses.home.example", "localhost")


@pytest.mark.parametrize("value", ["  ", "host.example:8000", "*example.com"])
def test_rejects_unusable_allowed_hosts(monkeypatch, value) -> None:
    monkeypatch.setenv("ALLOWED_HOSTS", value)

    with pytest.raises(ValueError, match="ALLOWED_HOSTS"):
        Settings()


def test_settings_representation_hides_secrets() -> None:
    settings = Settings(
        gemini_api_key="placeholder-key",
        database_url="postgresql://user:placeholder-password@db/expenses",
    )

    assert "placeholder" not in repr(settings)


def test_grants_no_cross_origin_access(client) -> None:
    response = client.get("/expenses", headers={"Origin": "http://localhost:5500"})

    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("path", ["/", "/expenses", "/missing"])
def test_sends_browser_security_headers(client, path) -> None:
    headers = client.get(path).headers

    assert "default-src 'self'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cache-control"] == "no-store"


def test_security_headers_cover_rejected_requests(client) -> None:
    response = client.get("/expenses", headers={"Host": "attacker.example"})

    assert response.headers["x-content-type-options"] == "nosniff"


def test_has_no_websocket_relay(client) -> None:
    assert not [
        route for route in client.app.routes if getattr(route, "path", "") == "/ws"
    ]


def test_rejects_oversized_request_bodies_before_parsing(client) -> None:
    response = client.post(
        "/upload",
        files={"file": ("a.csv", b"x" * (MAX_UPLOAD_SIZE_BYTES + 200_000))},
    )

    assert response.status_code == 413
    assert response.json() == {"detail": "Uploaded file is too large."}


def test_rejects_oversized_bodies_of_undeclared_length(client) -> None:
    def chunks():
        yield (
            b'--b\r\nContent-Disposition: form-data; name="file"; '
            b'filename="a.csv"\r\n\r\n'
        )
        for _ in range(7):
            yield b"x" * 1024 * 1024
        yield b"\r\n--b--\r\n"

    response = client.post(
        "/upload",
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=b"},
    )

    assert response.status_code == 413


@pytest.mark.parametrize("request_id", ["x" * 500, "two words", "a;b"])
def test_replaces_unsafe_request_ids(client, request_id) -> None:
    response = client.get("/health", headers={"X-Request-ID": request_id})

    assert response.headers["x-request-id"] != request_id
    assert len(response.headers["x-request-id"]) == 36


@pytest.mark.parametrize("log_format", ["json", "text"])
def test_unexpected_errors_are_reported_without_their_message(
    monkeypatch, capsys, log_format
) -> None:
    async def explode(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        raise KeyError("private-transaction-description")

    root_logger = logging.getLogger()
    monkeypatch.setattr(root_logger, "handlers", [])
    monkeypatch.setenv("LOG_FORMAT", log_format)
    app = create_app(data_store=DatasetStore(), categorizer=explode)

    with TestClient(app) as client:
        response = _upload(client)

    assert response.status_code == 500
    assert response.json() == {"detail": "Unexpected server error."}
    assert response.headers["x-request-id"]
    logged = capsys.readouterr().out
    assert "KeyError" in logged
    assert "explode" in logged
    assert "private-transaction-description" not in logged


def test_reconfiguring_text_logging_does_not_duplicate_output(monkeypatch) -> None:
    root_logger = logging.getLogger()
    monkeypatch.setattr(root_logger, "handlers", [])
    monkeypatch.setenv("LOG_FORMAT", "text")

    create_app(data_store=DatasetStore())
    create_app(data_store=DatasetStore())

    assert len(root_logger.handlers) == 1


@pytest.mark.parametrize(
    "host",
    ["192.168.1.122:8000", "10.0.0.5", "172.16.4.2:80", "[fd00::5]:8000"],
)
def test_is_reachable_by_private_network_address(client, host) -> None:
    response = _upload(client, {"Host": host, "Origin": f"http://{host}"})

    assert response.status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "8.8.8.8",
        "[::ffff:8.8.8.8]",
        "192.168.1.122.attacker.example",
        "attacker.example@192.168.1.122",
        "[not-an-address]",
    ],
)
def test_rejects_hosts_that_only_resemble_private_addresses(client, host) -> None:
    assert client.get("/expenses", headers={"Host": host}).status_code == 400


def test_rejects_writes_from_another_device_on_the_network(client) -> None:
    response = _upload(
        client, {"Host": "192.168.1.122:8000", "Origin": "http://192.168.1.66"}
    )

    assert response.status_code == 403
