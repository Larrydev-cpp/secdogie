// Pairing one of your own devices into your mesh: the browser's side.
//
// This mirrors transport/secdogie_transport/pairing.py statement for
// statement, and fixtures/vectors/pairing.json locks the two together byte
// for byte:
//
//   invite     a short-lived signed link from a device already in the mesh
//   bind       each side signs the DTLS fingerprints it sees, so someone in
//              the middle of the signaling is caught
//   check code six digits both screens show; the person compares them
//   admission  the inviter signs "this DID is a device of this mesh"
//
// Pure functions over WebCrypto (Ed25519, SHA-256): no DOM, no network, no
// storage. Every field is a string or an integer, never a float, so the
// canonical JSON is the same bytes as Python's.

export const INVITE_TYPE = 'secdogie/device-invite/v1';
export const BIND_TYPE = 'secdogie/carrier-bind/v1';
export const SAS_TYPE = 'secdogie/pair-sas/v1';
export const ADMISSION_TYPE = 'secdogie/device-admission/v1';
export const INVITER = 'inviter';
export const DEVICE = 'device';
export const DEFAULT_TTL = 600;
export const MAX_TTL = 3600;
export const MAX_SKEW = 120;
export const MAX_NAME = 40;
export const ROLES = Object.freeze(['forward', 'serve', 'model', 'relay', 'ingest']);

const ROOM = /^[A-Za-z0-9_-]{1,64}$/;
const HEX32 = /^[0-9a-f]{32}$/;
const FP = /^[0-9a-f]{64}$/;
const SIGNAL = /^wss?:\/\/[A-Za-z0-9.\-[\]:]+(\/[A-Za-z0-9._~/-]*)?$/;
const getSubtle = () => (globalThis.isSecureContext === false ? null : globalThis.crypto?.subtle ?? null);
const utf8 = new TextEncoder();

// ---- pure-JS SHA-256, SHA-512 & RFC 8032 Ed25519 (for LAN http:// where crypto.subtle is locked) ----

const SHA256_K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

export function sha256Pure(input) {
  const msg = input instanceof Uint8Array ? input : new Uint8Array(input);
  const bitLen = BigInt(msg.length) * 8n;
  const padLen = ((msg.length + 9 + 63) >> 6) << 6;
  const buf = new Uint8Array(padLen);
  buf.set(msg);
  buf[msg.length] = 0x80;
  const view = new DataView(buf.buffer);
  view.setUint32(padLen - 8, Number((bitLen >> 32n) & 0xffffffffn), false);
  view.setUint32(padLen - 4, Number(bitLen & 0xffffffffn), false);

  let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
  let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
  const w = new Uint32Array(64);
  const rotr = (x, n) => (x >>> n) | (x << (32 - n));

  for (let off = 0; off < padLen; off += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4, false);
    for (let i = 16; i < 64; i++) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let i = 0; i < 64; i++) {
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const t1 = (h + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const t2 = (S0 + maj) >>> 0;
      h = g; g = f; f = e; e = (d + t1) >>> 0;
      d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
  }
  const out = new Uint8Array(32);
  const ov = new DataView(out.buffer);
  [h0, h1, h2, h3, h4, h5, h6, h7].forEach((v, i) => ov.setUint32(i * 4, v, false));
  return out;
}

const M64 = 0xffffffffffffffffn;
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

