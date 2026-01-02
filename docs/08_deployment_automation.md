# Stage 8: Deployment and Automation Planning

## Overview

This document details the deployment infrastructure, CI/CD pipelines, containerization, and automation strategies for the arbitrage bot system.

---

## 1. Infrastructure Architecture

### 1.1 Deployment Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│                              PRODUCTION ARCHITECTURE                                     │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                          │
│  ┌─────────────────────────────────────────────────────────────────────────────────┐    │
│  │                              LOAD BALANCER (Optional)                            │    │
│  │                         (For API endpoints and webhooks)                         │    │
│  └──────────────────────────────────┬──────────────────────────────────────────────┘    │
│                                     │                                                    │
│  ┌──────────────────────────────────┴──────────────────────────────────────────────┐    │
│  │                              KUBERNETES CLUSTER                                  │    │
│  │  ┌─────────────────────────────────────────────────────────────────────────┐    │    │
│  │  │                        TRADING NAMESPACE                                 │    │    │
│  │  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐     │    │    │
│  │  │  │  Collector  │  │   Engine    │  │  Executor   │  │    Risk     │     │    │    │
│  │  │  │   Pod(s)    │  │   Pod(s)    │  │   Pod(s)    │  │   Pod(s)    │     │    │    │
│  │  │  │  (1-3x)     │  │  (1-2x)     │  │  (1-2x)     │  │  (1x)       │     │    │    │
│  │  │  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘     │    │    │
│  │  └─────────────────────────────────────────────────────────────────────────┘    │    │
│  │                                                                                  │    │
│  │  ┌─────────────────────────────────────────────────────────────────────────┐    │    │
│  │  │                      MONITORING NAMESPACE                                │    │    │
│  │  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐                      │    │    │
│  │  │  │ Prometheus  │  │   Grafana   │  │ AlertMgr    │                      │    │    │
│  │  │  └─────────────┘  └─────────────┘  └─────────────┘                      │    │    │
│  │  └─────────────────────────────────────────────────────────────────────────┘    │    │
│  └──────────────────────────────────────────────────────────────────────────────────┘    │
│                                     │                                                    │
│  ┌──────────────────────────────────┴──────────────────────────────────────────────┐    │
│  │                              DATA LAYER                                          │    │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐                              │    │
│  │  │    Redis    │  │  PostgreSQL │  │   S3/Minio  │                              │    │
│  │  │   Cluster   │  │  TimescaleDB│  │  (Backups)  │                              │    │
│  │  └─────────────┘  └─────────────┘  └─────────────┘                              │    │
│  └──────────────────────────────────────────────────────────────────────────────────┘    │
│                                                                                          │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Environment Strategy

| Environment | Purpose | Infrastructure | Data |
|-------------|---------|----------------|------|
| Development | Local development | Docker Compose | Mock data |
| Testing | Automated tests | Docker Compose | Test fixtures |
| Staging | Pre-production validation | Kubernetes (small) | Testnet / Paper trading |
| Production | Live trading | Kubernetes (HA) | Real market data |

---

## 2. Containerization

### 2.1 Dockerfile

```dockerfile
# Dockerfile

# Build stage
FROM python:3.11-slim as builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /app/wheels -r requirements.txt

# Production stage
FROM python:3.11-slim as production

# Create non-root user
RUN groupadd -r arbbot && useradd -r -g arbbot arbbot

WORKDIR /app

# Install runtime dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy wheels and install
COPY --from=builder /app/wheels /wheels
RUN pip install --no-cache /wheels/*

# Copy application code
COPY src/ ./src/
COPY config/ ./config/

# Set ownership
RUN chown -R arbbot:arbbot /app

# Switch to non-root user
USER arbbot

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

# Entry point
ENTRYPOINT ["python", "-m", "arbitrage_bot.main"]

# Default command (can be overridden)
CMD ["--config", "/app/config/production.yaml"]
```

### 2.2 Docker Compose (Development)

