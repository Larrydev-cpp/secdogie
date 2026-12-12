# SecDogie Ambient Bridge (Optional Manifest V3 Extension)

Read-only cross-site companion bridge for continuous SecDogie ambient awareness
while browsing `google.com`, `x.com`, `github.com`, and `arxiv.org` — even when
no SecDogie browser tab is open (Milestone 101-D).

## Privacy & Red-Line Guarantees (R3 & R6)

- **Zero pixels / zero screenshots**: does **not** request `tabCapture`,
  `desktopCapture`, or access `<canvas>` / `<img>` / `<video>` buffers.
- **Zero cookies / zero credentials**: does **not** request `cookies`,
  `webRequest`, or `history` permissions. Skips `/messages`, `/settings`,
  `/login`, `/account`, `/oauth`, and any focused `<input type="password">`,
  `<textarea>`, or `contenteditable` element.
- **Strict `<= 256 B` non-pixel pulse**: emits only `{ domain, title, topic_hint? }`
  and rejects any unexpected or forbidden key fail-closed.
- **Zero plaintext console logging** and **zero third-party forwarding**.

## Targets

1. **Local `secdogie-life` daemon** (default): `http://127.0.0.1:47158/api/local/ambient`
2. **Optional self-hosted private Edge Brain**: set `edgeOrigin` (`https://...`)
   and `edgeEnabled: true` in `chrome.storage.local`, and your short-lived
   session token (`edgeToken`) in `chrome.storage.session` (obtained from
   `POST /api/edge/auth` using your Cloudflare `ADMIN_KEY` secret).

## Load Unpacked (Chrome / Edge)

1. Open `chrome://extensions` (or `edge://extensions`).
2. Enable **Developer mode**.
3. Click **Load unpacked** and select `extensions/secdogie_ambient_bridge/`.