export function sha512Pure(input) {
  const msg = input instanceof Uint8Array ? input : new Uint8Array(input);
  const bitLen = BigInt(msg.length) * 8n;
  const padLen = ((msg.length + 17 + 127) >> 7) << 7;
  const buf = new Uint8Array(padLen);
  buf.set(msg);
  buf[msg.length] = 0x80;
  const view = new DataView(buf.buffer);
  view.setBigUint64(padLen - 16, bitLen >> 64n, false);
  view.setBigUint64(padLen - 8, bitLen & M64, false);

  let h0 = 0x6a09e667f3bcc908n, h1 = 0xbb67ae8584caa73bn, h2 = 0x3c6ef372fe94f82bn, h3 = 0xa54ff53a5f1d36f1n;
  let h4 = 0x510e527fade682d1n, h5 = 0x9b05688c2b3e6c1fn, h6 = 0x1f83d9abfb41bd6bn, h7 = 0x5be0cd19137e2179n;
  const w = new Array(80);
  const rotr = (x, n) => ((x >> n) | (x << (64n - n))) & M64;

  for (let off = 0; off < padLen; off += 128) {
    for (let i = 0; i < 16; i++) w[i] = view.getBigUint64(off + i * 8, false);
    for (let i = 16; i < 80; i++) {
      const s0 = rotr(w[i - 15], 1n) ^ rotr(w[i - 15], 8n) ^ (w[i - 15] >> 7n);
      const s1 = rotr(w[i - 2], 19n) ^ rotr(w[i - 2], 61n) ^ (w[i - 2] >> 6n);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) & M64;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let i = 0; i < 80; i++) {
      const S1 = rotr(e, 14n) ^ rotr(e, 18n) ^ rotr(e, 41n);
      const ch = (e & f) ^ ((~e & M64) & g);
      const t1 = (h + S1 + ch + SHA512_K[i] + w[i]) & M64;
      const S0 = rotr(a, 28n) ^ rotr(a, 34n) ^ rotr(a, 39n);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const t2 = (S0 + maj) & M64;
      h = g; g = f; f = e; e = (d + t1) & M64;
      d = c; c = b; b = a; a = (t1 + t2) & M64;
    }
    h0 = (h0 + a) & M64; h1 = (h1 + b) & M64; h2 = (h2 + c) & M64; h3 = (h3 + d) & M64;
    h4 = (h4 + e) & M64; h5 = (h5 + f) & M64; h6 = (h6 + g) & M64; h7 = (h7 + h) & M64;
  }
  const out = new Uint8Array(64);
  const ov = new DataView(out.buffer);
  [h0, h1, h2, h3, h4, h5, h6, h7].forEach((v, i) => ov.setBigUint64(i * 8, v, false));
  return out;
}

// RFC 8032 Ed25519 over twisted Edwards curve -x^2 + y^2 = 1 + d*x^2*y^2 (mod 2^255 - 19).
const ED_P = (1n << 255n) - 19n;
const ED_L = (1n << 252n) + 27742317777372353535851937790883648493n;
const ED_D = 37095705934669439343138083508754565189542113879843219016388785533085940283555n;
const ED_2D = (ED_D * 2n) % ED_P;
const ED_SQRT_M1 = 19681161376707505956807079304988542015446066515923890162744021073123829784752n;
const ED_BX = 15112221349535400772501151409588531511454012693041857206046113283949847762202n;
const ED_BY = 46316835694926478169428394003475163141307993866256225615783033603165251855960n;
const ED_B = [ED_BX, ED_BY, 1n, (ED_BX * ED_BY) % ED_P];
const ED_ZERO = [0n, 1n, 1n, 0n];

const modP = (a) => { const r = a % ED_P; return r >= 0n ? r : r + ED_P; };
const modPow = (base, exp, mod) => {
  let res = 1n, b = ((base % mod) + mod) % mod, e = exp;
  while (e > 0n) {
    if (e & 1n) res = (res * b) % mod;
    b = (b * b) % mod;
    e >>= 1n;
  }
  return res;
};
const bytesToLE = (bytes) => {
  let n = 0n;
  for (let i = bytes.length - 1; i >= 0; i--) n = (n << 8n) | BigInt(bytes[i]);
  return n;
};
const leToBytes = (num, len = 32) => {
  const out = new Uint8Array(len);
  let n = num;
  for (let i = 0; i < len; i++) { out[i] = Number(n & 0xffn); n >>= 8n; }
  return out;
};
const concatBytes = (...arrs) => {
  const out = new Uint8Array(arrs.reduce((s, a) => s + a.length, 0));
  let o = 0;
  for (const a of arrs) { out.set(a, o); o += a.length; }
  return out;
};

function edAdd(P1, P2) {
  const [X1, Y1, Z1, T1] = P1;
  const [X2, Y2, Z2, T2] = P2;
  const A = modP((Y1 - X1) * (Y2 - X2));
  const B = modP((Y1 + X1) * (Y2 + X2));
  const C = modP(T1 * ED_2D * T2);
  const D = modP(Z1 * 2n * Z2);
  const E = modP(B - A);
  const F = modP(D - C);
  const G = modP(D + C);
  const H = modP(B + A);
  return [modP(E * F), modP(G * H), modP(F * G), modP(E * H)];
}

