"""
ionos-dns-controller — main entry point.

Runs a continuous reconciliation loop that ensures the DNS records
configured via Helm / Kubernetes ConfigMap are present and correct
in the IONOS Hosting DNS service.

Environment variables (required):
  IONOS_API_PREFIX   – public prefix part of the IONOS API key
  IONOS_API_SECRET   – secret part of the IONOS API key

Environment variables (optional):
  IONOS_CONFIG_PATH      – path to the YAML config file   (default: /config/dns-config.yaml)
  IONOS_BASE_URL         – IONOS DNS API base URL
                           (default: https://api.hosting.ionos.com/dns)
  RECONCILE_INTERVAL     – seconds between reconcile runs  (default: 300)
  LOG_LEVEL              – logging level                   (default: INFO)
  DRY_RUN                – if "true" no changes are written (default: false)
"""

from __future__ import annotations

import logging
import signal
import sys
import time

import structlog

from config import load_config
from ionos_client import IonosDnsClient
from reconciler import DnsReconciler


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------


def _configure_logging(level: str) -> None:
    structlog.configure(
        processors=[
            structlog.stdlib.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(
        stream=sys.stdout,
        level=getattr(logging, level, logging.INFO),
        format="%(message)s",
    )


# ---------------------------------------------------------------------------
# Signal handling (graceful shutdown)
# ---------------------------------------------------------------------------

_shutdown = False


def _handle_signal(signum: int, _frame: object) -> None:
    global _shutdown  # noqa: PLW0603
    logging.getLogger(__name__).info(
        "Received signal %d – shutting down after current reconciliation cycle.", signum
    )
    _shutdown = True


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------


def main() -> None:
    cfg = load_config()
    _configure_logging(cfg.log_level)

    log = logging.getLogger("ionos-dns-controller")
    log.info(
        "Starting ionos-dns-controller | interval=%ds dry_run=%s zones=%d",
        cfg.reconcile_interval,
        cfg.dry_run,
        len(cfg.zones),
    )

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    client = IonosDnsClient(
        api_prefix=cfg.api_prefix,
        api_secret=cfg.api_secret,
        base_url=cfg.ionos_base_url,
    )
    reconciler = DnsReconciler(client, dry_run=cfg.dry_run)

    while not _shutdown:
        log.info("--- Reconciliation cycle started ---")
        try:
            results = reconciler.reconcile_all(cfg.zones)
            total_created = sum(len(r.created) for r in results)
            total_updated = sum(len(r.updated) for r in results)
            total_errors = sum(len(r.errors) for r in results)
            log.info(
                "--- Cycle complete: created=%d updated=%d errors=%d ---",
                total_created,
                total_updated,
                total_errors,
            )
        except Exception:  # noqa: BLE001
            log.exception("Unhandled exception during reconciliation cycle.")

        if _shutdown:
            break

        log.debug("Sleeping %d seconds until next reconciliation.", cfg.reconcile_interval)
        # Sleep in small increments to react to signals promptly
        for _ in range(cfg.reconcile_interval):
            if _shutdown:
                break
            time.sleep(1)

    log.info("ionos-dns-controller stopped.")


if __name__ == "__main__":
    main()
