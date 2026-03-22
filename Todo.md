# IONOS DNS Controller – Implementation Plan

## Overview
A Kubernetes-native controller (Python) that reconciles DNS records in IONOS Hosting DNS against
a desired state declared via Helm / Kubernetes ConfigMap. It runs on a configurable interval
and ensures every configured record exists and has the correct value.

---

## Project Structure
```
ionos-dns-controller/
├── Todo.md
├── README.md
├── LICENSE                          # MIT
├── Dockerfile
├── requirements.txt
├── src/
│   ├── main.py                      # Entry point, reconciliation loop
│   ├── ionos_client.py              # IONOS DNS REST API wrapper
│   ├── reconciler.py                # Desired-state → actual-state diffing logic
│   └── config.py                    # Config / env-var loading
├── helm/
│   └── ionos-dns-controller/
│       ├── Chart.yaml
│       ├── values.yaml
│       └── templates/
│           ├── _helpers.tpl
│           ├── deployment.yaml
│           ├── configmap.yaml
│           ├── secret.yaml          # Optional – or use existing secret ref
│           └── serviceaccount.yaml
└── .github/
    └── workflows/
        └── docker-build.yml
```

---

## Task List

### Phase 1 – Scaffolding
- [x] Create `Todo.md`
- [ ] Add `LICENSE` (MIT)
- [ ] Add `README.md`

### Phase 2 – Core Application
- [ ] `src/config.py` – Load API key prefix/secret from env vars, load YAML zone config from
  mounted ConfigMap path or env var
- [ ] `src/ionos_client.py` – HTTP wrapper around IONOS DNS API v1:
  - `get_zones()` → `GET /v1/zones`
  - `get_zone(zone_id)` → `GET /v1/zones/{zoneId}`
  - `create_records(zone_id, records)` → `POST /v1/zones/{zoneId}/records`
  - `update_record(zone_id, record_id, data)` → `PUT /v1/zones/{zoneId}/records/{recordId}`
  - `patch_zone(zone_id, records)` → `PATCH /v1/zones/{zoneId}` (bulk upsert)
- [ ] `src/reconciler.py` – Compare desired records to live records; produce create/update lists
- [ ] `src/main.py` – Main loop with configurable interval + graceful shutdown

### Phase 3 – Containerisation
- [ ] `requirements.txt` – `requests`, `pyyaml`, `structlog`
- [ ] `Dockerfile` – Multi-stage, non-root, minimal image

### Phase 4 – Helm Chart
- [ ] `Chart.yaml` – Chart metadata
- [ ] `values.yaml` – Full example with zones, records, secret reference, interval, image tag
- [ ] `templates/deployment.yaml` – DeploymentVolumeMount for ConfigMap
- [ ] `templates/configmap.yaml` – Renders `values.zones` into a YAML file
- [ ] `templates/secret.yaml` – Optional: create secret from Helm values (for dev/test)
- [ ] `templates/serviceaccount.yaml`
- [ ] `templates/_helpers.tpl`

### Phase 5 – CI/CD
- [ ] `.github/workflows/docker-build.yml`
  - Trigger: push to `main` + version tags
  - Build & push to GitHub Container Registry (ghcr.io)
  - Multi-platform: `linux/amd64`, `linux/arm64`
  - Sign image with cosign (optional)

### Phase 6 – Documentation
- [ ] `README.md` with badges, quickstart, Helm install, configuration reference, secret setup

---

## Key Design Decisions

| Concern | Decision |
|---|---|
| Language | Python 3.12 |
| HTTP client | `requests` (simple, well-known) |
| Config source | YAML file mounted from ConfigMap + env vars |
| Secret delivery | Kubernetes Secret → env vars (`IONOS_API_PREFIX`, `IONOS_API_SECRET`) |
| Reconciliation mode | Full sync every N seconds (configurable, default 300 s) |
| Record matching | Match by `name` + `type`; update if `content`, `ttl`, or `prio` differ |
| Idempotency | Always read live state before writing |
| Logging | Structured JSON via `structlog` |
| Image registry | ghcr.io (GitHub Container Registry) |

---

## API Key Format
`X-API-Key: <prefix>.<secret>`
Both values are stored in a Kubernetes Secret and injected as env vars.

---

## DNS Record Reconciliation Logic
1. Fetch all customer zones from IONOS (`GET /v1/zones`).
2. For each zone defined in the ConfigMap, find the matching IONOS zone by name.
3. Fetch all records for that zone (`GET /v1/zones/{zoneId}`).
4. For each desired record:
   - If no existing record matches `name` + `type` → **CREATE**.
   - If a match exists but `content` / `ttl` / `prio` differs → **UPDATE** via
     `PATCH /v1/zones/{zoneId}` (replace same name+type set).
   - If match exists and all attributes are equal → **SKIP** (no-op).
5. Log a summary of created / updated / skipped records.