function edMul(P, scalar) {
  let Q = ED_ZERO, R = P, k = scalar;
  while (k > 0n) {
    if (k & 1n) Q = edAdd(Q, R);
    R = edAdd(R, R);
    k >>= 1n;
  }
  return Q;
}

function edEncode(P) {
  const zi = modPow(P[2], ED_P - 2n, ED_P);
  const x = modP(P[0] * zi);
  const y = modP(P[1] * zi);
  const out = leToBytes(y, 32);
  if (x & 1n) out[31] |= 0x80;
  return out;
}

function edDecode(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.length !== 32) return null;
  const copy = new Uint8Array(bytes);
  const xSign = (copy[31] & 0x80) !== 0 ? 1n : 0n;
  copy[31] &= 0x7f;
  const y = bytesToLE(copy);
  if (y >= ED_P) return null;
  const y2 = modP(y * y);
  const u = modP(y2 - 1n);
  const v = modP(ED_D * y2 + 1n);
  const v3 = modP(v * v * v);
  const v7 = modP(v3 * v3 * v);
  let x = modP(u * v3 * modPow(modP(u * v7), (ED_P - 5n) >> 3n, ED_P));
  const vx2 = modP(v * x * x);
  if (vx2 !== u) {
    if (vx2 === modP(-u)) x = modP(x * ED_SQRT_M1);
    else return null;
  }
  if (x === 0n && xSign === 1n) return null;
  if ((x & 1n) !== xSign) x = ED_P - x;
  return [x, y, 1n, modP(x * y)];
}

function edClamp(h32) {
  const a = new Uint8Array(h32);
  a[0] &= 248;
  a[31] = (a[31] & 63) | 64;
  return bytesToLE(a);
}

export function ed25519PublicKey(seed) {
  if (!(seed instanceof Uint8Array) || seed.length !== 32) throw new TypeError('Ed25519 seed must be 32 bytes');
  const h = sha512Pure(seed);
  return edEncode(edMul(ED_B, edClamp(h.subarray(0, 32))));
}

export function ed25519Sign(seed, pub, message) {
  const msg = message instanceof Uint8Array ? message : new Uint8Array(message);
  const h = sha512Pure(seed);
  const s = edClamp(h.subarray(0, 32));
  const prefix = h.subarray(32, 64);
  const r = bytesToLE(sha512Pure(concatBytes(prefix, msg))) % ED_L;
  const R = edEncode(edMul(ED_B, r));
  const k = bytesToLE(sha512Pure(concatBytes(R, pub, msg))) % ED_L;
  const S = (r + k * s) % ED_L;
  return concatBytes(R, leToBytes(S, 32));
}

export function ed25519Verify(pub, sig, message) {
  if (!(pub instanceof Uint8Array) || pub.length !== 32) return false;
  if (!(sig instanceof Uint8Array) || sig.length !== 64) return false;
  const A = edDecode(pub);
  const R = edDecode(sig.subarray(0, 32));
  if (!A || !R) return false;
  const S = bytesToLE(sig.subarray(32, 64));
  if (S >= ED_L) return false;
  const msg = message instanceof Uint8Array ? message : new Uint8Array(message);
  const k = bytesToLE(sha512Pure(concatBytes(sig.subarray(0, 32), pub, msg))) % ED_L;
  const lhs = edMul(ED_B, S);
  const rhs = edAdd(R, edMul(A, k));
  return modP(lhs[0] * rhs[2]) === modP(rhs[0] * lhs[2]) &&
         modP(lhs[1] * rhs[2]) === modP(rhs[1] * lhs[2]);
}

// ---- canonical JSON: json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) ----

function isWellFormedString(s) {
  if (typeof s.isWellFormed === 'function') return s.isWellFormed();
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c >= 0xd800 && c <= 0xdbff) {
      const next = s.charCodeAt(++i);
      if (!(next >= 0xdc00 && next <= 0xdfff)) return false;
    } else if (c >= 0xdc00 && c <= 0xdfff) {
      return false;
    }
  }
  return true;
}

