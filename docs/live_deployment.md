# Live deployment

Deployed and verified on 2026-11-16.

- Frontend: https://freightpay-ai.vercel.app (Vercel Hobby)
- Backend: https://freightpay-backend-production.up.railway.app (Railway trial-credit service)
- Public health: https://freightpay-backend-production.up.railway.app/api/health
- Source: https://github.com/Swetha710/freightpay-ai (private)

## Access

The production page is publicly reachable and asks for a workspace access token. The operator's generated token is stored only in the local ignored file `storage/deployment-access.txt`; copy it into the login form. It is not committed, included in a deployment archive, or built into JavaScript. If it is lost, rotate ACCESS_TOKEN in the Railway service and use the replacement. GEMINI_API_KEY is a backend secret only, set with the user's explicit approval. The configured Google project has paid billing disabled.

This remains a synthetic demo with simulated analyst/manager roles and a shared access token, not production SSO/RBAC. Demo database reset is disabled on the hosted instance.

## Verified on the actual deployments

- Anonymous frontend and client-side deep links return HTTP 200.
- Backend health reports database OK, Gemini configured, access protection enabled and reset disabled.
- Anonymous financial API requests return HTTP 401.
- CORS accepts the exact production origin `https://freightpay-ai.vercel.app`.
- The served frontend bundle points to the deployed backend, with neither the Gemini key nor the demo token present in its JavaScript.
- A real two-document batch completed using the configured Google Gemini SDK: `happy-path.pdf` returned READY_FOR_APPROVAL and scanned `scanned-missing-po.pdf` returned NEEDS_REVIEW.
- Headless Edge verified the login page, authenticated dashboard, invoice review, original PDF viewer, process page, deep-link routing and mobile layout without browser errors.
- After checking there were no active workflows, the backend container was restarted. Its startup log confirmed a new process mounted the volume. Both completed invoice runs and original PDFs survived. PO-1001 remained $5,000; no invoice was approved or allocated by verification.

The two sample submissions remain available for review. Uploading the identical PDF again correctly links to its existing invoice. Local SQLite/documents were not uploaded or reset.

## Infrastructure settings

Vercel project `freightpay-ai`, scope `swetha710s-projects`:

- Root directory: `frontend`
- Framework: Vite
- Install: `npm ci`; build: `npm run build`; output: `dist`
- `VITE_API_BASE_URL=https://freightpay-backend-production.up.railway.app/api`
- SPA rewrites: `frontend/vercel.json`

Railway project `freightpay-ai`, service `freightpay-backend`, production environment:

- Repository-root upload, existing `backend/Dockerfile`
- Exactly one instance / Uvicorn worker
- Attached 500 MB persistent volume at `/app/storage`
- `DATABASE_URL=sqlite:////app/storage/freightpay.db`
- `STORAGE_DIR=/app/storage`, `PORT=8000`
- `RAILWAY_DOCKERFILE_PATH=backend/Dockerfile`
- `RAILWAY_RUN_UID=0`, required for this provider's volume permissions with the existing image (see Railway volume documentation)
- Health path `/api/health`, startup health window 300 seconds
- Idle sleeping enabled; restart on failure, maximum 3 retries
- Concurrency 2; Gemini model `gemini-3.1-flash-lite`
- Exact production CORS origin; hosted demo reset disabled
- Secrets: GEMINI_API_KEY and ACCESS_TOKEN

Service settings are stored directly on Railway. No deprecated railway.json/railway.toml is required. `.railwayignore`, `.vercelignore` and `.dockerignore` explicitly exclude local environment files, credentials, SQLite databases, uploaded documents, local tooling and caches.

## Free-only limitation

No paid hosting subscription was enabled or billing details added. Vercel was confirmed on Hobby. Railway reported a new 30-day trial, $5 credit and no paid subscription before provisioning. Backend runtime and volume storage consume that included credit; this is not a promise of perpetual free availability. The backend can stop after quota/credit exhaustion. Railway's documentation also describes trial-volume cleanup after credit expiration. Back up important demo records and review the account's current quota before a recording.

Official references: https://docs.railway.com/pricing/free-trial and https://docs.railway.com/pricing/plans. Vercel Functions cannot provide the durable local storage expected by the current SQLite/PDF backend, so the backend runs on the persistent Railway service rather than inside a Vercel Function.

## Updating the deployments

Both initial deployments were made from checked source through authenticated CLIs. GitHub's private-repository app permission was not yet granted to Vercel, so a Git push alone does not currently redeploy either host. Connect the hosting apps to the private repository later if automatic deployments are desired.

For manual updates, use the official Vercel and Railway CLIs, authenticate to the same accounts, and run from the repository root:

```powershell
vercel link --yes --project freightpay-ai --scope swetha710s-projects
vercel deploy --prod --yes --scope swetha710s-projects
railway link --project b8700329-1731-4540-8ff8-60f0b0459803 --environment production --service freightpay-backend
railway up --service freightpay-backend --environment production --detach
```

Check build/runtime logs and health before sharing an updated URL. Never commit `.env`, `.env.local`, provider login files or the demo token. Never prefix Gemini keys or access tokens with VITE_.