```yaml
# docker-compose.yml

version: "3.9"

services:
  # Main application
  arbitrage-bot:
    build:
      context: .
      dockerfile: Dockerfile
      target: production
    container_name: arbitrage-bot
    restart: unless-stopped
    environment:
      - ENV=development
      - REDIS_URL=redis://redis:6379
      - DATABASE_URL=postgresql://postgres:postgres@postgres:5432/arbitrage
      - LOG_LEVEL=DEBUG
    ports:
      - "8080:8080"
    depends_on:
      - redis
      - postgres
    volumes:
      - ./logs:/app/logs
      - ./config:/app/config:ro
    networks:
      - arbitrage-network

  # Redis for message bus and caching
  redis:
    image: redis:7-alpine
    container_name: arbitrage-redis
    restart: unless-stopped
    ports:
      - "6379:6379"
    volumes:
      - redis-data:/data
    command: redis-server --appendonly yes
    networks:
      - arbitrage-network
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5

  # PostgreSQL with TimescaleDB
  postgres:
    image: timescale/timescaledb:latest-pg15
    container_name: arbitrage-postgres
    restart: unless-stopped
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: postgres
      POSTGRES_DB: arbitrage
    ports:
      - "5432:5432"
    volumes:
      - postgres-data:/var/lib/postgresql/data
      - ./scripts/init-db.sql:/docker-entrypoint-initdb.d/init.sql
    networks:
      - arbitrage-network
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres"]
      interval: 10s
      timeout: 5s
      retries: 5

  # Prometheus for metrics
  prometheus:
    image: prom/prometheus:latest
    container_name: arbitrage-prometheus
    restart: unless-stopped
    ports:
      - "9090:9090"
    volumes:
      - ./prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro
      - ./prometheus/alert_rules.yml:/etc/prometheus/alert_rules.yml:ro
      - prometheus-data:/prometheus
    command:
      - '--config.file=/etc/prometheus/prometheus.yml'
      - '--storage.tsdb.path=/prometheus'
      - '--web.enable-lifecycle'
    networks:
      - arbitrage-network

  # Grafana for dashboards
  grafana:
    image: grafana/grafana:latest
    container_name: arbitrage-grafana
    restart: unless-stopped
    environment:
      - GF_SECURITY_ADMIN_PASSWORD=admin
      - GF_USERS_ALLOW_SIGN_UP=false
    ports:
      - "3000:3000"
    volumes:
      - grafana-data:/var/lib/grafana
      - ./grafana/provisioning:/etc/grafana/provisioning:ro
    depends_on:
      - prometheus
    networks:
      - arbitrage-network

volumes:
  redis-data:
  postgres-data:
  prometheus-data:
  grafana-data:

networks:
  arbitrage-network:
    driver: bridge
```

### 2.3 Docker Compose (Testing)

```yaml
# docker-compose.test.yml

version: "3.9"

services:
  test-runner:
    build:
      context: .
      dockerfile: Dockerfile.test
    environment:
      - ENV=testing
      - REDIS_URL=redis://redis:6379
      - DATABASE_URL=postgresql://postgres:postgres@postgres:5432/test_arbitrage
      - LOG_LEVEL=WARNING
    depends_on:
      redis:
        condition: service_healthy
      postgres:
        condition: service_healthy
    volumes:
      - ./src:/app/src:ro
      - ./tests:/app/tests:ro
      - ./coverage:/app/coverage
    command: pytest tests/ -v --cov=src --cov-report=xml:/app/coverage/coverage.xml

  redis:
    image: redis:7-alpine
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 5

  postgres:
    image: timescale/timescaledb:latest-pg15
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: postgres
      POSTGRES_DB: test_arbitrage
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres"]
      interval: 5s
      timeout: 3s
      retries: 5
```

---

## 3. Kubernetes Manifests

### 3.1 Namespace and ConfigMap