function byCodePoint(a, b) {
  const x = Array.from(a);
  const y = Array.from(b);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i].codePointAt(0) - y[i].codePointAt(0);
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

/** The canonical JSON text of `value`. Refuses what Python would print differently. */
export function canonical(value) {
  if (value === null || typeof value === 'boolean') return JSON.stringify(value);
  if (typeof value === 'string') {
    if (!isWellFormedString(value)) throw new TypeError('a string with a lone surrogate has no canonical form');
    return JSON.stringify(value);
  }
  if (typeof value === 'number') {
    if (!Number.isSafeInteger(value)) throw new TypeError('only safe integers have a canonical form here');
    return String(value);
  }
  if (typeof value === 'bigint') return value.toString(); // a frame counter is a time_ns() value
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype) {
    const keys = Object.keys(value).sort(byCodePoint);
    return `{${keys.map((k) => `${canonical(k)}:${canonical(value[k])}`).join(',')}}`;
  }
  throw new TypeError('not a JSON value');
}

// ---- bytes ----

const hex = (bytes) => Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
const unhex = (text) => Uint8Array.from(text.match(/../g) ?? [], (h) => parseInt(h, 16));
const b64 = (bytes) => {
  let text = '';
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
};
const unb64 = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

async function sha256(bytes) {
  const subtle = getSubtle();
  if (subtle) {
    try {
      return new Uint8Array(await subtle.digest('SHA-256', bytes));
    } catch {
      // Fall back to pure-JS SHA-256 when WebCrypto is unavailable or restricted.
    }
  }
  return sha256Pure(bytes);
}

/** Lower-case hex SHA-256 of `bytes` (or of a string's UTF-8). */
export async function sha256Hex(data) {
  return hex(await sha256(typeof data === 'string' ? utf8.encode(data) : data));
}

export const bytesToBase64 = (bytes) => b64(bytes);
export const base64ToBytes = (text) => unb64(text);

const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';

function base58(bytes) {
  let n = 0n;
  for (const b of bytes) n = (n << 8n) | BigInt(b);
  let out = '';
  while (n > 0n) {
    out = B58[Number(n % 58n)] + out;
    n /= 58n;
  }
  for (const b of bytes) {
    if (b !== 0) break;
    out = '1' + out;
  }
  return out;
}

function unbase58(text) {
  let n = 0n;
  for (const c of text) {
    const i = B58.indexOf(c);
    if (i < 0) throw new TypeError('not base58');
    n = n * 58n + BigInt(i);
  }
  const out = [];
  while (n > 0n) {
    out.unshift(Number(n & 0xffn));
    n >>= 8n;
  }
  for (const c of text) {
    if (c !== '1') break;
    out.unshift(0);
  }
  return Uint8Array.from(out);
}

// ---- identities: did:key over Ed25519 ----

/** did:key for a raw 32-byte Ed25519 public key (multicodec 0xed01, base58btc). */
export function didFromPublicKey(raw) {
  return `did:key:z${base58(Uint8Array.from([0xed, 0x01, ...raw]))}`;
}

export function publicKeyFromDid(did) {
  if (typeof did !== 'string' || !did.startsWith('did:key:z')) throw new TypeError('not a did:key');
  const bytes = unbase58(did.slice('did:key:z'.length));
  if (bytes.length !== 34 || bytes[0] !== 0xed || bytes[1] !== 0x01) throw new TypeError('not an Ed25519 did:key');
  return bytes.slice(2);
}

/** An identity from a WebCrypto CryptoKeyPair or pure-JS Ed25519 key pair: `{did, sign(bytes)}`. */
export async function identityFromKeyPair(pair) {
  if (pair?.kind === 'ed25519-raw' && pair.privateKey instanceof Uint8Array && pair.publicKey instanceof Uint8Array) {
    const seed = new Uint8Array(pair.privateKey);
    const pub = new Uint8Array(pair.publicKey);
    return {
      did: didFromPublicKey(pub),
      keyPair: pair,
      sign: async (bytes) => ed25519Sign(seed, pub, bytes),
    };
  }
  const subtle = getSubtle();
  if (!subtle) throw new Error('Stored WebCrypto key requires a secure context; regenerate device key on HTTP LAN.');
  const raw = new Uint8Array(await subtle.exportKey('raw', pair.publicKey));
  return {
    did: didFromPublicKey(raw),
    keyPair: pair, // kept so a page can store it (IndexedDB clones CryptoKeys without exporting them)
    sign: async (bytes) => new Uint8Array(await subtle.sign('Ed25519', pair.privateKey, bytes)),
  };
}

