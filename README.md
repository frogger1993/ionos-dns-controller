# ionos-dns-controller

[![Build & Publish](https://github.com/frogger1993/ionos-dns-controller/actions/workflows/docker-build.yml/badge.svg)](https://github.com/YOUR_ORG/ionos-dns-controller/actions/workflows/docker-build.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A lightweight Kubernetes controller that continuously reconciles DNS records in
[IONOS Hosting DNS](https://developer.hosting.ionos.de/docs/dns) against a desired
state declared through a Helm chart / Kubernetes ConfigMap.

## Features

- **Declarative DNS** – define zones and records in `values.yaml`; the controller ensures they exist
- **Idempotent reconciliation** – reads live state before writing; no-ops when records already match
- **Create & update** – missing records are created, changed records are patched
- **Secure credential handling** – API key prefix and secret are injected via Kubernetes Secrets
- **Configurable interval** – defaults to every 5 minutes
- **Dry-run mode** – preview planned changes without writing anything
- **Structured JSON logging** – easy ingestion into Loki / ELK / CloudWatch
- **Multi-platform image** – `linux/amd64` and `linux/arm64`
- **Helm chart** – one command to install or upgrade

## Supported DNS Record Types

`A`, `AAAA`, `CNAME`, `MX`, `NS`, `SOA`, `SRV`, `TXT`, `CAA`, `TLSA`, `SMIMEA`,
`SSHFP`, `DS`, `HTTPS`, `SVCB`, `CERT`, `URI`, `RP`, `LOC`, `OPENPGPKEY`

---

## Quickstart

### 1. Prerequisites

| Requirement | Version |
|---|---|
| Kubernetes | ≥ 1.24 |
| Helm | ≥ 3.12 |
| IONOS Hosting product with API access | – |
| IONOS API key (prefix + secret) | – |

Obtain an IONOS API key: <https://developer.hosting.ionos.de/keys>

### 2. Create the Kubernetes Secret

```bash
kubectl create secret generic ionos-api-credentials \
  --namespace my-namespace \
  --from-literal=IONOS_API_PREFIX=<your-prefix> \
  --from-literal=IONOS_API_SECRET=<your-secret>
```

> **Security note:** Never commit your API key to version control.
> For GitOps workflows use [Sealed Secrets](https://github.com/bitnami-labs/sealed-secrets),
> [External Secrets Operator](https://external-secrets.io/), or similar.

### 3. Install with Helm (OCI registry)

```bash
helm install ionos-dns-controller \
  oci://ghcr.io/YOUR_ORG/charts/ionos-dns-controller \
  --namespace my-namespace \
  --create-namespace \
  --set ionosApi.existingSecret=ionos-api-credentials \
  --set zones[0].name=example.com \
  --set zones[0].records[0].name=example.com \
  --set zones[0].records[0].type=A \
  --set zones[0].records[0].content=203.0.113.10
```

Or with a custom `values.yaml` (recommended):

```bash
helm install ionos-dns-controller \
  oci://ghcr.io/YOUR_ORG/charts/ionos-dns-controller \
  --namespace my-namespace \
  --create-namespace \
  -f my-values.yaml
```

### 4. Install from local chart (development)

```bash
helm install ionos-dns-controller ./helm/ionos-dns-controller \
  --namespace my-namespace \
  --create-namespace \
  -f my-values.yaml
```

---

## Configuration Reference

### `values.yaml` – top-level keys

| Key | Default | Description |
|---|---|---|
| `image.repository` | `ghcr.io/YOUR_ORG/ionos-dns-controller` | Container image repository |
| `image.tag` | chart `appVersion` | Image tag |
| `image.pullPolicy` | `IfNotPresent` | Image pull policy |
| `replicaCount` | `1` | Number of controller pods (should be 1) |
| `ionosApi.existingSecret` | `""` | Name of an existing Secret with `IONOS_API_PREFIX` and `IONOS_API_SECRET` keys |
| `ionosApi.existingSecretPrefixKey` | `IONOS_API_PREFIX` | Key name in the existing secret for the API prefix |
| `ionosApi.existingSecretSecretKey` | `IONOS_API_SECRET` | Key name in the existing secret for the API secret |
| `ionosApi.apiPrefix` | `""` | Inline prefix (dev only, not recommended for production) |
| `ionosApi.apiSecret` | `""` | Inline secret (dev only, not recommended for production) |
| `controller.reconcileInterval` | `300` | Seconds between reconcile runs |
| `controller.dryRun` | `"false"` | Set to `"true"` to disable all write operations |
| `controller.logLevel` | `"INFO"` | Log level: `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `zones` | `[]` | List of DNS zones (see below) |

### DNS zone configuration

```yaml
zones:
  - name: "example.com"          # Zone name (must match IONOS zone exactly)
    records:
      - name: "example.com"      # FQDN of the record
        type: "A"                # Record type
        content: "203.0.113.10"  # Record value
        ttl: 3600                # Time-to-live in seconds (default: 3600)
        prio: 0                  # Priority (relevant for MX, SRV; default: 0)
        disabled: false          # Whether to disable the record (default: false)

      - name: "www.example.com"
        type: "CNAME"
        content: "example.com"
        ttl: 3600

      - name: "mail.example.com"
        type: "MX"
        content: "mail.example.com"
        ttl: 3600
        prio: 10

      - name: "example.com"
        type: "TXT"
        content: "v=spf1 mx ~all"
        ttl: 3600
```

---

## How It Works

```
┌─────────────────────┐        ┌──────────────────────────┐
│  Kubernetes         │        │  IONOS DNS API           │
│                     │        │                          │
│  ConfigMap          │  READ  │  GET /v1/zones           │
│  (dns-config.yaml)  │───────>│  GET /v1/zones/{id}      │
│                     │        │                          │
│  Secret             │  WRITE │  POST /v1/zones/{id}/    │
│  (API credentials)  │───────>│    records               │
└─────────────────────┘        │  PATCH /v1/zones/{id}    │
                                └──────────────────────────┘
```

1. On startup and every `RECONCILE_INTERVAL` seconds:
2. Fetch all zones from IONOS API
3. For each zone in the ConfigMap, find the matching IONOS zone
4. Fetch all current records for that zone
5. Compare desired ↔ live:
   - **Record missing** → `POST /v1/zones/{id}/records` (create)
   - **Record exists but differs** → `PATCH /v1/zones/{id}` (replace name+type set)
   - **Record matches** → no-op (skip)
6. Log a structured summary

---

## Environment Variables

All variables can also be set via `values.yaml → extraEnv`.

| Variable | Required | Default | Description |
|---|---|---|---|
| `IONOS_API_PREFIX` | Yes | – | Public prefix of the IONOS API key |
| `IONOS_API_SECRET` | Yes | – | Secret part of the IONOS API key |
| `IONOS_CONFIG_PATH` | No | `/config/dns-config.yaml` | Path to the YAML config file |
| `IONOS_BASE_URL` | No | `https://api.hosting.ionos.com/dns` | IONOS DNS API base URL |
| `RECONCILE_INTERVAL` | No | `300` | Seconds between reconcile runs |
| `LOG_LEVEL` | No | `INFO` | Logging verbosity |
| `DRY_RUN` | No | `false` | Set to `true` to skip all write operations |

---

## Running Locally (without Kubernetes)

```bash
# Install dependencies
pip install -r requirements.txt

# Create a config file
cat > /tmp/dns-config.yaml <<EOF
zones:
  - name: "example.com"
    records:
      - name: "example.com"
        type: "A"
        content: "203.0.113.10"
        ttl: 3600
EOF

# Run (dry-run mode)
export IONOS_API_PREFIX=your-prefix
export IONOS_API_SECRET=your-secret
export IONOS_CONFIG_PATH=/tmp/dns-config.yaml
export DRY_RUN=true

python src/main.py
```

---

## Building the Container Image

```bash
docker build -t ionos-dns-controller:local .

# Test locally
docker run --rm \
  -e IONOS_API_PREFIX=your-prefix \
  -e IONOS_API_SECRET=your-secret \
  -e DRY_RUN=true \
  -v "$(pwd)/my-dns-config.yaml:/config/dns-config.yaml:ro" \
  ionos-dns-controller:local
```

---

## GitHub Actions CI/CD

The included workflow (`.github/workflows/docker-build.yml`) performs:

| Trigger | Action |
|---|---|
| PR to `main` | Lint Python + run tests |
| Push to `main` | Build & push image tagged `main` + `sha-<short-sha>` |
| Push tag `v*.*.*` | Build & push image with semver tags + publish Helm chart to OCI |

Images are pushed to **GitHub Container Registry** (`ghcr.io`).
Images on `main` and version tags are signed with [cosign](https://github.com/sigstore/cosign)
using keyless OIDC signing.

### Required Secrets

No secrets need to be manually configured – the workflow uses `GITHUB_TOKEN` for GHCR
authentication and OIDC for cosign signing.

---

## Rate Limits

The IONOS API allows **1200 requests per hour** per API key.
With the default `RECONCILE_INTERVAL=300` (5 min) and a typical setup of a few zones,
this controller stays well within limits.

---

## License

[MIT License](LICENSE) – © 2026 ionos-dns-controller contributors
