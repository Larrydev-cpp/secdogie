/**
 * Zero-dependency RFC 8032 Ed25519 + SHA-512 + did:key (base58btc) helper.
 *
 * Works identically across:
 *   - Cloudflare Workers (fast-path native crypto.subtle Ed25519 where available)
 *   - Node.js 20+
 *   - Modern Chromium / Firefox / Safari 17+
 *   - Older iOS Safari WebKit / offline / insecure HTTP contexts (pure-JS BigInt fallback!)
 *
 * Wire-compatible with identity/secdogie_identity/did.py & PyNaCl (libsodium).
 */

const B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
const B58_MAP = new Map(Array.from(B58_ALPHABET, (c, i) => [c, i]));
const DID_PREFIX = "did:key:z";

export function base58Encode(bytes) {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let n = 0n;
  for (let i = 0; i < arr.length; i++) n = (n << 8n) | BigInt(arr[i]);
  let out = "";
  while (n > 0n) {
    const rem = Number(n % 58n);
    n /= 58n;
    out = B58_ALPHABET[rem] + out;
  }
  let pad = 0;
  while (pad < arr.length && arr[pad] === 0) pad++;
  return "1".repeat(pad) + out;
}

export function base58Decode(str) {
  if (typeof str !== "string" || !str.length) throw new Error("empty base58 string");
  let n = 0n;
  for (let i = 0; i < str.length; i++) {
    const v = B58_MAP.get(str[i]);
    if (v === undefined) throw new Error(`invalid base58 character: ${str[i]}`);
    n = n * 58n + BigInt(v);
  }
  const body = [];
  while (n > 0n) {
    body.push(Number(n & 0xffn));
    n >>= 8n;
  }
  body.reverse();
  let pad = 0;
  while (pad < str.length && str[pad] === "1") pad++;
  const out = new Uint8Array(pad + body.length);
  out.set(body, pad);
  return out;
}

export function didKeyFromPubkey(pubkey32) {
  const pk = pubkey32 instanceof Uint8Array ? pubkey32 : new Uint8Array(pubkey32);
  if (pk.length !== 32) throw new Error(`Ed25519 pubkey must be 32 bytes, got ${pk.length}`);
  const prefixed = new Uint8Array(34);
  prefixed[0] = 0xed;
  prefixed[1] = 0x01;
  prefixed.set(pk, 2);
  return DID_PREFIX + base58Encode(prefixed);
}

export function pubkeyFromDid(did) {
  if (typeof did !== "string" || !did.startsWith(DID_PREFIX)) {
    throw new Error("not an Ed25519 did:key:z DID");
  }
  const raw = base58Decode(did.slice(DID_PREFIX.length));
  if (raw.length !== 34 || raw[0] !== 0xed || raw[1] !== 0x01) {
    throw new Error("invalid Ed25519 multicodec prefix or length");
  }
  return raw.slice(2);
}

export function bytesToBase64(bytes) {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let s = "";
  for (let i = 0; i < arr.length; i++) s += String.fromCharCode(arr[i]);
  return btoa(s);
}