/** A fresh device identity. Uses non-extractable WebCrypto on HTTPS/localhost, and pure-JS Ed25519 on LAN http://. */
export async function generateIdentity({ pureJs = false } = {}) {
  const subtle = pureJs ? null : getSubtle();
  if (subtle) {
    try {
      return await identityFromKeyPair(await subtle.generateKey('Ed25519', false, ['sign', 'verify']));
    } catch {
      // Browser without WebCrypto Ed25519 support -> fall through to pure-JS RFC 8032 Ed25519.
    }
  }
  const seed = globalThis.crypto.getRandomValues(new Uint8Array(32));
  const pub = ed25519PublicKey(seed);
  return identityFromKeyPair({ kind: 'ed25519-raw', privateKey: seed, publicKey: pub });
}

const PKCS8_ED25519 = unhex('302e020100300506032b657004220420');

/** An identity from a 32-byte seed. For tests and the golden vectors only. */
export async function identityFromSeed(seedHex, { pureJs = false } = {}) {
  const seed = unhex(seedHex);
  const subtle = pureJs ? null : getSubtle();
  if (subtle) {
    try {
      const pkcs8 = Uint8Array.from([...PKCS8_ED25519, ...seed]);
      const priv = await subtle.importKey('pkcs8', pkcs8, 'Ed25519', true, ['sign']);
      const jwk = await subtle.exportKey('jwk', priv);
      const raw = unb64(jwk.x.replace(/-/g, '+').replace(/_/g, '/'));
      return {
        did: didFromPublicKey(raw),
        sign: async (bytes) => new Uint8Array(await subtle.sign('Ed25519', priv, bytes)),
      };
    } catch {
      // Fall back to pure-JS Ed25519 when WebCrypto Ed25519 is unavailable.
    }
  }
  const pub = ed25519PublicKey(seed);
  return {
    did: didFromPublicKey(pub),
    sign: async (bytes) => ed25519Sign(seed, pub, bytes),
  };
}

/** `payload` plus `signer` and `sig`: a detached Ed25519 signature over its canonical JSON. */
export async function signPayload(identity, payload) {
  if ('signer' in payload || 'sig' in payload) throw new TypeError('the payload already carries a signature');
  const sig = await identity.sign(utf8.encode(canonical(payload)));
  return { ...payload, signer: identity.did, sig: b64(sig) };
}

/** `{ok, signer}`: whether `obj` carries a valid signature by the key its `signer` names. */
export async function verifyPayload(obj, { pureJs = false } = {}) {
  try {
    const { signer, sig, ...payload } = obj;
    if (typeof signer !== 'string' || typeof sig !== 'string') return { ok: false, signer: null };
    const pub = publicKeyFromDid(signer);
    const sigBytes = unb64(sig);
    const msg = utf8.encode(canonical(payload));
    const subtle = pureJs ? null : getSubtle();
    if (subtle) {
      try {
        const key = await subtle.importKey('raw', pub, 'Ed25519', true, ['verify']);
        const ok = await subtle.verify('Ed25519', key, sigBytes, msg);
        return { ok, signer: ok ? signer : null };
      } catch {
        // Fall back to pure-JS Ed25519 verification on non-WebCrypto Ed25519 runtimes.
      }
    }
    const ok = ed25519Verify(pub, sigBytes, msg);
    return { ok, signer: ok ? signer : null };
  } catch {
    return { ok: false, signer: null };
  }
}

// ---- small checks shared by the statements ----

const isInt = (v) => Number.isSafeInteger(v);
const fail = (reason) => ({ ok: false, reason, value: null });
const pass = (value) => ({ ok: true, reason: null, value });
const nowSeconds = () => Math.floor(Date.now() / 1000);

/** A device name: printable characters only, trimmed, at most MAX_NAME of them. */
export function cleanName(name) {
  const text = String(name ?? '').replace(/[\p{C}\p{Zl}\p{Zp}]|(?! )\p{Zs}/gu, '').replace(/^ +| +$/g, '');
  return Array.from(text).slice(0, MAX_NAME).join('');
}

