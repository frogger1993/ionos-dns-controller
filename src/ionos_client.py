"""
IONOS DNS API v1 client.

Wraps the REST endpoints documented at:
  https://developer.hosting.ionos.de/docs/dns

Authentication: X-API-Key: <prefix>.<secret>
"""

from __future__ import annotations

import logging
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = 30  # seconds


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class IonosApiError(Exception):
    """Raised when the IONOS API returns an unexpected/error response."""

    def __init__(self, status_code: int, body: Any) -> None:
        self.status_code = status_code
        self.body = body
        super().__init__(f"IONOS API error {status_code}: {body}")


class IonosDnsClient:
    """Thin wrapper around the IONOS DNS REST API."""

    def __init__(self, api_prefix: str, api_secret: str, base_url: str) -> None:
        self._api_key = f"{api_prefix}.{api_secret}"
        self._base_url = base_url.rstrip("/")
        self._session = self._build_session()

    # ------------------------------------------------------------------
    # Session & request helpers
    # ------------------------------------------------------------------

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update(
            {
                "X-API-Key": self._api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )
        retry = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def _url(self, path: str) -> str:
        return f"{self._base_url}{path}"

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        url = self._url(path)
        logger.debug("%s %s", method.upper(), url)
        response = self._session.request(
            method,
            url,
            json=json,
            params=params,
            timeout=_DEFAULT_TIMEOUT,
        )
        if not response.ok:
            try:
                body = response.json()
            except Exception:
                body = response.text
            raise IonosApiError(response.status_code, body)

        if response.status_code == 204 or not response.content:
            return None

        return response.json()

    # ------------------------------------------------------------------
    # Zones
    # ------------------------------------------------------------------

    def get_zones(self) -> list[dict[str, Any]]:
        """
        GET /v1/zones
        Returns list of all customer zones: [{id, name, type}, ...]
        """
        return self._request("GET", "/v1/zones") or []

    def get_zone(
        self,
        zone_id: str,
        *,
        suffix: str | None = None,
        record_name: str | None = None,
        record_type: str | None = None,
    ) -> dict[str, Any]:
        """
        GET /v1/zones/{zoneId}
        Returns the full customer-zone object including records.
        """
        params: dict[str, str] = {}
        if suffix:
            params["suffix"] = suffix
        if record_name:
            params["recordName"] = record_name
        if record_type:
            params["recordType"] = record_type
        return self._request("GET", f"/v1/zones/{zone_id}", params=params or None)

    def patch_zone(self, zone_id: str, records: list[dict[str, Any]]) -> None:
        """
        PATCH /v1/zones/{zoneId}
        Replaces all records of the same name+type with the ones provided.
        Idiomatic upsert for a set of records sharing the same name/type.
        """
        self._request("PATCH", f"/v1/zones/{zone_id}", json=records)

    # ------------------------------------------------------------------
    # Records
    # ------------------------------------------------------------------

    def create_records(
        self, zone_id: str, records: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        POST /v1/zones/{zoneId}/records
        Creates one or more records and returns their full representation.
        """
        return self._request("POST", f"/v1/zones/{zone_id}/records", json=records) or []

    def update_record(
        self, zone_id: str, record_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        """
        PUT /v1/zones/{zoneId}/records/{recordId}
        Updates content, ttl, prio, disabled for a single record.
        """
        return self._request(
            "PUT", f"/v1/zones/{zone_id}/records/{record_id}", json=data
        )

    def delete_record(self, zone_id: str, record_id: str) -> None:
        """
        DELETE /v1/zones/{zoneId}/records/{recordId}
        """
        self._request("DELETE", f"/v1/zones/{zone_id}/records/{record_id}")