```yaml
# k8s/namespace.yaml
apiVersion: v1
kind: Namespace
metadata:
  name: arbitrage-bot
  labels:
    app: arbitrage-bot
    environment: production

---
# k8s/configmap.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: arbitrage-bot-config
  namespace: arbitrage-bot
data:
  LOG_LEVEL: "INFO"
  REDIS_URL: "redis://redis-master:6379"
  DATABASE_URL: "postgresql://postgres:5432/arbitrage"
  PROMETHEUS_PORT: "8080"
  
  # Trading configuration
  PAPER_TRADING: "false"
  MIN_PROFIT_THRESHOLD: "0.001"
  MAX_POSITION_SIZE: "10000"
  
  # Risk configuration
  MAX_DAILY_LOSS: "1000"
  MAX_DRAWDOWN_PCT: "0.05"
  CIRCUIT_BREAKER_THRESHOLD: "5"
```

### 3.2 Secrets (Template)

```yaml
# k8s/secrets.yaml (TEMPLATE - use sealed-secrets or external-secrets in production)
apiVersion: v1
kind: Secret
metadata:
  name: arbitrage-bot-secrets
  namespace: arbitrage-bot
type: Opaque
stringData:
  # Exchange API keys (use external secrets manager in production)
  BINANCE_API_KEY: "<your-binance-api-key>"
  BINANCE_API_SECRET: "<your-binance-api-secret>"
  COINBASE_API_KEY: "<your-coinbase-api-key>"
  COINBASE_API_SECRET: "<your-coinbase-api-secret>"
  COINBASE_PASSPHRASE: "<your-coinbase-passphrase>"
  
  # Database credentials
  DATABASE_PASSWORD: "<your-db-password>"
  
  # Alert webhooks
  SLACK_WEBHOOK_URL: "<your-slack-webhook>"
  TELEGRAM_BOT_TOKEN: "<your-telegram-token>"
  TELEGRAM_CHAT_ID: "<your-chat-id>"
```

### 3.3 Deployment

```yaml
# k8s/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: arbitrage-bot
  namespace: arbitrage-bot
  labels:
    app: arbitrage-bot
    component: trading-engine
spec:
  replicas: 1  # Single instance for trading (avoid duplicate orders)
  strategy:
    type: Recreate  # Ensure no overlap during updates
  selector:
    matchLabels:
      app: arbitrage-bot
      component: trading-engine
  template:
    metadata:
      labels:
        app: arbitrage-bot
        component: trading-engine
      annotations:
        prometheus.io/scrape: "true"
        prometheus.io/port: "8080"
        prometheus.io/path: "/metrics"
    spec:
      serviceAccountName: arbitrage-bot
      securityContext:
        runAsNonRoot: true
        runAsUser: 1000
        fsGroup: 1000
      
      containers:
        - name: arbitrage-bot
          image: arbitrage-bot:latest
          imagePullPolicy: Always
          
          ports:
            - name: http
              containerPort: 8080
              protocol: TCP
            - name: metrics
              containerPort: 9090
              protocol: TCP
          
          envFrom:
            - configMapRef:
                name: arbitrage-bot-config
            - secretRef:
                name: arbitrage-bot-secrets
          
          resources:
            requests:
              memory: "256Mi"
              cpu: "250m"
            limits:
              memory: "1Gi"
              cpu: "1000m"
          
          livenessProbe:
            httpGet:
              path: /health/live
              port: http
            initialDelaySeconds: 10
            periodSeconds: 10
            timeoutSeconds: 5
            failureThreshold: 3
          
          readinessProbe:
            httpGet:
              path: /health/ready
              port: http
            initialDelaySeconds: 5
            periodSeconds: 5
            timeoutSeconds: 3
            failureThreshold: 3
          
          volumeMounts:
            - name: logs
              mountPath: /app/logs
            - name: config
              mountPath: /app/config
              readOnly: true
      
      volumes:
        - name: logs
          emptyDir: {}
        - name: config
          configMap:
            name: arbitrage-bot-config
      
      affinity:
        podAntiAffinity:
          preferredDuringSchedulingIgnoredDuringExecution:
            - weight: 100
              podAffinityTerm:
                labelSelector:
                  matchLabels:
                    app: arbitrage-bot
                topologyKey: kubernetes.io/hostname
      
      tolerations:
        - key: "trading"
          operator: "Equal"
          value: "true"
          effect: "NoSchedule"
```