/** A DTLS fingerprint as 64 lower-case hex digits; '' unless it is a SHA-256 one. */
export function normalizeFingerprint(text) {
  if (typeof text !== 'string') return '';
  let t = text.trim().toLowerCase();
  if (t.startsWith('sha-256')) t = t.slice('sha-256'.length).trim();
  t = t.replaceAll(':', '');
  return FP.test(t) ? t : '';
}

/** The SHA-256 DTLS fingerprint an SDP carries (`a=fingerprint:sha-256 AB:CD:...`), normalized. */
export function fingerprintFromSdp(sdp) {
  const m = /^a=fingerprint:(sha-256 [0-9A-Fa-f:]+)\s*$/m.exec(sdp ?? '');
  return m ? normalizeFingerprint(m[1]) : '';
}

// ---- the invite ----

export async function createInvite(inviter, mesh, { room, signal, ttl = DEFAULT_TTL, now = nowSeconds() }) {
  if (typeof mesh !== 'string' || !mesh || Array.from(mesh).length > 64) throw new TypeError('an invite names its mesh');
  if (typeof room !== 'string' || !ROOM.test(room)) throw new TypeError('the room is 1-64 letters, digits, - or _');
  if (typeof signal !== 'string' || !SIGNAL.test(signal)) throw new TypeError('the signaling address is a ws:// or wss:// URL');
  if (!isInt(ttl) || ttl <= 0 || ttl > MAX_TTL) throw new TypeError(`an invite lives between 1 and ${MAX_TTL} seconds`);
  const body = { type: INVITE_TYPE, mesh, inviter: inviter.did, room, signal, expires_at: now + ttl };
  body.invite_id = hex(await sha256(utf8.encode(canonical(body)))).slice(0, 32);
  return signPayload(inviter, body);
}

