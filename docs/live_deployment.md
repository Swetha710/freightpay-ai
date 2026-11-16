# Live deployment

Deployed and verified on 2026-11-16.

- Frontend: https://freightpay-ai.vercel.app (Vercel Hobby)
- Backend: https://freightpay-backend-production.up.railway.app (Railway trial-credit service)
- Public health: https://freightpay-backend-production.up.railway.app/api/health
- Source: https://github.com/Swetha710/freightpay-ai (private)

## Access

The hosted interview demo now opens directly without a login or access token, as requested by the owner. ACCESS_TOKEN is unset on the Railway backend. Anyone with the URL can use the synthetic demo and consume its free Gemini/backend quota. GEMINI_API_KEY remains a server-only secret, set with the owner's explicit approval; the Google project has paid billing disabled. Database reset remains disabled. To restore protection later, set a strong ACCESS_TOKEN on Railway and redeploy the existing backend image; the frontend detects the protected health setting automatically.

This remains a public synthetic demo with simulated analyst/manager roles, not production SSO/RBAC. Demo database reset is disabled on the hosted instance.

## Verified on the actual deployments

- Anonymous frontend and client-side deep links return HTTP 200.
- Backend health reports database OK, Gemini configured and reset disabled; the interview configuration has access protection disabled.
- The initial protected deployment rejected anonymous financial API requests with HTTP 401. Public interview mode now allows anonymous dashboard access.
- CORS accepts the exact production origin `https://freightpay-ai.vercel.app`.
- The served frontend bundle points to the deployed backend, with neither the Gemini key nor the demo token present in its JavaScript.
- A real two-document batch completed using the configured Google Gemini SDK: `happy-path.pdf` returned READY_FOR_APPROVAL and scanned `scanned-missing-po.pdf` returned NEEDS_REVIEW.
- Initial headless Edge verification covered the login page, authenticated dashboard, invoice review, original PDF viewer, process page, deep links and mobile layout. The public interview configuration is also checked in a fresh browser session without a saved token.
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
- Secret: GEMINI_API_KEY. ACCESS_TOKEN is unset for the owner-requested public interview demo.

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
