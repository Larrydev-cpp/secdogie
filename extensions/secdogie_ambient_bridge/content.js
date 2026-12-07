/**
 * SecDogie Ambient Bridge — Read-Only Zero-Pixel Content Script.
 *
 * Strictly obeys R3 (zero screenshots / canvas / pixels) and R6 (zero cookies,
 * passwords, keystrokes, form inputs, or private DM threads).
 * Only reads `location.hostname`, `document.title`, and optional public
 * `meta[name="description"]` on non-private routes.
 */

(() => {
  const PRIVATE_PATH_PREFIXES = [
    "/messages",
    "/settings",
    "/login",
    "/logout",
    "/account",
    "/accounts",
    "/sessions",
    "/i/flow",
    "/oauth",
    "/auth",
    "/billing",
    "/password",
  ];
  const DEBOUNCE_MS = 2500;
  let timer = null;
  let lastKey = "";

  function isPrivateRoute() {
    const path = (location.pathname || "/").toLowerCase();
    return PRIVATE_PATH_PREFIXES.some((prefix) => path === prefix || path.startsWith(`${prefix}/`));
  }

  function hasFocusedSensitiveField() {
    const el = document.activeElement;
    if (!el || !el.tagName) return false;
    const tag = el.tagName.toUpperCase();
    if (tag === "TEXTAREA") return true;
    if (tag === "INPUT") {
      const type = String(el.getAttribute("type") || "text").toLowerCase();
      return type === "password" || type === "email" || type === "hidden" || type === "tel";
    }
    return Boolean(el.isContentEditable);
  }

  function cleanText(raw, maxLen) {
    return String(raw || "")
      .replace(/[\r\n\t\0]+/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, maxLen);
  }

  function readPublicSummary() {
    if (isPrivateRoute() || hasFocusedSensitiveField()) return null;
    const domain = cleanText(location.hostname, 64).toLowerCase();
    const title = cleanText(document.title, 96);
    if (!domain || !title) return null;
    const metaEl = document.querySelector('meta[name="description"]');
    const topicHint = metaEl ? cleanText(metaEl.getAttribute("content"), 48) : "";
    return {
      domain,
      title,
      ...(topicHint ? { topic_hint: topicHint } : {}),
    };
  }

  function emitNow() {
    const pulse = readPublicSummary();
    if (!pulse) return;
    const key = `${pulse.domain}|${pulse.title}`;
    if (key === lastKey) return;
    lastKey = key;
    try {
      chrome.runtime.sendMessage({ kind: "ambient_pulse", pulse }, () => {
        void chrome.runtime.lastError;
      });
    } catch {
      // Extension context may reload quietly; never interrupt host page.
    }
  }

  function scheduleEmit() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(emitNow, DEBOUNCE_MS);
  }

  scheduleEmit();
  window.addEventListener("popstate", scheduleEmit, { passive: true });
  document.addEventListener(
    "visibilitychange",
    () => {
      if (document.visibilityState === "visible") scheduleEmit();
    },
    { passive: true },
  );

  const titleEl = document.querySelector("title");
  if (titleEl && typeof MutationObserver !== "undefined") {
    const obs = new MutationObserver(scheduleEmit);
    obs.observe(titleEl, { childList: true, characterData: true, subtree: true });
  }
})();