/** The invite as it travels in a link: base64url of its canonical JSON. */
export function encodeInvite(signed) {
  return b64(utf8.encode(canonical(signed))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function decodeInvite(text) {
  try {
    const raw = unb64(String(text).replace(/-/g, '+').replace(/_/g, '/'));
    const obj = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(raw));
    return obj && typeof obj === 'object' && !Array.isArray(obj) ? obj : null;
  } catch {
    return null;
  }
}

export async function verifyInvite(obj, { now = nowSeconds() } = {}) {
  if (!obj || typeof obj !== 'object' || obj.type !== INVITE_TYPE) return fail('not an invite');
  const { ok, signer } = await verifyPayload(obj);
  if (!ok || obj.inviter !== signer) return fail("the signature is not the inviter's");
  const { mesh, room, signal, expires_at: exp } = obj;
  if (typeof mesh !== 'string' || !mesh || Array.from(mesh).length > 64) return fail('no mesh name');
  if (typeof room !== 'string' || !ROOM.test(room) || typeof signal !== 'string' || !SIGNAL.test(signal)) {
    return fail('bad room or signaling address');
  }
  if (!isInt(exp)) return fail('bad expiry');
  const body = { type: obj.type, mesh, inviter: obj.inviter, room, signal, expires_at: exp };
  if (obj.invite_id !== hex(await sha256(utf8.encode(canonical(body)))).slice(0, 32)) {
    return fail('the invite id does not match its content');
  }
  if (now >= exp) return fail('the invite has expired');
  return pass(obj);
}

// ---- the bind: this channel belongs to these two keys ----

export async function createBind(identity, { inviteId, role, nonce, localFp, remoteFp, name = '', now = nowSeconds() }) {
  const local = normalizeFingerprint(localFp);
  const remote = normalizeFingerprint(remoteFp);
  if (role !== INVITER && role !== DEVICE) throw new TypeError('role is inviter or device');
  if (!HEX32.test(inviteId ?? '') || !HEX32.test(nonce ?? '')) throw new TypeError('invite_id and nonce are 32 hex digits');
  if (!local || !remote) throw new TypeError('both fingerprints are SHA-256 fingerprints');
  return signPayload(identity, {
    type: BIND_TYPE, invite_id: inviteId, did: identity.did, role, nonce, local_fp: local, remote_fp: remote,
    name: cleanName(name), ts: now,
  });
}

export async function verifyBind(obj, { invite, expectRole, myLocalFp, myRemoteFp, now = nowSeconds() }) {
  if (!obj || typeof obj !== 'object' || obj.type !== BIND_TYPE) return fail('not a bind');
  const { ok, signer } = await verifyPayload(obj);
  if (!ok || obj.did !== signer) return fail("the signature is not the sender's");
  if (obj.invite_id !== invite.invite_id) return fail('the bind is for another invite');
  if (obj.role !== expectRole) return fail('the wrong side sent this bind');
  if (expectRole === INVITER && signer !== invite.inviter) return fail('the other side is not the inviter');
  if (expectRole === DEVICE && signer === invite.inviter) return fail('a device cannot pair with itself');
  if (typeof obj.nonce !== 'string' || !HEX32.test(obj.nonce) || !isInt(obj.ts)) return fail('bad nonce or time');
  if (obj.name !== cleanName(obj.name)) return fail('bad device name');
  const mine = normalizeFingerprint(myLocalFp);
  const theirs = normalizeFingerprint(myRemoteFp);
  if (!mine || !theirs) return fail('this side has no fingerprints yet');
  if (obj.local_fp !== theirs || obj.remote_fp !== mine) {
    return fail('the fingerprints do not match: someone is between the two devices');
  }
  if (Math.abs(now - obj.ts) > MAX_SKEW) return fail('the bind is too old or from the future');
  return pass(obj);
}

/** The six digits both screens show. */
export async function checkCode(inviteId, inviterBind, deviceBind) {
  const part = (b) => ({ did: b.did, nonce: b.nonce, local_fp: b.local_fp });
  const digest = await sha256(utf8.encode(canonical({
    type: SAS_TYPE, invite_id: inviteId, inviter: part(inviterBind), device: part(deviceBind),
  })));
  const n = ((digest[0] << 24) | (digest[1] << 16) | (digest[2] << 8) | digest[3]) >>> 0;
  return String(n % 1_000_000).padStart(6, '0');
}

// ---- the admission: this DID is a device of this mesh ----

export async function createAdmission(owner, mesh, deviceDid, { inviteId, name = '', roles = ['forward'], now = nowSeconds() }) {
  publicKeyFromDid(deviceDid);
  if (deviceDid === owner.did) throw new TypeError('a device does not admit itself');
  const sorted = [...new Set(roles)].sort();
  if (!sorted.length || sorted.some((r) => !ROLES.includes(r))) throw new TypeError(`roles are among ${ROLES.join(', ')}`);
  if (!HEX32.test(inviteId ?? '')) throw new TypeError('invite_id is 32 hex digits');
  return signPayload(owner, {
    type: ADMISSION_TYPE, mesh, device: deviceDid, name: cleanName(name), roles: sorted, invite_id: inviteId,
    admitted_at: now,
  });
}

/** `owners`: the DIDs that may admit devices to this mesh (an array or a Set). */
export async function verifyAdmission(obj, { owners, mesh = null, device = null }) {
  if (!obj || typeof obj !== 'object' || obj.type !== ADMISSION_TYPE) return fail('not an admission');
  if (owners == null) return fail('no owners configured');
  const { ok, signer } = await verifyPayload(obj);
  if (!ok) return fail('invalid or missing signature');
  if (!new Set(owners).has(signer)) return fail('not signed by an owner of this mesh');
  if (mesh !== null && obj.mesh !== mesh) return fail('the admission is for another mesh');
  if (typeof obj.device !== 'string' || obj.device === signer || (device !== null && obj.device !== device)) {
    return fail('the admission is for another device');
  }
  const roles = obj.roles;
  const sorted = Array.isArray(roles) ? [...new Set(roles)].sort() : [];
  if (!sorted.length || sorted.some((r) => !ROLES.includes(r)) || canonical(roles) !== canonical(sorted)) {
    return fail('bad roles');
  }
  if (!isInt(obj.admitted_at) || obj.name !== cleanName(obj.name)) return fail('bad admission');
  return pass(obj);
}

/** 32 random hex digits: a nonce, or the tail of a one-time room name. */
export function randomHex32() {
  return hex(globalThis.crypto.getRandomValues(new Uint8Array(16)));
}
