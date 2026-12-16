# url-slice

![CI](https://github.com/<GITHUB_USER>/url-slice/actions/workflows/ci.yml/badge.svg)

A URL shortener REST API built with **FastAPI**, used as the base for an end-to-end DevOps project: containerization, CI/CD, observability, security scanning and deployment on **Kubernetes (K3s)**.

> **Credits.** The base API (short URL creation and redirect) started from a fork of
> [`jawnchuks/url-slice`](https://github.com/jawnchuks/url-slice), licensed under MIT.
> Everything around it was added by me: the extended API, observability (metrics, structured logs, tracing),
> Dockerfile and Docker Compose stack, GitHub Actions CI/CD, SAST/DAST/image scans and the K3s manifests.

---

## Table of contents

1. [Project scope](#project-scope)
2. [Architecture](#architecture)
3. [Project structure](#project-structure)
4. [Run locally](#run-locally)
5. [Run with Docker](#run-with-docker)
6. [API](#api)
7. [Observability](#observability)
8. [CI/CD](#cicd)
9. [Security](#security)
10. [Deploy on Kubernetes (K3s)](#deploy-on-kubernetes-k3s)
11. [Configuration reference](#configuration-reference)

---

## Project scope

| Requirement | Where to find it |
|---|---|
| Backend service / REST API (< 150 lines) | `app/` |
| Git/GitHub workflow (issues, PRs, reviews) | GitHub Issues and Pull Requests of this repo |
| CI/CD pipeline (build, test, scan, deploy) | `.github/workflows/ci.yml`, `.github/workflows/cd.yml` |
| Metrics | `/metrics` endpoint, Prometheus, Grafana |
| Structured logs | JSON logs on stdout (`loguru`) |
| Tracing | OpenTelemetry, Jaeger |
| SAST | Bandit (CI job `ci`) |
| DAST | OWASP ZAP baseline (CI job `dast`) |
| Image scan | Trivy (CI job `docker-security`) |
| Containerization | `Dockerfile`, `docker-compose.yml` |
| Published image | Docker Hub: `<DOCKERHUB_USERNAME>/url-slice` |
| Kubernetes deployment | `k8s/` on K3s |

---

## Architecture

```mermaid
flowchart LR
    Client -->|HTTP :8000| API["url-slice API (FastAPI)"]
    API --> DB[(SQLite)]
    API -->|OTLP HTTP :4318| Jaeger
    Prometheus -->|scrape /metrics| API
    Grafana --> Prometheus
    Grafana --> Jaeger
```

```mermaid
flowchart LR
    Dev[git push / PR] --> CI["CI: tests + Bandit + Trivy + ZAP"]
    CI -->|success on main| CD["CD: build & push image"]
    CD --> Hub[(Docker Hub)]
    CD --> Runner["self-hosted runner"]
    Runner -->|kubectl apply| K3s[(K3s cluster)]
```

**Stack:** Python, FastAPI, SQLAlchemy, SQLite, Uvicorn, Loguru, OpenTelemetry, Prometheus, Grafana, Jaeger, Docker, GitHub Actions, K3s.

---

## Project structure

```
url-slice/
├── .github/workflows/
│   ├── ci.yml              # tests, SAST, Trivy, DAST
│   └── cd.yml              # publish image + deploy on K3s
├── app/
│   ├── main.py             # FastAPI app
│   ├── routes.py           # endpoints
│   ├── models.py           # SQLAlchemy models
│   ├── schemas.py          # Pydantic schemas
│   ├── database.py         # DB engine / session
│   └── observability.py    # logs, tracing, metrics
├── k8s/                    # Kubernetes manifests
│   ├── namespace.yml
│   ├── configmap.yml
│   ├── pvc.yml
│   ├── deployment.yml
│   └── service.yml
├── monitoring/
│   ├── prometheus.yml
│   └── grafana/provisioning/datasources/datasource.yml
├── tests/
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

---

## Run locally

Requirements: Python 3.12 (3.10+ works).

```bash
git clone https://github.com/<GITHUB_USER>/url-slice.git
cd url-slice

python -m venv venv
source venv/bin/activate          # Windows PowerShell: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt

export DATABASE_URL=sqlite:///./urls.db     # PowerShell: $env:DATABASE_URL="sqlite:///./urls.db"
uvicorn app.main:app --reload --port 8000
```

- API: <http://localhost:8000>
- Interactive docs (Swagger): <http://localhost:8000/docs>
- Metrics: <http://localhost:8000/metrics>

Run the tests:

```bash
pytest -v
```

Tracing is exported only if `OTEL_EXPORTER_OTLP_ENDPOINT` is set. To print spans in the console for debugging, set `OTEL_CONSOLE_TRACES=1`.

---

## Run with Docker

Build and run only the API:

```bash
docker build -t url-slice .
docker run -d -p 8000:8000 -e DATABASE_URL=sqlite:////data/urls.db -v urlslice-data:/data url-slice
```

Run the **full stack** (API + Prometheus + Grafana + Jaeger):

```bash
docker compose up -d --build
```

| Service | URL | Notes |
|---|---|---|
| API | <http://localhost:8000> | Swagger on `/docs` |
| Prometheus | <http://localhost:9090> | Check targets on `/targets` |
| Grafana | <http://localhost:3000> | Default login `admin` / `admin`; datasources are provisioned automatically |
| Jaeger UI | <http://localhost:16686> | Service name: `url-slice` |

Stop everything (add `-v` to also delete the volumes):

```bash
docker compose down
```

---

## API

Base URL: `http://localhost:8000`. Full interactive documentation: `/docs`.

| Method | Path | Description |
|---|---|---|
| POST | `/shorten` | Create a short URL (returns the existing one if the URL was already shortened) |
| GET | `/{short_url}` | Redirect (HTTP 307) to the original URL, `404` if the code is unknown |
| GET | `/healthz` | Liveness probe |
| GET | `/ready` | Readiness probe |
| GET | `/metrics` | Prometheus metrics |
| GET | `/docs` | Swagger UI |

Redoc is also available on <http://localhost:8000/redoc>.

**`POST /shorten`** request body:

| Field | Type | Required | Description |
|---|---|---|---|
| `original_url` | string | yes | The URL to shorten |

The API generates a random 6-character code (letters and digits). The response contains the `original_url` and the generated `short_url` code (see `schemas.URLResponse` for the exact fields). If the URL was already shortened, the existing entry is returned.

**`GET /{short_url}`** redirects (HTTP 307) to the original URL, or returns `404 {"detail": "URL not found"}` if the code does not exist.

### Examples

```bash
# Health check
curl http://localhost:8000/healthz

# Metrics
curl http://localhost:8000/metrics
```

```bash
# Create a short URL
curl -X POST http://localhost:8000/shorten \
  -H "Content-Type: application/json" \
  -d '{"original_url": "https://example.com"}'
# {"original_url": "https://example.com", "short_url": "aB3xY9", ...}

# Follow the short URL (-i shows the 307 redirect)
curl -i http://localhost:8000/aB3xY9
```

> On Windows PowerShell, use `curl.exe` instead of `curl`, or test the API from Swagger at `/docs`.

---

## Observability

| Pillar | Tool | How to see it |
|---|---|---|
| **Metrics** | `prometheus-fastapi-instrumentator` + Prometheus + Grafana | `curl localhost:8000/metrics`, Prometheus at `:9090`, Grafana at `:3000` |
| **Logs** | `loguru`, JSON on stdout | `docker logs urlshort-api` or `kubectl logs -n url-slice -l app=url-slice` |
| **Tracing** | OpenTelemetry (OTLP HTTP) + Jaeger | Jaeger UI at `:16686`, service `url-slice` |

- Every request produces one JSON log line with `method`, `path`, `status`, `duration_ms` and a `trace_id`, so a log line can be matched to its trace in Jaeger.
- `/healthz`, `/ready` and `/metrics` are excluded from logs, metrics and traces to avoid noise.
- Useful Prometheus queries:
  - Request rate: `sum(rate(http_requests_total[1m]))`
  - Latency p95: `histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le))`

<!-- TODO: add screenshots in docs/screenshots/ (Prometheus targets, Grafana dashboard, Jaeger trace, sample logs) -->

---

## CI/CD

### CI: `.github/workflows/ci.yml`

Runs on every push to `main`, every pull request to `main` and manually.

| Job | What it does |
|---|---|
| `ci` | Syntax check, `pytest`, **Bandit** SAST (report + gate) |
| `docker-security` | Docker build, **Trivy** image scan (report + gate on HIGH/CRITICAL fixable vulnerabilities) |
| `dast` | Starts the container and runs an **OWASP ZAP** baseline scan |

Reports are uploaded as workflow artifacts: `bandit-security-report`, `trivy-security-report`, `zap-dast-report`.

### CD: `.github/workflows/cd.yml`

Runs automatically when the CI succeeds on `main` (or manually).

| Job | What it does |
|---|---|
| `publish` | Builds the image and pushes it to Docker Hub, tagged with the commit SHA and `latest` |
| `deploy` | On a **self-hosted runner** (labels `self-hosted, linux, k3s`): applies the `k8s/` manifests, waits for the rollout, shows debug info and rolls back on failure |

### Required GitHub secrets

| Secret | Value |
|---|---|
| `DOCKERHUB_USERNAME` | Docker Hub username |
| `DOCKERHUB_TOKEN` | Docker Hub access token (not the password) |

### Self-hosted runner

The runner must be installed on the machine that runs K3s, with the label `k3s`, and its user must be able to read the kubeconfig (`/home/doua/.kube/config` in `cd.yml`). Install it from *Settings → Actions → Runners → New self-hosted runner*.

---

## Security

| Check | Tool | Stage | Policy |
|---|---|---|---|
| SAST | Bandit | CI, job `ci` | JSON report kept; pipeline fails on severity MEDIUM or higher |
| Image / dependency scan | Trivy | CI, job `docker-security` | JSON report kept; pipeline fails on fixable HIGH/CRITICAL |
| DAST | OWASP ZAP baseline | CI, job `dast` | Report kept as artifact |

Run the scans locally:

```bash
pip install bandit
bandit -r app -ll

docker build -t url-slice:local .
trivy image --severity HIGH,CRITICAL url-slice:local
```

<!-- TODO: add screenshots or excerpts of the SAST / DAST reports in docs/screenshots/ -->

---

## Deploy on Kubernetes (K3s)

Requirements: a running K3s cluster and `kubectl` configured (`KUBECONFIG=~/.kube/config`).

Manual deployment:

```bash
# put your image in the manifest (the CD does this automatically)
sed -i "s|IMAGE_PLACEHOLDER|<DOCKERHUB_USERNAME>/url-slice:latest|" k8s/deployment.yml

kubectl apply -f k8s/namespace.yml
kubectl apply -f k8s/configmap.yml
kubectl apply -f k8s/pvc.yml
kubectl apply -f k8s/deployment.yml
kubectl apply -f k8s/service.yml

kubectl rollout status deployment/url-slice-deployment -n url-slice
kubectl get pods,svc,pvc -n url-slice
```

Access the API:

```bash
kubectl -n url-slice get svc
kubectl -n url-slice port-forward svc/<SERVICE_NAME> 8000:8000
curl http://localhost:8000/healthz
```

Useful commands:

```bash
kubectl logs -n url-slice -l app=url-slice --tail=50
kubectl describe pods -n url-slice -l app=url-slice
kubectl rollout undo deployment/url-slice-deployment -n url-slice
```

---

## Configuration reference

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | none | SQLAlchemy URL, for example `sqlite:///./urls.db` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | unset | OTLP HTTP endpoint (for example `http://jaeger:4318`). Tracing export is disabled if unset |
| `OTEL_SERVICE_NAME` | `url-slice` | Service name shown in Jaeger |
| `OTEL_CONSOLE_TRACES` | unset | Set to `1` to also print spans on stdout |
| `OTEL_SDK_DISABLED` | unset | Set to `true` to disable OpenTelemetry (used in CI for the DAST scan) |

---

## License

This project is licensed under the MIT License, inherited from the original
[`jawnchuks/url-slice`](https://github.com/jawnchuks/url-slice) repository. See the `LICENSE` file.