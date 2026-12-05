# Deploying `secdogie.com` on Cloudflare Pages + Workers + Durable Objects (Phase B)

`site/` is a zero-build-step, zero-third-party-runtime-dependency Cloudflare Workers + Static Assets + Durable Objects application (`UserEdgeHub`).

## 1. Prerequisites

```bash
npm install -g wrangler
wrangler login
```

## 2. Configure Secrets (Never Commit Secrets to Git)

```bash
cd site
# 32+ byte random secret for HMAC-SHA256 HttpOnly session cookies
wrangler secret put SESSION_SECRET

# Google OAuth 2.0 (Redirect URI: https://secdogie.com/api/auth/google/callback)
wrangler secret put GOOGLE_CLIENT_ID
wrangler secret put GOOGLE_CLIENT_SECRET

# GitHub OAuth App (Callback URL: https://secdogie.com/api/auth/github/callback)
wrangler secret put GITHUB_CLIENT_ID
wrangler secret put GITHUB_CLIENT_SECRET
```

## 3. Verify Locally Before Deploy

```bash
npm --prefix site run check
npm --prefix site test
```

## 4. Deploy to `secdogie.com`

```bash
cd site
wrangler deploy
```

Then attach custom domain `secdogie.com` (and `www.secdogie.com` redirect) in the Cloudflare Dashboard → Workers & Pages → `secdogie-edge` → Settings → Domains & Routes.

> **Important (Cloudflare Pages vs. Workers Git integration):**
> - Set **Root directory** to **`site`** when deploying with `npx wrangler deploy` (so Cloudflare loads `site/wrangler.toml`, `UserEdgeHub` Durable Object, and `/api/*` endpoints).
> - If deploying purely as static **Cloudflare Pages**, set **Build output directory** to **`site`** (do **not** point it at legacy files; `docs/index.html` is kept synced as a static standalone fallback only, without `/api/*` signaling endpoints).
> - When attaching a custom preview domain (e.g. `https://ai.am000.dpdns.org`), override `PUBLIC_ORIGIN` in Worker Variables so OAuth callbacks match your host.

## 5. Production Privacy Verification Checklist

1. `GET https://secdogie.com/api/health` returns `200` with `{"ok": true, "locales": ["zh", "en", "ja"]}`.
2. `GET https://secdogie.com/zh`, `/en`, `/ja` render with `Content-Language` set.
3. `POST https://secdogie.com/api/auth/sandbox` with `{"api_key": "sk-test"}` returns **`400`** (`api_keys_and_plaintext_must_stay_client_local`).
4. `GET https://secdogie.com/api/downloads` returns verified SHA-256 release manifest for standalone pure-UIA `atlas_mct` modules and full desktop Studio releases.
5. `GET https://secdogie.com/api/hub/nodes` without a session cookie returns **`401`**.
