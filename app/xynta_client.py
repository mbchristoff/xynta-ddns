import asyncio
import json
import logging
from typing import Any
import httpx

from .settings import settings

logger = logging.getLogger(__name__)


class XyntaClientError(Exception):
    """Raised when the Xynta API returns an error or an unexpected response."""


class XyntaClient:
    """Thin async client for the Xynta HostFact Domains API."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._api_url = settings.xynta_api_url.rstrip("/") + "/"
        self._user_id = settings.xynta_api_user_id
        self._ip_hash = settings.xynta_api_ip_hash
        self._transport = transport

    def _base_payload(self) -> dict[str, Any]:
        return {
            "uid": self._user_id,
            "hash": self._ip_hash,
            "m": "domains",
        }

    async def _post(self, action: str, form_payload: dict[str, str]) -> Any:
        """POST *form_payload* to the API and return the decoded JSON body.

        Timeouts, connection errors and 5xx responses are retried with
        exponential backoff. Every failure is raised as XyntaClientError.
        """
        attempts = max(1, settings.xynta_max_attempts)
        async with httpx.AsyncClient(
            timeout=settings.xynta_timeout, transport=self._transport
        ) as client:
            for attempt in range(1, attempts + 1):
                try:
                    response = await client.post(self._api_url, data=form_payload)
                    if response.status_code < 500:
                        break
                    error = f"HTTP {response.status_code}"
                except httpx.TransportError as exc:
                    error = f"{type(exc).__name__} {exc}".strip()

                if attempt == attempts:
                    logger.error("%s failed after %d attempt(s): %s", action, attempts, error)
                    raise XyntaClientError(
                        f"{action} failed after {attempts} attempt(s): {error}"
                    )
                delay = settings.xynta_retry_backoff * 2 ** (attempt - 1)
                logger.warning(
                    "%s attempt %d/%d failed (%s), retrying in %.1fs",
                    action, attempt, attempts, error, delay,
                )
                await asyncio.sleep(delay)

        if response.is_error:
            raise XyntaClientError(f"{action} failed: HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise XyntaClientError(f"{action} returned invalid JSON: {response.text[:200]}")

    async def show_dns_zone(self, domain: str, tld: str) -> list[dict[str, Any]]:
        """Return the current list of DNS records for *domain*.*tld*."""
        payload = {
            **self._base_payload(),
            "a": "show-dns-zone",
            "t": None,
            "test": None,
            "Domain": domain,
            "Tld": tld,
        }
        form_payload = {k: '' if v is None else str(v) for k, v in payload.items()}
        if settings.verbose:
            logger.debug("show_dns_zone payload: %s", payload)

        data = await self._post("show-dns-zone", form_payload)
        if settings.verbose:
            logger.debug("show_dns_zone response: %s", data)
        try:
            records = data['0']['results'][0]['dns_zone']['records']
        except Exception:
            raise XyntaClientError(f"show-dns-zone failed: {data}")
        return records

    async def edit_dns_zone(
        self, domain: str, tld: str, records: list[dict[str, Any]]
    ) -> None:
        """Replace the DNS zone for *domain*.*tld* with *records*.

        Safe to retry: the full zone is sent each time, so repeating the
        request after a timeout yields the same end state.
        """
        dns_zone_obj = {"records": records}
        payload = {
            **self._base_payload(),
            "a": "edit-dns-zone",
            "t": None,
            "test": None,
            "Domain": domain,
            "Tld": tld,
            "DNSZone": json.dumps(dns_zone_obj) if records else '',
        }
        form_payload = {k: '' if v is None else str(v) for k, v in payload.items()}
        if settings.verbose:
            logger.debug("edit_dns_zone payload: %s", payload)

        data = await self._post("edit-dns-zone", form_payload)
        if settings.verbose:
            logger.debug("edit_dns_zone response: %s", data)
        # Check for success in the response, similar to show_dns_zone
        try:
            status = data['0']['status']
        except Exception:
            raise XyntaClientError(f"edit-dns-zone failed: {data}")
        if status != 'success':
            raise XyntaClientError(f"edit-dns-zone failed: {data}")
