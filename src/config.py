"""
Configuration loader for ionos-dns-controller.

Sources (in order of precedence):
  1. Environment variables (highest)
  2. YAML config file (path from IONOS_CONFIG_PATH, default /config/dns-config.yaml)
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from typing import Any

import yaml


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class RecordConfig:
    """Desired DNS record."""

    name: str
    type: str  # A, AAAA, CNAME, MX, TXT, …
    content: str
    ttl: int = 3600
    prio: int = 0
    disabled: bool = False

    def __post_init__(self) -> None:
        self.type = self.type.upper()
        # Normalise name: strip trailing dot
        self.name = self.name.rstrip(".")


@dataclass
class ZoneConfig:
    """Desired state for a single DNS zone."""

    name: str  # e.g. "example.com"
    records: list[RecordConfig] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.name = self.name.rstrip(".")


@dataclass
class AppConfig:
    """Full application configuration."""

    api_prefix: str
    api_secret: str
    zones: list[ZoneConfig]
    reconcile_interval: int = 300  # seconds
    ionos_base_url: str = "https://api.hosting.ionos.com/dns"
    log_level: str = "INFO"
    dry_run: bool = False


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


def load_config() -> AppConfig:
    """Load and validate configuration from env vars + YAML file."""

    # --- API key -----------------------------------------------------------
    api_prefix = os.environ.get("IONOS_API_PREFIX", "").strip()
    api_secret = os.environ.get("IONOS_API_SECRET", "").strip()

    if not api_prefix or not api_secret:
        print(
            "ERROR: IONOS_API_PREFIX and IONOS_API_SECRET environment variables are required.",
            file=sys.stderr,
        )
        sys.exit(1)

    # --- Optional tunables from env ----------------------------------------
    reconcile_interval = int(os.environ.get("RECONCILE_INTERVAL", "300"))
    ionos_base_url = os.environ.get(
        "IONOS_BASE_URL", "https://api.hosting.ionos.com/dns"
    ).rstrip("/")
    log_level = os.environ.get("LOG_LEVEL", "INFO").upper()
    dry_run = os.environ.get("DRY_RUN", "false").lower() in ("1", "true", "yes")

    # --- YAML zone config --------------------------------------------------
    config_path = os.environ.get("IONOS_CONFIG_PATH", "/config/dns-config.yaml")
    zones = _load_zones_from_file(config_path)

    return AppConfig(
        api_prefix=api_prefix,
        api_secret=api_secret,
        zones=zones,
        reconcile_interval=reconcile_interval,
        ionos_base_url=ionos_base_url,
        log_level=log_level,
        dry_run=dry_run,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_zones_from_file(path: str) -> list[ZoneConfig]:
    """Parse the YAML configuration file into ZoneConfig objects."""
    if not os.path.exists(path):
        print(
            f"ERROR: Configuration file not found at '{path}'. "
            "Set IONOS_CONFIG_PATH or mount a ConfigMap.",
            file=sys.stderr,
        )
        sys.exit(1)

    with open(path, encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    zones: list[ZoneConfig] = []
    for zone_raw in raw.get("zones", []):
        records: list[RecordConfig] = []
        for rec_raw in zone_raw.get("records", []):
            records.append(
                RecordConfig(
                    name=rec_raw["name"],
                    type=rec_raw["type"],
                    content=rec_raw["content"],
                    ttl=int(rec_raw.get("ttl", 3600)),
                    prio=int(rec_raw.get("prio", 0)),
                    disabled=bool(rec_raw.get("disabled", False)),
                )
            )
        zones.append(ZoneConfig(name=zone_raw["name"], records=records))

    if not zones:
        print("WARNING: No zones defined in configuration file.", file=sys.stderr)

    return zones
