"""
DNS reconciler.

Compares the desired state (from config) with the live state (from IONOS API)
and creates / updates records as needed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from config import RecordConfig, ZoneConfig
from ionos_client import IonosApiError, IonosDnsClient

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------


@dataclass
class ReconcileResult:
    zone: str
    created: list[str]
    updated: list[str]
    skipped: list[str]
    errors: list[str]

    def has_changes(self) -> bool:
        return bool(self.created or self.updated)

    def log_summary(self) -> None:
        logger.info(
            "Zone '%s' reconciled: created=%d updated=%d skipped=%d errors=%d",
            self.zone,
            len(self.created),
            len(self.updated),
            len(self.skipped),
            len(self.errors),
        )
        for name in self.created:
            logger.info("  [CREATED]  %s", name)
        for name in self.updated:
            logger.info("  [UPDATED]  %s", name)
        for name in self.errors:
            logger.error("  [ERROR]    %s", name)


# ---------------------------------------------------------------------------
# Reconciler
# ---------------------------------------------------------------------------


class DnsReconciler:
    """
    Reconciles desired DNS state against IONOS DNS API.

    Record matching: a live record is considered a match for a desired record
    when both `name` (normalised, trailing-dot stripped) and `type` are equal.
    If multiple live records share the same name+type the whole set is replaced
    via PATCH (IONOS semantics).
    """

    def __init__(self, client: IonosDnsClient, *, dry_run: bool = False) -> None:
        self._client = client
        self._dry_run = dry_run
        if dry_run:
            logger.warning(
                "DRY RUN mode enabled – no changes will be written to IONOS."
            )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def reconcile_all(self, zones: list[ZoneConfig]) -> list[ReconcileResult]:
        """Reconcile every configured zone. Returns a result per zone."""
        try:
            live_zones: list[dict[str, Any]] = self._client.get_zones()
        except IonosApiError as exc:
            logger.error("Failed to list zones from IONOS: %s", exc)
            return []

        # Build lookup: zone name → zone id
        zone_map: dict[str, str] = {
            z["name"].rstrip("."): z["id"] for z in live_zones
        }
        logger.debug("Live zones available: %s", list(zone_map.keys()))

        results: list[ReconcileResult] = []
        for zone_cfg in zones:
            result = self._reconcile_zone(zone_cfg, zone_map)
            result.log_summary()
            results.append(result)

        return results

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _reconcile_zone(
        self, zone_cfg: ZoneConfig, zone_map: dict[str, str]
    ) -> ReconcileResult:
        result = ReconcileResult(
            zone=zone_cfg.name,
            created=[],
            updated=[],
            skipped=[],
            errors=[],
        )

        zone_id = zone_map.get(zone_cfg.name)
        if not zone_id:
            msg = (
                f"Zone '{zone_cfg.name}' not found in IONOS account. "
                "Make sure the domain is registered/transferred."
            )
            logger.error(msg)
            result.errors.append(msg)
            return result

        # Fetch live records for this zone
        try:
            zone_data = self._client.get_zone(zone_id)
        except IonosApiError as exc:
            msg = f"Failed to fetch zone '{zone_cfg.name}': {exc}"
            logger.error(msg)
            result.errors.append(msg)
            return result

        live_records: list[dict[str, Any]] = zone_data.get("records", [])

        # Build lookup: (name, type) → list[live record]
        live_map: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for rec in live_records:
            key = (_normalise_name(rec["name"]), rec["type"].upper())
            live_map.setdefault(key, []).append(rec)

        # Evaluate each desired record
        to_create: list[dict[str, Any]] = []
        to_patch: list[dict[str, Any]] = []  # for PATCH (replace same name+type set)

        for desired in zone_cfg.records:
            key = (desired.name, desired.type)
            live_set = live_map.get(key, [])

            if not live_set:
                # Record does not exist → schedule creation
                logger.debug(
                    "Record %s %s does not exist – will CREATE.", desired.type, desired.name
                )
                to_create.append(_to_api_record(desired))
                result.created.append(f"{desired.type} {desired.name}")
            else:
                # Check if existing record matches desired state
                # We only compare the first matching record; PATCH replaces the full set.
                live_rec = live_set[0]
                if _needs_update(live_rec, desired):
                    logger.debug(
                        "Record %s %s differs – will PATCH.", desired.type, desired.name
                    )
                    to_patch.append(_to_api_record(desired))
                    result.updated.append(f"{desired.type} {desired.name}")
                else:
                    logger.debug(
                        "Record %s %s is up to date – skipping.", desired.type, desired.name
                    )
                    result.skipped.append(f"{desired.type} {desired.name}")

        # --- Apply changes -------------------------------------------------
        if to_create:
            self._apply_create(zone_id, zone_cfg.name, to_create, result)

        if to_patch:
            self._apply_patch(zone_id, zone_cfg.name, to_patch, result)

        return result

    def _apply_create(
        self,
        zone_id: str,
        zone_name: str,
        records: list[dict[str, Any]],
        result: ReconcileResult,
    ) -> None:
        if self._dry_run:
            logger.info(
                "[DRY RUN] Would CREATE %d record(s) in zone '%s'.", len(records), zone_name
            )
            return
        try:
            created = self._client.create_records(zone_id, records)
            logger.debug("Created %d record(s) in zone '%s'.", len(created), zone_name)
        except IonosApiError as exc:
            msg = f"Failed to create records in zone '{zone_name}': {exc}"
            logger.error(msg)
            result.errors.append(msg)
            # Remove from created list since it failed
            for rec in records:
                label = f"{rec['type']} {rec['name']}"
                if label in result.created:
                    result.created.remove(label)
                    result.errors.append(label)

    def _apply_patch(
        self,
        zone_id: str,
        zone_name: str,
        records: list[dict[str, Any]],
        result: ReconcileResult,
    ) -> None:
        if self._dry_run:
            logger.info("[DRY RUN] Would PATCH %d record(s) in zone '%s'.", len(records), zone_name)
            return
        try:
            self._client.patch_zone(zone_id, records)
            logger.debug("Patched %d record(s) in zone '%s'.", len(records), zone_name)
        except IonosApiError as exc:
            msg = f"Failed to patch records in zone '{zone_name}': {exc}"
            logger.error(msg)
            result.errors.append(msg)
            for rec in records:
                label = f"{rec['type']} {rec['name']}"
                if label in result.updated:
                    result.updated.remove(label)
                    result.errors.append(label)


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------


def _normalise_name(name: str) -> str:
    return name.rstrip(".").lower()


def _to_api_record(rec: RecordConfig) -> dict[str, Any]:
    return {
        "name": rec.name,
        "type": rec.type,
        "content": rec.content,
        "ttl": rec.ttl,
        "prio": rec.prio,
        "disabled": rec.disabled,
    }


def _needs_update(live: dict[str, Any], desired: RecordConfig) -> bool:
    """Return True if the live record differs from the desired state."""
    return (
        live.get("content", "") != desired.content
        or int(live.get("ttl", 0)) != desired.ttl
        or int(live.get("prio", 0)) != desired.prio
        or bool(live.get("disabled", False)) != desired.disabled
    )