export function base64ToBytes(b64) {
  const norm = String(b64 || "").replace(/-/g, "+").replace(/_/g, "/");
  const pad = norm.length % 4 === 0 ? "" : "=".repeat(4 - (norm.length % 4));
  const bin = atob(norm + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function hexToBytes(hex) {
  const s = String(hex || "").trim();
  if (s.length % 2 !== 0 || !/^[0-9a-fA-F]*$/.test(s)) throw new Error("invalid hex");
  const out = new Uint8Array(s.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(s.slice(i * 2, i * 2 + 2), 16);
  return out;
}

export function bytesToHex(bytes) {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

// ---------------------------------------------------------------------------
// Pure-JS FIPS 180-4 SHA-512 (fallback when crypto.subtle is unavailable)
// ---------------------------------------------------------------------------

const MASK64 = (1n << 64n) - 1n;
const SHA512_IV = [
  0x6a09e667f3bcc908n, 0xbb67ae8584caa73bn, 0x3c6ef372fe94f82bn, 0xa54ff53a5f1d36f1n,
  0x510e527fade682d1n, 0x9b05688c2b3e6c1fn, 0x1f83d9abfb41bd6bn, 0x5be0cd19137e2179n,
];
const SHA512_K = [
  0x428a2f98d728ae22n, 0x7137449123ef65cdn, 0xb5c0fbcfec4d3b2fn, 0xe9b5dba58189dbbcn,
  0x3956c25bf348b538n, 0x59f111f1b605d019n, 0x923f82a4af194f9bn, 0xab1c5ed5da6d8118n,
  0xd807aa98a3030242n, 0x12835b0145706fben, 0x243185be4ee4b28cn, 0x550c7dc3d5ffb4e2n,
  0x72be5d74f27b896fn, 0x80deb1fe3b1696b1n, 0x9bdc06a725c71235n, 0xc19bf174cf692694n,
  0xe49b69c19ef14ad2n, 0xefbe4786384f25e3n, 0x0fc19dc68b8cd5b5n, 0x240ca1cc77ac9c65n,
  0x2de92c6f592b0275n, 0x4a7484aa6ea6e483n, 0x5cb0a9dcbd41fbd4n, 0x76f988da831153b5n,
  0x983e5152ee66dfabn, 0xa831c66d2db43210n, 0xb00327c898fb213fn, 0xbf597fc7beef0ee4n,
  0xc6e00bf33da88fc2n, 0xd5a79147930aa725n, 0x06ca6351e003826fn, 0x142929670a0e6e70n,
  0x27b70a8546d22ffcn, 0x2e1b21385c26c926n, 0x4d2c6dfc5ac42aedn, 0x53380d139d95b3dfn,
  0x650a73548baf63den, 0x766a0abb3c77b2a8n, 0x81c2c92e47edaee6n, 0x92722c851482353bn,
  0xa2bfe8a14cf10364n, 0xa81a664bbc423001n, 0xc24b8b70d0f89791n, 0xc76c51a30654be30n,
  0xd192e819d6ef5218n, 0xd69906245565a910n, 0xf40e35855771202an, 0x106aa07032bbd1b8n,
  0x19a4c116b8d2d0c8n, 0x1e376c085141ab53n, 0x2748774cdf8eeb99n, 0x34b0bcb5e19b48a8n,
  0x391c0cb3c5c95a63n, 0x4ed8aa4ae3418acbn, 0x5b9cca4f7763e373n, 0x682e6ff3d6b2b8a3n,
  0x748f82ee5defb2fcn, 0x78a5636f43172f60n, 0x84c87814a1f0ab72n, 0x8cc702081a6439ecn,
  0x90befffa23631e28n, 0xa4506cebde82bde9n, 0xbef9a3f7b2c67915n, 0xc67178f2e372532bn,
  0xca273eceea26619cn, 0xd186b8c721c0c207n, 0xeada7dd6cde0eb1en, 0xf57d4f7fee6ed178n,
  0x06f067aa72176fban, 0x0a637dc5a2c898a6n, 0x113f9804bef90daen, 0x1b710b35131c471bn,
  0x28db77f523047d84n, 0x32caab7b40c72493n, 0x3c9ebe0a15c9bebcn, 0x431d67c49c100d4cn,
  0x4cc5d4becb3e42b6n, 0x597f299cfc657e2an, 0x5fcb6fab3ad6faecn, 0x6c44198c4a475817n,
];

function rotr64(x, n) {
  return ((x >> n) | (x << (64n - n))) & MASK64;
}

export function sha512Sync(msg) {
  const data = msg instanceof Uint8Array ? msg : new Uint8Array(msg);
  const bitLen = BigInt(data.length) * 8n;
  const padLen = (128 - ((data.length + 17) % 128)) % 128;
  const padded = new Uint8Array(data.length + 1 + padLen + 16);
  padded.set(data, 0);
  padded[data.length] = 0x80;
  for (let i = 0; i < 16; i++) {
    padded[padded.length - 1 - i] = Number((bitLen >> BigInt(i * 8)) & 0xffn);
  }
  const H = SHA512_IV.slice();
  const W = new Array(80);
  for (let off = 0; off < padded.length; off += 128) {
    for (let i = 0; i < 16; i++) {
      let w = 0n;
      for (let b = 0; b < 8; b++) w = (w << 8n) | BigInt(padded[off + i * 8 + b]);
      W[i] = w;
    }
    for (let i = 16; i < 80; i++) {
      const s0 = rotr64(W[i - 15], 1n) ^ rotr64(W[i - 15], 8n) ^ (W[i - 15] >> 7n);
      const s1 = rotr64(W[i - 2], 19n) ^ rotr64(W[i - 2], 61n) ^ (W[i - 2] >> 6n);
      W[i] = (W[i - 16] + s0 + W[i - 7] + s1) & MASK64;
    }
    let [a, b, c, d, e, f, g, h] = H;
    for (let i = 0; i < 80; i++) {
      const S1 = rotr64(e, 14n) ^ rotr64(e, 18n) ^ rotr64(e, 41n);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + SHA512_K[i] + W[i]) & MASK64;
      const S0 = rotr64(a, 28n) ^ rotr64(a, 34n) ^ rotr64(a, 39n);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) & MASK64;
      h = g;
      g = f;
      f = e;
      e = (d + temp1) & MASK64;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) & MASK64;
    }
    H[0] = (H[0] + a) & MASK64;
    H[1] = (H[1] + b) & MASK64;
    H[2] = (H[2] + c) & MASK64;
    H[3] = (H[3] + d) & MASK64;
    H[4] = (H[4] + e) & MASK64;
    H[5] = (H[5] + f) & MASK64;
    H[6] = (H[6] + g) & MASK64;
    H[7] = (H[7] + h) & MASK64;
  }
  const out = new Uint8Array(64);
  for (let i = 0; i < 8; i++) {
    for (let b = 0; b < 8; b++) {
      out[i * 8 + (7 - b)] = Number((H[i] >> BigInt(b * 8)) & 0xffn);
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Pure-JS RFC 8032 Ed25519 Twisted Edwards Curve Arithmetic (Extended Coords)
// ---------------------------------------------------------------------------

const P = (1n << 255n) - 19n;
const L = (1n << 252n) + 27742317777372353535851937790883648493n;
const D = 37095705934669439343138083508754565189542113879843219016388785533085940283555n;
const SQRT_M1 = 19681161376707505956807079304988542015446066515923890162744021073123829784752n;
const GX = 15112221349535400772501151409588531511454012693041857206046113283949847762202n;
const GY = 46316835694926478169428394003475163141307993866256225615783033603165251855960n;

function mod(a, m = P) {
  const r = a % m;
  return r >= 0n ? r : r + m;
}

function modPow(base, exp, m = P) {
  let res = 1n;
  let b = mod(base, m);
  let e = exp;
  while (e > 0n) {
    if (e & 1n) res = (res * b) % m;
    b = (b * b) % m;
    e >>= 1n;
  }
  return res;
}

function modInv(a, m = P) {
  return modPow(a, m - 2n, m);
}

function bytesToBigIntLE(bytes) {
  let n = 0n;
  for (let i = bytes.length - 1; i >= 0; i--) n = (n << 8n) | BigInt(bytes[i]);
  return n;
}

function bigIntToBytesLE(n, len = 32) {
  const out = new Uint8Array(len);
  let v = n;
  for (let i = 0; i < len; i++) {
    out[i] = Number(v & 0xffn);
    v >>= 8n;
  }
  return out;
}

const ZERO_PT = [0n, 1n, 1n, 0n];
const BASE_PT = [GX, GY, 1n, mod(GX * GY)];

function pointAdd(p1, p2) {
  const [x1, y1, z1, t1] = p1;
  const [x2, y2, z2, t2] = p2;
  const A = mod((y1 - x1) * (y2 - x2));
  const B = mod((y1 + x1) * (y2 + x2));
  const C = mod(t1 * 2n * D * t2);
  const DD = mod(z1 * 2n * z2);
  const E = mod(B - A);
  const F = mod(DD - C);
  const G = mod(DD + C);
  const H = mod(B + A);
  return [mod(E * F), mod(G * H), mod(F * G), mod(E * H)];
}

function scalarMult(pt, scalar) {
  let res = ZERO_PT;
  let addend = pt;
  let k = scalar;
  while (k > 0n) {
    if (k & 1n) res = pointAdd(res, addend);
    addend = pointAdd(addend, addend);
    k >>= 1n;
  }
  return res;
}

function encodePoint(pt) {
  const [x, y, z] = pt;
  const zi = modInv(z);
  const ax = mod(x * zi);
  const ay = mod(y * zi);
  const enc = bigIntToBytesLE(ay, 32);
  if (ax & 1n) enc[31] |= 0x80;
  return enc;
}

function decodePoint(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.length !== 32) return null;
  const sign = (bytes[31] >> 7) & 1;
  const copy = bytes.slice();
  copy[31] &= 0x7f;
  const y = bytesToBigIntLE(copy);
  if (y >= P) return null;
  const y2 = mod(y * y);
  const u = mod(y2 - 1n);
  const v = mod(D * y2 + 1n);
  const v3 = mod(v * v * v);
  const v7 = mod(v3 * v3 * v);
  let x = mod(u * v3 * modPow(mod(u * v7), (P - 5n) / 8n));
  const vx2 = mod(v * x * x);
  if (vx2 === mod(-u)) {
    x = mod(x * SQRT_M1);
  } else if (vx2 !== u) {
    return null;
  }
  if (x === 0n && sign === 1) return null;
  if (Number(x & 1n) !== sign) x = mod(-x);
  return [x, y, 1n, mod(x * y)];
}

function clampSecret(h) {
  const s = h.slice(0, 32);
  s[0] &= 248;
  s[31] &= 127;
  s[31] |= 64;
  return bytesToBigIntLE(s);
}

function concatBytes(...parts) {
  let total = 0;
  for (const p of parts) total += p.length;
  const out = new Uint8Array(total);
  let off = 0;
  for (const p of parts) {
    out.set(p, off);
    off += p.length;
  }
  return out;
}

export function getPublicKeySync(seed32) {
  const seed = seed32 instanceof Uint8Array ? seed32 : new Uint8Array(seed32);
  if (seed.length !== 32) throw new Error("Ed25519 seed must be 32 bytes");
  const h = sha512Sync(seed);
  const a = clampSecret(h);
  return encodePoint(scalarMult(BASE_PT, a));
}

export function signEd25519Sync(message, seed32) {
  const msg = typeof message === "string" ? new TextEncoder().encode(message) : new Uint8Array(message);
  const seed = seed32 instanceof Uint8Array ? seed32 : new Uint8Array(seed32);
  if (seed.length !== 32) throw new Error("Ed25519 seed must be 32 bytes");
  const h = sha512Sync(seed);
  const a = clampSecret(h);
  const prefix = h.slice(32, 64);
  const pub = encodePoint(scalarMult(BASE_PT, a));
  const r = mod(bytesToBigIntLE(sha512Sync(concatBytes(prefix, msg))), L);
  const R = encodePoint(scalarMult(BASE_PT, r));
  const k = mod(bytesToBigIntLE(sha512Sync(concatBytes(R, pub, msg))), L);
  const S = mod(r + k * a, L);
  return concatBytes(R, bigIntToBytesLE(S, 32));
}

export function verifyEd25519Sync(signature64, message, pubkey32) {
  try {
    const sig = signature64 instanceof Uint8Array ? signature64 : new Uint8Array(signature64);
    const pk = pubkey32 instanceof Uint8Array ? pubkey32 : new Uint8Array(pubkey32);
    const msg = typeof message === "string" ? new TextEncoder().encode(message) : new Uint8Array(message);
    if (sig.length !== 64 || pk.length !== 32) return false;
    const RBytes = sig.slice(0, 32);
    const S = bytesToBigIntLE(sig.slice(32, 64));
    if (S >= L) return false;
    const A = decodePoint(pk);
    const R = decodePoint(RBytes);
    if (!A || !R) return false;
    const k = mod(bytesToBigIntLE(sha512Sync(concatBytes(RBytes, pk, msg))), L);
    const lhs = encodePoint(scalarMult(BASE_PT, S));
    const rhs = encodePoint(pointAdd(R, scalarMult(A, k)));
    let diff = 0;
    for (let i = 0; i < 32; i++) diff |= lhs[i] ^ rhs[i];
    return diff === 0;
  } catch {
    return false;
  }
}

export async function verifyEd25519(signature64, message, pubkey32) {
  const sig = signature64 instanceof Uint8Array ? signature64 : new Uint8Array(signature64);
  const pk = pubkey32 instanceof Uint8Array ? pubkey32 : new Uint8Array(pubkey32);
  const msg = typeof message === "string" ? new TextEncoder().encode(message) : new Uint8Array(message);
  if (sig.length !== 64 || pk.length !== 32) return false;
  if (typeof crypto !== "undefined" && crypto.subtle) {
    try {
      const key = await crypto.subtle.importKey("raw", pk, { name: "Ed25519" }, false, ["verify"]);
      return await crypto.subtle.verify("Ed25519", key, sig, msg);
    } catch {
      // Fall through to pure-JS RFC 8032 verifier (older Safari / runtimes without WebCrypto Ed25519)
    }
  }
  return verifyEd25519Sync(sig, msg, pk);
}

export async function signEd25519(message, seed32) {
  // PKCS#8 v1 wrapper for a raw 32-byte Ed25519 seed (RFC 8410)
  const msg = typeof message === "string" ? new TextEncoder().encode(message) : new Uint8Array(message);
  const seed = seed32 instanceof Uint8Array ? seed32 : new Uint8Array(seed32);
  if (seed.length !== 32) throw new Error("Ed25519 seed must be 32 bytes");
  if (typeof crypto !== "undefined" && crypto.subtle) {
    try {
      const pkcs8Prefix = new Uint8Array([
        0x30, 0x2e, 0x02, 0x01, 0x00, 0x30, 0x05, 0x06,
        0x03, 0x2b, 0x65, 0x70, 0x04, 0x22, 0x04, 0x20,
      ]);
      const pkcs8 = concatBytes(pkcs8Prefix, seed);
      const key = await crypto.subtle.importKey("pkcs8", pkcs8, { name: "Ed25519" }, false, ["sign"]);
      return new Uint8Array(await crypto.subtle.sign("Ed25519", key, msg));
    } catch {
      // Fall through to pure-JS RFC 8032 signer (iOS Safari fallback!)
    }
  }
  return signEd25519Sync(msg, seed);
}

export function generateEd25519Identity(existingSeedB64 = "") {
  const seed = existingSeedB64
    ? base64ToBytes(existingSeedB64)
    : crypto.getRandomValues(new Uint8Array(32));
  if (seed.length !== 32) throw new Error("Ed25519 seed must be 32 bytes");
  const publicKey = getPublicKeySync(seed);
  return {
    seed,
    seedB64: bytesToBase64(seed),
    publicKey,
    publicKeyB64: bytesToBase64(publicKey),
    did: didKeyFromPubkey(publicKey),
  };
}