### 3.4 Service and Ingress

```yaml
# k8s/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: arbitrage-bot
  namespace: arbitrage-bot
  labels:
    app: arbitrage-bot
spec:
  type: ClusterIP
  ports:
    - name: http
      port: 80
      targetPort: 8080
    - name: metrics
      port: 9090
      targetPort: 9090
  selector:
    app: arbitrage-bot
    component: trading-engine

---
# k8s/ingress.yaml (optional - for API access)
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: arbitrage-bot
  namespace: arbitrage-bot
  annotations:
    kubernetes.io/ingress.class: nginx
    cert-manager.io/cluster-issuer: letsencrypt-prod
spec:
  tls:
    - hosts:
        - api.arbitrage-bot.example.com
      secretName: arbitrage-bot-tls
  rules:
    - host: api.arbitrage-bot.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: arbitrage-bot
                port:
                  number: 80
```

### 3.5 Horizontal Pod Autoscaler (for collectors)

```yaml
# k8s/hpa.yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: arbitrage-collector-hpa
  namespace: arbitrage-bot
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: arbitrage-collector
  minReplicas: 1
  maxReplicas: 3
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 70
    - type: Resource
      resource:
        name: memory
        target:
          type: Utilization
          averageUtilization: 80
  behavior:
    scaleDown:
      stabilizationWindowSeconds: 300
      policies:
        - type: Percent
          value: 10
          periodSeconds: 60
    scaleUp:
      stabilizationWindowSeconds: 60
      policies:
        - type: Percent
          value: 100
          periodSeconds: 15
```

---

## 4. CI/CD Pipeline

### 4.1 GitHub Actions Workflow

