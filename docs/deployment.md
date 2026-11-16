# Deployment

## Supported packaging

The backend Dockerfile uses Node to build React, then copies its output into a Python 3.11 image. FastAPI serves the SPA and `/api` in one service. Run exactly one Uvicorn worker/instance: jobs are in-process. The optional frontend Dockerfile builds a separate nginx static UI which proxies `/api` to the `freightpay` Compose service. Both Dockerfiles are supplied; the default requires only the single-service image.

From the repository root:

```powershell
Copy-Item .env.example .env
# Edit .env: GEMINI_API_KEY and a strong ACCESS_TOKEN; leave reset disabled.
docker compose up --build -d
docker compose ps
```

Visit localhost:8000. Docker health checks call the public database-backed health route. The named `freightpay-storage` volume persists `/app/storage`, including SQLite and immutable uploads. Do not use `docker compose down -v` if history must survive. Docker must be installed/running; this implementation environment did not provide it, so container execution is not claimed.

## Persistent single-instance hosting

Choose a container host supporting a persistent writable disk, HTTPS and runtime secrets. Build with repository root as context and `backend/Dockerfile`. Configure port 8000, one instance, health path `/api/health`, persistent disk `/app/storage`, `DATABASE_URL=sqlite:////app/storage/freightpay.db`, `STORAGE_DIR=/app/storage`, `GEMINI_API_KEY`, available `GEMINI_MODEL`, strong `ACCESS_TOKEN`, exact `CORS_ORIGINS` if serving a separate frontend, and `DEMO_RESET_ENABLED=false`. Keep secrets in the host's environment settings, never in an image or Git. Mount permissions must allow UID 10001 to write the disk. The default Compose named volume inherits image directory ownership; a host bind mount may require operator permissions setup.

An example operator build command is `docker build -f backend/Dockerfile -t freightpay-ai .`. Push to your selected host's registry and deploy that image through the platform; no host/account or registry credential was supplied, so no public deployment was performed. Verify HTTPS, access-token denial without credentials, successful health, real sample extraction and persistence across a restart before sharing a URL.

Platforms with ephemeral filesystems are unsuitable for SQLite/documents. PostgreSQL plus durable object storage, appropriate driver/migrations and an object-storage adapter must be implemented before using such a platform; merely changing DATABASE_URL does not make document storage durable. Cloudflare Sites Workers do not run this Python/PyMuPDF stack, so this repository is packaged for a Python/container host rather than a frontend-only publication.

## Operations

Back up database and documents consistently; SQLite WAL mode means copying only a live `.db` without a backup/checkpoint strategy is insufficient. Startup marks interrupted jobs FAILED; retry them in Workflow history. A healthy process does not prove Google Gemini credentials/model access; run the optional smoke script. Keep test databases separate from demo data. Policies are append-only and original extraction is retained, but the SQLite file is not a tamper-proof compliance archive.

Before production add SSO/RBAC, tenant isolation, encryption, object storage, durable work queues, PostgreSQL row locks/atomic updates, migrations, retention, structured metrics/alerts, ERP idempotency and three-way matching. Restrict demo access with the shared token or the hosting platform. This is not enterprise-grade access control.

## Vercel frontend and Railway backend

A working split deployment is documented in [live deployment](live_deployment.md). The Vercel project uses root directory `frontend` and the public VITE_API_BASE_URL setting. The existing Python backend runs as one container on Railway with a persistent volume, exact CORS origin and server-only Gemini/access secrets. Local databases and uploaded documents are excluded from both source uploads. The current backend uses limited free trial credit; it is not perpetual free hosting. Deployments were performed through CLIs, not automatic Git triggers.
