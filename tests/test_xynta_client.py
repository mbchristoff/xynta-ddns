"""Tests for XyntaClient retry behaviour."""
from __future__ import annotations

import asyncio
import os
from unittest.mock import patch

import httpx
import pytest

os.environ.setdefault("DDNS_XYNTA_API_USER_ID", "test-user-id")
os.environ.setdefault("DDNS_XYNTA_API_IP_HASH", "test-ip-hash")
os.environ.setdefault("DDNS_XYNTA_API_URL", "https://api.xynta.example/")

from app.xynta_client import XyntaClient, XyntaClientError  # noqa: E402

RECORDS = [{"name": "@", "type": "A", "value": "1.2.3.4", "ttl": 3600}]
SHOW_OK = {"0": {"status": "success", "results": [{"dns_zone": {"records": RECORDS}}]}}
EDIT_OK = {"0": {"status": "success"}}


@pytest.fixture(autouse=True)
def fast_retries():
    with (
        patch("app.settings.settings.xynta_max_attempts", 3),
        patch("app.settings.settings.xynta_retry_backoff", 0),
    ):
        yield


def make_transport(*outcomes):
    """Return (transport, calls) that replays *outcomes* in order.

    Each outcome is an exception class to raise or an httpx.Response to return.
    """
    calls: list[httpx.Request] = []
    queue = list(outcomes)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        outcome = queue.pop(0)
        if isinstance(outcome, type) and issubclass(outcome, Exception):
            raise outcome("simulated", request=request)
        return outcome

    return httpx.MockTransport(handler), calls


def test_read_timeout_is_retried():
    transport, calls = make_transport(httpx.ReadTimeout, httpx.Response(200, json=SHOW_OK))
    records = asyncio.run(XyntaClient(transport).show_dns_zone("example", "nl"))
    assert records == RECORDS
    assert len(calls) == 2


def test_server_error_is_retried():
    transport, calls = make_transport(
        httpx.Response(503), httpx.ConnectError, httpx.Response(200, json=EDIT_OK)
    )
    asyncio.run(XyntaClient(transport).edit_dns_zone("example", "nl", RECORDS))
    assert len(calls) == 3


def test_gives_up_after_max_attempts():
    transport, calls = make_transport(httpx.ReadTimeout, httpx.ReadTimeout, httpx.ReadTimeout)
    with pytest.raises(XyntaClientError, match="after 3 attempt"):
        asyncio.run(XyntaClient(transport).show_dns_zone("example", "nl"))
    assert len(calls) == 3


def test_client_error_is_not_retried():
    transport, calls = make_transport(httpx.Response(403))
    with pytest.raises(XyntaClientError, match="HTTP 403"):
        asyncio.run(XyntaClient(transport).show_dns_zone("example", "nl"))
    assert len(calls) == 1


def test_invalid_json_raises_client_error():
    transport, _ = make_transport(httpx.Response(200, text="<html>maintenance</html>"))
    with pytest.raises(XyntaClientError, match="invalid JSON"):
        asyncio.run(XyntaClient(transport).show_dns_zone("example", "nl"))