```yaml
# .github/workflows/ci.yml

name: CI/CD Pipeline

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]
  release:
    types: [published]

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository }}
  PYTHON_VERSION: "3.11"

jobs:
  # Lint and type check
  lint:
    name: Lint & Type Check
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      
      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install ruff mypy black isort
          pip install -r requirements.txt
      
      - name: Run ruff
        run: ruff check src/ tests/
      
      - name: Run black
        run: black --check src/ tests/
      
      - name: Run isort
        run: isort --check-only src/ tests/
      
      - name: Run mypy
        run: mypy src/ --ignore-missing-imports

  # Unit tests
  test:
    name: Unit Tests
    runs-on: ubuntu-latest
    needs: lint
    services:
      redis:
        image: redis:7-alpine
        ports:
          - 6379:6379
        options: >-
          --health-cmd "redis-cli ping"
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
      
      postgres:
        image: timescale/timescaledb:latest-pg15
        env:
          POSTGRES_USER: postgres
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: test_arbitrage
        ports:
          - 5432:5432
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5

    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      
      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt
          pip install -r requirements-dev.txt
      
      - name: Run unit tests
        env:
          REDIS_URL: redis://localhost:6379
          DATABASE_URL: postgresql://postgres:postgres@localhost:5432/test_arbitrage
          ENV: testing
        run: |
          pytest tests/unit/ -v --cov=src --cov-report=xml --cov-report=html
      
      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          file: coverage.xml
          fail_ci_if_error: true

  # Integration tests
  integration-test:
    name: Integration Tests
    runs-on: ubuntu-latest
    needs: test
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@v3
      
      - name: Run integration tests
        run: |
          docker compose -f docker-compose.test.yml up --build --abort-on-container-exit
          docker compose -f docker-compose.test.yml down -v

  # Build and push Docker image
  build:
    name: Build & Push Image
    runs-on: ubuntu-latest
    needs: [test, integration-test]
    if: github.event_name != 'pull_request'
    permissions:
      contents: read
      packages: write
    
    outputs:
      image-tag: ${{ steps.meta.outputs.tags }}
    
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@v3
      
      - name: Login to Container Registry
        uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      
      - name: Extract metadata
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=ref,event=branch
            type=ref,event=pr
            type=semver,pattern={{version}}
            type=sha
      
      - name: Build and push
        uses: docker/build-push-action@v5
        with:
          context: .
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max

  # Deploy to staging
  deploy-staging:
    name: Deploy to Staging
    runs-on: ubuntu-latest
    needs: build
    if: github.ref == 'refs/heads/develop'
    environment: staging
    
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up kubectl
        uses: azure/setup-kubectl@v3
      
      - name: Configure kubectl
        run: |
          echo "${{ secrets.KUBE_CONFIG_STAGING }}" | base64 -d > kubeconfig
          echo "KUBECONFIG=$(pwd)/kubeconfig" >> $GITHUB_ENV
      
      - name: Deploy to staging
        run: |
          kubectl set image deployment/arbitrage-bot \
            arbitrage-bot=${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}:${{ github.sha }} \
            -n arbitrage-bot-staging
          kubectl rollout status deployment/arbitrage-bot -n arbitrage-bot-staging

  # Deploy to production
  deploy-production:
    name: Deploy to Production
    runs-on: ubuntu-latest
    needs: build
    if: github.event_name == 'release'
    environment: production
    
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up kubectl
        uses: azure/setup-kubectl@v3
      
      - name: Configure kubectl
        run: |
          echo "${{ secrets.KUBE_CONFIG_PRODUCTION }}" | base64 -d > kubeconfig
          echo "KUBECONFIG=$(pwd)/kubeconfig" >> $GITHUB_ENV
      
      - name: Deploy to production
        run: |
          # Update image tag in kustomization
          cd k8s/overlays/production
          kustomize edit set image arbitrage-bot=${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}:${{ github.event.release.tag_name }}
          
          # Apply changes
          kustomize build . | kubectl apply -f -
          kubectl rollout status deployment/arbitrage-bot -n arbitrage-bot
      
      - name: Notify deployment
        uses: slackapi/slack-github-action@v1
        with:
          payload: |
            {
              "text": "Production deployment successful: ${{ github.event.release.tag_name }}"
            }
        env:
          SLACK_WEBHOOK_URL: ${{ secrets.SLACK_WEBHOOK_URL }}
```

### 4.2 Pre-commit Hooks

```yaml
# .pre-commit-config.yaml

repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.5.0
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
      - id: check-json
      - id: check-added-large-files
        args: ['--maxkb=1000']
      - id: check-merge-conflict
      - id: detect-private-key

  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.1.6
    hooks:
      - id: ruff
        args: [--fix, --exit-non-zero-on-fix]

  - repo: https://github.com/psf/black
    rev: 23.11.0
    hooks:
      - id: black

  - repo: https://github.com/pycqa/isort
    rev: 5.12.0
    hooks:
      - id: isort

  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.7.0
    hooks:
      - id: mypy
        additional_dependencies: [types-all]
        args: [--ignore-missing-imports]

  - repo: local
    hooks:
      - id: pytest-check
        name: pytest-check
        entry: pytest tests/unit/ -x -q
        language: system
        pass_filenames: false
        always_run: true
```

---

## 5. Database Migrations

### 5.1 Alembic Configuration

```python
# alembic/env.py

from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from alembic import context
import os

# Import models
from arbitrage_bot.models import Base

config = context.config

# Set database URL from environment
config.set_main_option(
    "sqlalchemy.url",
    os.environ.get("DATABASE_URL", "postgresql://localhost/arbitrage")
)

fileConfig(config.config_file_name)
target_metadata = Base.metadata


def run_migrations_offline():
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

### 5.2 Initial Migration

```python
# alembic/versions/001_initial_schema.py

