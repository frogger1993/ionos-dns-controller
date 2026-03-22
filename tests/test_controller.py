"""
Unit tests for the IONOS DNS controller.
"""

import os
import sys
import tempfile
import textwrap

import pytest
import yaml

# Add src to path so we can import the modules directly
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from config import AppConfig, RecordConfig, ZoneConfig, _load_zones_from_file  # noqa: E402
from reconciler import DnsReconciler, _needs_update, _normalise_name  # noqa: E402


# ---------------------------------------------------------------------------
# config tests
# ---------------------------------------------------------------------------


def test_record_config_normalises_type():
    rec = RecordConfig(name="example.com", type="a", content="1.2.3.4")
    assert rec.type == "A"


def test_record_config_strips_trailing_dot():
    rec = RecordConfig(name="example.com.", type="A", content="1.2.3.4")
    assert rec.name == "example.com"


def test_zone_config_strips_trailing_dot():
    zone = ZoneConfig(name="example.com.")
    assert zone.name == "example.com"


def test_load_zones_from_file():
    config_yaml = textwrap.dedent("""
        zones:
          - name: "example.com"
            records:
              - name: "example.com"
                type: "A"
                content: "1.2.3.4"
                ttl: 3600
              - name: "www.example.com"
                type: "CNAME"
                content: "example.com"
    """)
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False, encoding="utf-8"
    ) as fh:
        fh.write(config_yaml)
        tmpfile = fh.name

    try:
        zones = _load_zones_from_file(tmpfile)
        assert len(zones) == 1
        assert zones[0].name == "example.com"
        assert len(zones[0].records) == 2
        assert zones[0].records[0].type == "A"
        assert zones[0].records[1].type == "CNAME"
    finally:
        os.unlink(tmpfile)


# ---------------------------------------------------------------------------
# reconciler utility tests
# ---------------------------------------------------------------------------


def test_normalise_name_strips_dot():
    assert _normalise_name("example.com.") == "example.com"


def test_normalise_name_lowercases():
    assert _normalise_name("EXAMPLE.COM") == "example.com"


def test_needs_update_content_changed():
    live = {"content": "1.2.3.4", "ttl": 3600, "prio": 0, "disabled": False}
    desired = RecordConfig(name="example.com", type="A", content="5.6.7.8", ttl=3600)
    assert _needs_update(live, desired) is True


def test_needs_update_ttl_changed():
    live = {"content": "1.2.3.4", "ttl": 3600, "prio": 0, "disabled": False}
    desired = RecordConfig(name="example.com", type="A", content="1.2.3.4", ttl=600)
    assert _needs_update(live, desired) is True


def test_needs_update_no_change():
    live = {"content": "1.2.3.4", "ttl": 3600, "prio": 0, "disabled": False}
    desired = RecordConfig(name="example.com", type="A", content="1.2.3.4", ttl=3600)
    assert _needs_update(live, desired) is False


# ---------------------------------------------------------------------------
# reconciler integration-style tests (with mocked client)
# ---------------------------------------------------------------------------


class MockIonosClient:
    """Minimal mock of IonosDnsClient for unit testing the reconciler."""

    def __init__(self, zones, zone_records):
        self._zones = zones          # list of {id, name, type}
        self._zone_records = zone_records  # dict: zone_id → {id, name, records:[...]}
        self.created = []
        self.patched = []

    def get_zones(self):
        return self._zones

    def get_zone(self, zone_id, **_kwargs):
        return self._zone_records[zone_id]

    def create_records(self, zone_id, records):
        self.created.extend(records)
        return records

    def patch_zone(self, zone_id, records):
        self.patched.extend(records)


def test_reconciler_creates_missing_record():
    client = MockIonosClient(
        zones=[{"id": "zone-1", "name": "example.com", "type": "NATIVE"}],
        zone_records={
            "zone-1": {
                "id": "zone-1",
                "name": "example.com",
                "type": "NATIVE",
                "records": [],  # Empty – nothing exists yet
            }
        },
    )
    reconciler = DnsReconciler(client)
    zone_cfg = ZoneConfig(
        name="example.com",
        records=[RecordConfig(name="example.com", type="A", content="1.2.3.4")],
    )
    results = reconciler.reconcile_all([zone_cfg])
    assert len(results) == 1
    assert results[0].created == ["A example.com"]
    assert len(client.created) == 1
    assert client.created[0]["content"] == "1.2.3.4"


def test_reconciler_skips_up_to_date_record():
    client = MockIonosClient(
        zones=[{"id": "zone-1", "name": "example.com", "type": "NATIVE"}],
        zone_records={
            "zone-1": {
                "id": "zone-1",
                "name": "example.com",
                "type": "NATIVE",
                "records": [
                    {
                        "id": "rec-1",
                        "name": "example.com",
                        "type": "A",
                        "content": "1.2.3.4",
                        "ttl": 3600,
                        "prio": 0,
                        "disabled": False,
                    }
                ],
            }
        },
    )
    reconciler = DnsReconciler(client)
    zone_cfg = ZoneConfig(
        name="example.com",
        records=[RecordConfig(name="example.com", type="A", content="1.2.3.4")],
    )
    results = reconciler.reconcile_all([zone_cfg])
    assert results[0].skipped == ["A example.com"]
    assert len(client.created) == 0
    assert len(client.patched) == 0


def test_reconciler_updates_changed_record():
    client = MockIonosClient(
        zones=[{"id": "zone-1", "name": "example.com", "type": "NATIVE"}],
        zone_records={
            "zone-1": {
                "id": "zone-1",
                "name": "example.com",
                "type": "NATIVE",
                "records": [
                    {
                        "id": "rec-1",
                        "name": "example.com",
                        "type": "A",
                        "content": "1.1.1.1",   # OLD value
                        "ttl": 3600,
                        "prio": 0,
                        "disabled": False,
                    }
                ],
            }
        },
    )
    reconciler = DnsReconciler(client)
    zone_cfg = ZoneConfig(
        name="example.com",
        records=[RecordConfig(name="example.com", type="A", content="2.2.2.2")],  # NEW value
    )
    results = reconciler.reconcile_all([zone_cfg])
    assert results[0].updated == ["A example.com"]
    assert len(client.patched) == 1
    assert client.patched[0]["content"] == "2.2.2.2"


def test_reconciler_error_on_unknown_zone():
    client = MockIonosClient(zones=[], zone_records={})
    reconciler = DnsReconciler(client)
    zone_cfg = ZoneConfig(
        name="nonexistent.com",
        records=[RecordConfig(name="nonexistent.com", type="A", content="1.2.3.4")],
    )
    results = reconciler.reconcile_all([zone_cfg])
    assert len(results[0].errors) == 1


def test_reconciler_dry_run_does_not_write():
    client = MockIonosClient(
        zones=[{"id": "zone-1", "name": "example.com", "type": "NATIVE"}],
        zone_records={
            "zone-1": {
                "id": "zone-1",
                "name": "example.com",
                "type": "NATIVE",
                "records": [],
            }
        },
    )
    reconciler = DnsReconciler(client, dry_run=True)
    zone_cfg = ZoneConfig(
        name="example.com",
        records=[RecordConfig(name="example.com", type="A", content="1.2.3.4")],
    )
    reconciler.reconcile_all([zone_cfg])
    assert len(client.created) == 0  # nothing written
    assert len(client.patched) == 0
