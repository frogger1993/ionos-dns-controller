# ---------------------------------------------------------------------------
# Stage 1 – dependency builder
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

WORKDIR /build

# Install build tools only in builder stage
RUN pip install --upgrade pip

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ---------------------------------------------------------------------------
# Stage 2 – runtime image
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="ionos-dns-controller" \
      org.opencontainers.image.description="Kubernetes controller that reconciles DNS records in IONOS Hosting DNS" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/YOUR_ORG/ionos-dns-controller"

# Non-root user for security
RUN addgroup --gid 1001 appgroup && \
    adduser --uid 1001 --gid 1001 --disabled-password --gecos "" appuser

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application source
WORKDIR /app
COPY src/ ./

# Config directory (mounted as ConfigMap)
RUN mkdir -p /config && chown appuser:appgroup /config

USER appuser

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    IONOS_CONFIG_PATH=/config/dns-config.yaml \
    LOG_LEVEL=INFO \
    RECONCILE_INTERVAL=300 \
    DRY_RUN=false

ENTRYPOINT ["python", "main.py"]
