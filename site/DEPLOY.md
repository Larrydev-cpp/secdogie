# Deploying `secdogie.com` / `ai.am000.dpdns.org` on Cloudflare Workers

`site/` is a zero-build-step, zero-third-party-npm-dependency **Cloudflare Workers + Workers Static Assets + Durable Objects (`UserEdgeHub`)** production application.

A single `npx wrangler deploy` deploys:
- All static frontend assets (`index.html`, `app.js`, `worker-brain.js`, `ed25519.js`, `coral-engine.js`, `styles.css`, `i18n.js`, `manifest.json`, `sw.js`, `assets/*`), excluding backend files via `.assetsignore`.
- All `/api/*` Worker routes (`run_worker_first = ["/api/*", "/zh", "/zh/*", "/en", "/en/*", "/ja", "/ja/*"]` so `/api/*` **never** falls through to static 404 or SPA HTML).
- Per-user `UserEdgeHub` SQLite Durable Object for zero-plaintext WebRTC signaling, topology, `<= 256 B` StatePulse relay, and single-use 6-digit pairing codes.

---

## 1. One-Command Production Deploy

```bash
cd site
npx wrangler login
npx wrangler secret put SESSION_SECRET   # paste a random 32+ byte string
npx wrangler deploy
```

> **Important (Why `/api/*` returned 404 before):**
> - Do **not** deploy `site/` or `docs/` as a static-only Cloudflare Pages project without a Worker — static Pages cannot serve `/api/auth/*` or `/api/hub/*`.
> - When using **Cloudflare Dashboard → Workers Builds (Git Integration)**:
>   1. Set **Root directory** to **`site`**.
>   2. Set **Deploy command** to **`npx wrangler deploy`**.
>   3. Make sure your Cloudflare Worker service name matches `name` in `site/wrangler.toml` (`secdogie-edge`), or override via `npx wrangler deploy --name <your-worker-name>`.

---

## 2. Custom Domain (`ai.am000.dpdns.org` / `secdogie.com`)

1. Open **Cloudflare Dashboard → Workers & Pages → your worker → Settings → Domains & Routes**.
2. Add Custom Domain **`ai.am000.dpdns.org`** (and/or **`secdogie.com`**).
3. `site/wrangler.toml` already lists both `https://secdogie.com` and `https://ai.am000.dpdns.org` in `ALLOWED_ORIGINS`, so OAuth redirect URIs match the request host automatically. To add another custom domain, update `ALLOWED_ORIGINS` (or `PUBLIC_ORIGIN`) in Worker Variables.

---

## 3. Passwordless Login (Zero OAuth Secrets Required!)

Right after `npx wrangler deploy`, users can immediately sign in and link their node mesh **without** Google or GitHub OAuth keys:
- **Username + Ed25519 DID Signature Login** (`/api/auth/did/challenge` → `/api/auth/did/verify`): works directly with a running local `secdogie-life` daemon (`127.0.0.1:47158`) or with the browser's persistent pure-JS Ed25519 keypair (including iOS Safari offline).
- **6-Digit Pairing Code Login** (`/api/auth/pair/issue` → `/api/auth/pair/claim`): run:
  ```bash
  secdogie-life --hub https://ai.am000.dpdns.org
  ```
  and enter the 6-digit pairing code shown in your terminal on any phone or desktop browser.

---

## 4. Optional Google & GitHub OAuth Secrets (for `ai.am000.dpdns.org`)

When `GOOGLE_CLIENT_ID` or `GITHUB_CLIENT_ID` are unset, `GET /api/auth/providers` cleanly reports `enabled: false` and the UI guides users to DID / pairing login instead of throwing an API error.

To enable OAuth on **`https://ai.am000.dpdns.org`**:

1. **Google Cloud Console → Credentials → OAuth 2.0 Client ID (Web application)**:
   - Authorized JavaScript origins: `https://ai.am000.dpdns.org` (and `https://secdogie.com`)
   - Authorized redirect URIs:
     - `https://ai.am000.dpdns.org/api/auth/google/callback`
     - `https://secdogie.com/api/auth/google/callback`
2. **GitHub → Settings → Developer settings → OAuth Apps**:
   - Homepage URL: `https://ai.am000.dpdns.org`
   - Authorization callback URL: `https://ai.am000.dpdns.org/api/auth/github/callback`
3. Upload secrets via Wrangler (never commit secrets to Git):
   ```bash
   cd site
   npx wrangler secret put GOOGLE_CLIENT_ID
   npx wrangler secret put GOOGLE_CLIENT_SECRET
   npx wrangler secret put GITHUB_CLIENT_ID
   npx wrangler secret put GITHUB_CLIENT_SECRET
   ```

---

## 5. Verify Locally Before Deploy

```bash
npm --prefix site run check
npm --prefix site test
```

## 6. Production Privacy & Connectivity Checklist

1. `GET https://ai.am000.dpdns.org/api/health` → HTTP **`200`** with `{"ok": true, "version": "2.1.0"}`.
2. `GET https://ai.am000.dpdns.org/api/auth/providers` → HTTP **`200`** reporting `did.enabled: true`, `pair_code.enabled: true`, and `google`/`github` status.
3. `GET https://ai.am000.dpdns.org/zh`, `/en`, `/ja` → HTTP **`200`** with `Content-Language` header.
4. `POST https://ai.am000.dpdns.org/api/auth/sandbox` with `{"api_key": "sk-test"}` → HTTP **`400`** fail-closed (`api_keys_and_plaintext_must_stay_client_local`).
5. `GET https://ai.am000.dpdns.org/api/hub/topology` without a session cookie → HTTP **`401`**.
6. With `secdogie-life --hub https://ai.am000.dpdns.org` running locally, Chrome/Edge preflight `OPTIONS http://127.0.0.1:47158/api/local/health` returns `Access-Control-Allow-Private-Network: true` and the web UI switches directly to `LIVE_LOCAL`.