"""Initial schema

Revision ID: 001
Create Date: 2024-01-01 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Create trades table
    op.create_table(
        'trades',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('opportunity_id', sa.String(64), nullable=False, index=True),
        sa.Column('strategy', sa.String(32), nullable=False),
        sa.Column('exchange', sa.String(32), nullable=False),
        sa.Column('symbol', sa.String(20), nullable=False),
        sa.Column('side', sa.String(10), nullable=False),
        sa.Column('amount', sa.Numeric(20, 8), nullable=False),
        sa.Column('price', sa.Numeric(20, 8), nullable=False),
        sa.Column('fee', sa.Numeric(20, 8), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('order_id', sa.String(64)),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('executed_at', sa.DateTime(timezone=True)),
    )
    
    # Create opportunities table
    op.create_table(
        'opportunities',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('strategy', sa.String(32), nullable=False),
        sa.Column('symbol', sa.String(20), nullable=False),
        sa.Column('gross_profit', sa.Numeric(20, 8)),
        sa.Column('net_profit', sa.Numeric(20, 8)),
        sa.Column('profit_pct', sa.Numeric(10, 6)),
        sa.Column('required_capital', sa.Numeric(20, 8)),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('detected_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('executed_at', sa.DateTime(timezone=True)),
        sa.Column('metadata', postgresql.JSONB),
    )
    
    # Create price_history hypertable (TimescaleDB)
    op.create_table(
        'price_history',
        sa.Column('time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('exchange', sa.String(32), nullable=False),
        sa.Column('symbol', sa.String(20), nullable=False),
        sa.Column('bid', sa.Numeric(20, 8)),
        sa.Column('ask', sa.Numeric(20, 8)),
        sa.Column('bid_size', sa.Numeric(20, 8)),
        sa.Column('ask_size', sa.Numeric(20, 8)),
    )
    
    # Create hypertable
    op.execute("""
        SELECT create_hypertable('price_history', 'time', 
            chunk_time_interval => INTERVAL '1 day');
    """)
    
    # Create index
    op.create_index(
        'ix_price_history_exchange_symbol_time',
        'price_history',
        ['exchange', 'symbol', 'time']
    )
    
    # Create portfolio_snapshots table
    op.create_table(
        'portfolio_snapshots',
        sa.Column('time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('total_value', sa.Numeric(20, 8)),
        sa.Column('daily_pnl', sa.Numeric(20, 8)),
        sa.Column('drawdown', sa.Numeric(10, 6)),
        sa.Column('balances', postgresql.JSONB),
    )
    
    op.execute("""
        SELECT create_hypertable('portfolio_snapshots', 'time');
    """)


def downgrade():
    op.drop_table('portfolio_snapshots')
    op.drop_table('price_history')
    op.drop_table('opportunities')
    op.drop_table('trades')
```

---

## 6. Deployment Scripts

### 6.1 Deploy Script

```bash
#!/bin/bash
# scripts/deploy.sh

set -euo pipefail

# Configuration
ENVIRONMENT=${1:-staging}
IMAGE_TAG=${2:-latest}
NAMESPACE="arbitrage-bot-${ENVIRONMENT}"

echo "Deploying to ${ENVIRONMENT} with image tag: ${IMAGE_TAG}"

# Validate environment
if [[ ! "${ENVIRONMENT}" =~ ^(staging|production)$ ]]; then
    echo "Invalid environment: ${ENVIRONMENT}"
    exit 1
fi

# Check cluster access
if ! kubectl cluster-info &> /dev/null; then
    echo "Cannot connect to Kubernetes cluster"
    exit 1
fi

# Run pre-deployment checks
echo "Running pre-deployment checks..."

# Check if namespace exists
if ! kubectl get namespace "${NAMESPACE}" &> /dev/null; then
    echo "Creating namespace: ${NAMESPACE}"
    kubectl create namespace "${NAMESPACE}"
fi

# Run database migrations
echo "Running database migrations..."
kubectl run migration-job \
    --image="arbitrage-bot:${IMAGE_TAG}" \
    --restart=Never \
    --namespace="${NAMESPACE}" \
    --env="DATABASE_URL=${DATABASE_URL}" \
    --command -- alembic upgrade head

# Wait for migration to complete
kubectl wait --for=condition=Ready pod/migration-job --namespace="${NAMESPACE}" --timeout=120s
kubectl delete pod migration-job --namespace="${NAMESPACE}"

# Apply Kubernetes manifests
echo "Applying Kubernetes manifests..."
kubectl apply -k "k8s/overlays/${ENVIRONMENT}"

# Update image
echo "Updating image to: arbitrage-bot:${IMAGE_TAG}"
kubectl set image deployment/arbitrage-bot \
    arbitrage-bot="arbitrage-bot:${IMAGE_TAG}" \
    --namespace="${NAMESPACE}"

# Wait for rollout
echo "Waiting for rollout to complete..."
kubectl rollout status deployment/arbitrage-bot --namespace="${NAMESPACE}" --timeout=300s

# Run post-deployment health check
echo "Running post-deployment health check..."
sleep 10

HEALTH_STATUS=$(kubectl exec -it deploy/arbitrage-bot -n "${NAMESPACE}" -- \
    curl -s http://localhost:8080/health/ready | jq -r '.status')

if [[ "${HEALTH_STATUS}" != "healthy" ]]; then
    echo "Health check failed! Rolling back..."
    kubectl rollout undo deployment/arbitrage-bot --namespace="${NAMESPACE}"
    exit 1
fi

echo "Deployment successful!"
```

### 6.2 Rollback Script

```bash
#!/bin/bash
# scripts/rollback.sh

set -euo pipefail

ENVIRONMENT=${1:-staging}
REVISION=${2:-1}
NAMESPACE="arbitrage-bot-${ENVIRONMENT}"

echo "Rolling back deployment in ${ENVIRONMENT}"

# Check current status
kubectl rollout history deployment/arbitrage-bot --namespace="${NAMESPACE}"

# Rollback
kubectl rollout undo deployment/arbitrage-bot --namespace="${NAMESPACE}" --to-revision="${REVISION}"

# Wait for rollout
kubectl rollout status deployment/arbitrage-bot --namespace="${NAMESPACE}" --timeout=300s

echo "Rollback complete"
```

---

## 7. Monitoring Integration

### 7.1 Prometheus Configuration

```yaml
# prometheus/prometheus.yml

global:
  scrape_interval: 15s
  evaluation_interval: 15s

alerting:
  alertmanagers:
    - static_configs:
        - targets:
            - alertmanager:9093

rule_files:
  - /etc/prometheus/alert_rules.yml

scrape_configs:
  - job_name: 'arbitrage-bot'
    kubernetes_sd_configs:
      - role: pod
    relabel_configs:
      - source_labels: [__meta_kubernetes_pod_annotation_prometheus_io_scrape]
        action: keep
        regex: true
      - source_labels: [__meta_kubernetes_pod_annotation_prometheus_io_path]
        action: replace
        target_label: __metrics_path__
        regex: (.+)
      - source_labels: [__address__, __meta_kubernetes_pod_annotation_prometheus_io_port]
        action: replace
        regex: ([^:]+)(?::\d+)?;(\d+)
        replacement: $1:$2
        target_label: __address__
      - source_labels: [__meta_kubernetes_namespace]
        action: replace
        target_label: namespace
      - source_labels: [__meta_kubernetes_pod_name]
        action: replace
        target_label: pod

  - job_name: 'redis'
    static_configs:
      - targets: ['redis:9121']

  - job_name: 'postgres'
    static_configs:
      - targets: ['postgres:9187']
```

---

## Summary

This document covers the complete deployment and automation infrastructure:

1. **Containerization**: Multi-stage Dockerfile with security best practices
2. **Docker Compose**: Development and testing configurations
3. **Kubernetes**: Production-ready manifests with HPA, health checks, and security
4. **CI/CD Pipeline**: GitHub Actions workflow for lint, test, build, and deploy
5. **Database Migrations**: Alembic-based migration system
6. **Deployment Scripts**: Automated deployment and rollback scripts
7. **Monitoring Integration**: Prometheus and Grafana configuration

→ Proceed to **Stage 9: Optimization & Scaling**
