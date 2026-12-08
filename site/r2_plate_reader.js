/**
 * rufa v1.1 — Zero-Memory Cloudflare R2 SDMEM001 v4 Coordinate-Plate Range Reader
 * (``site/r2_plate_reader.js``).
 *
 * Designed for Cloudflare Workers' strict 128 MB RAM / short CPU budget:
 *   - Never downloads multi-gigabyte plate files into RAM.
 *   - Performs a tiny 172-byte R2 Range GET to parse the exact SDMEM001 v4 header
 *     and section directory matching ``citadel/secdogie_citadel/cortex/memory_layer.py``.
 *   - Fetches ONLY the targeted 1-2 compressed ~64 KB micro-frames using
 *     ``R2.get(key, { range: { offset, length } })`` with hard per-request memory
 *     caps (peak estimated RAM strictly < 20 MB).
 *   - Seamlessly falls back to local/OPFS/DO index shards when ``RUFA_PLATES_R2``
 *     is not bound.
 *
 * Strictly obeys R1–R7: zero pretrained weights, zero pixels, zero plaintext logging.
 */

export const SDMEM_V4_MAGIC = "SDMEM001";
export const SDMEM_V4_VERSION = 4;
export const SDMEM_V4_HEADER_BYTES = 44;
export const SDMEM_V4_DIR_BYTES = 128;
export const SDMEM_V4_TOTAL_HEADER_BYTES = 172;
export const SDMEM_V4_ROW_LOC_BYTES = 12;
export const SDMEM_V4_FRAME_ENTRY_BYTES = 24;

export const MAX_FRAMES_PER_QUERY = 2;
export const MAX_MICRO_FRAME_BYTES = 256 * 1024; // 256 KB hard cap per micro-frame
export const MAX_PEAK_MEMORY_BYTES = 20 * 1024 * 1024; // < 20 MB strict Worker RAM ceiling

export const CODEC_NAMES = {
  0: "raw",
  1: "zlib",
  2: "lzma",
  3: "zstd",
};

function readU64AsNumber(dv, offset) {
  const lo = dv.getUint32(offset, true);
  const hi = dv.getUint32(offset + 4, true);
  return hi * 4294967296 + lo;
}

/**
 * Parse the 172-byte SDMEM001 v4 header + directory buffer (exact parity with Python).
 */
export function parsePlateV4Header(buf) {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  if (bytes.byteLength < SDMEM_V4_TOTAL_HEADER_BYTES) {
    throw new Error(`Truncated SDMEM001 v4 header: ${bytes.byteLength} bytes`);
  }
  const magic = new TextDecoder("ascii").decode(bytes.subarray(0, 8));
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const version = dv.getUint32(8, true);
  if (magic !== SDMEM_V4_MAGIC || version !== SDMEM_V4_VERSION) {
    throw new Error(`Invalid SDMEM001 v4 header: magic=${magic}, version=${version}`);
  }
  const plateId = dv.getUint32(12, true);
  const vectorDim = dv.getUint32(16, true);
  const codecId = dv.getUint32(20, true);
  const recordCount = dv.getUint32(24, true);
  const frameCount = dv.getUint32(28, true);
  const flags = dv.getUint32(32, true);
  const rawPayloadTotal = readU64AsNumber(dv, 36);

  // 16 x uint64 little-endian directory starting at byte 44
  const dOff = SDMEM_V4_HEADER_BYTES;
  const centOff = readU64AsNumber(dv, dOff + 0);
  const bitsOff = readU64AsNumber(dv, dOff + 8);
  const scalOff = readU64AsNumber(dv, dOff + 16);
  const rlocOff = readU64AsNumber(dv, dOff + 24);
  const tokOff = readU64AsNumber(dv, dOff + 32);
  const dictOff = readU64AsNumber(dv, dOff + 40);
  const ftblOff = readU64AsNumber(dv, dOff + 48);
  const hdtOff = readU64AsNumber(dv, dOff + 56);
  const tokLen = readU64AsNumber(dv, dOff + 64);
  const dictLen = readU64AsNumber(dv, dOff + 72);
  const fblobOff = readU64AsNumber(dv, dOff + 80);
  const hdtLen = readU64AsNumber(dv, dOff + 88);
  const hdtRawBytes = readU64AsNumber(dv, dOff + 96);
  const hdtTripleCount = readU64AsNumber(dv, dOff + 104);
  const metaOff = readU64AsNumber(dv, dOff + 112);
  const metaLen = readU64AsNumber(dv, dOff + 120);

  return {
    magic,
    version,
    plateId,
    vectorDim,
    codecId,
    codec: CODEC_NAMES[codecId] || `codec-${codecId}`,
    recordCount,
    frameCount,
    flags,
    hotMount: Boolean(flags & 1),
    rawPayloadTotal,
    offsets: {
      centOff,
      bitsOff,
      scalOff,
      rlocOff,
      tokOff,
      dictOff,
      ftblOff,
      hdtOff,
      tokLen,
      dictLen,
      fblobOff,
      hdtLen,
      hdtRawBytes,
      hdtTripleCount,
      metaOff,
      metaLen,
    },
  };
}

/**
 * Parse one 24-byte SDMEM001 v4 frame entry: (relOff: u64, compLen: u32, rawLen: u32, firstRow: u32, rowCount: u32).
 */
export function parseFrameEntry(buf, entryIndex = 0) {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  const off = entryIndex * SDMEM_V4_FRAME_ENTRY_BYTES;
  if (bytes.byteLength < off + SDMEM_V4_FRAME_ENTRY_BYTES) {
    throw new Error("Truncated SDMEM001 v4 frame entry");
  }
  const dv = new DataView(bytes.buffer, bytes.byteOffset + off, SDMEM_V4_FRAME_ENTRY_BYTES);
  return {
    relOff: readU64AsNumber(dv, 0),
    compLen: dv.getUint32(8, true),
    encRawLen: dv.getUint32(12, true),
    firstRow: dv.getUint32(16, true),
    rowCount: dv.getUint32(20, true),
  };
}

async function readR2ObjectBytes(obj) {
  if (!obj) return null;
  if (typeof obj.arrayBuffer === "function") {
    return new Uint8Array(await obj.arrayBuffer());
  }
  if (obj instanceof Uint8Array) return obj;
  if (obj.body && typeof obj.body.getReader === "function") {
    const reader = obj.body.getReader();
    const chunks = [];
    let total = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      total += value.byteLength;
    }
    const out = new Uint8Array(total);
    let pos = 0;
    for (const c of chunks) {
      out.set(c, pos);
      pos += c.byteLength;
    }
    return out;
  }
  return null;
}

async function decompressZlibFrame(compressedBytes) {
  if (typeof DecompressionStream === "undefined") {
    return compressedBytes;
  }
  const ds = new DecompressionStream("deflate");
  const writer = ds.writable.getWriter();
  const writePromise = writer.write(compressedBytes).then(() => writer.close());
  const reader = ds.readable.getReader();
  const chunks = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    total += value.byteLength;
    if (total > MAX_MICRO_FRAME_BYTES * 8) {
      throw new Error("Decompressed frame exceeded Worker RAM guard");
    }
  }
  await writePromise;
  const out = new Uint8Array(total);
  let pos = 0;
  for (const c of chunks) {
    out.set(c, pos);
    pos += c.byteLength;
  }
  return out;
}

/**
 * Decode JSONL/JSON records out of an uncompressed micro-frame buffer.
 */
export function decodeMicroFrameRecords(frameBytes, limit = 16) {
  const text = new TextDecoder("utf-8", { fatal: false }).decode(frameBytes);
  const out = [];
  // Support both newline-delimited JSON and length-prefixed/concatenated JSON objects
  for (const line of text.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed || !trimmed.startsWith("{")) continue;
    try {
      const obj = JSON.parse(trimmed);
      if (obj && typeof obj === "object") {
        out.push(obj);
        if (out.length >= limit) break;
      }
    } catch {
      // Ignore partial prefix/token-encoded fragments cleanly
    }
  }
  if (!out.length && text.includes("{")) {
    // Fallback scan for flat JSON objects embedded in concatenated frame payload
    let depth = 0;
    let start = -1;
    let inStr = false;
    let esc = false;
    for (let i = 0; i < text.length && out.length < limit; i += 1) {
      const ch = text[i];
      if (inStr) {
        if (esc) esc = false;
        else if (ch === "\\") esc = true;
        else if (ch === '"') inStr = false;
        continue;
      }
      if (ch === '"') {
        inStr = true;
      } else if (ch === "{") {
        if (depth === 0) start = i;
        depth += 1;
      } else if (ch === "}") {
        depth -= 1;
        if (depth === 0 && start >= 0) {
          try {
            const obj = JSON.parse(text.slice(start, i + 1));
            if (obj && typeof obj === "object") out.push(obj);
          } catch {
            // skip malformed slice
          }
          start = -1;
        }
      }
    }
  }
  return out;
}

export class R2PlateReader {
  /**
   * @param {object|null} r2Bucket Optional Cloudflare R2 bucket binding (env.RUFA_PLATES_R2).
   * @param {object} [opts]
   */
  constructor(r2Bucket = null, opts = {}) {
    this.bucket = r2Bucket && typeof r2Bucket.get === "function" ? r2Bucket : null;
    this.prefix = String(opts.prefix || "plates/").replace(/^\/+/, "");
    this.maxFramesPerQuery = Math.max(1, Math.min(MAX_FRAMES_PER_QUERY, Number(opts.maxFramesPerQuery || 2)));
    this.headerCache = new Map();
    this.manifestCache = null;
    this.stats = {
      source_mode: this.bucket ? "r2_range" : "opfs_fallback",
      range_requests: 0,
      bytes_transferred: 0,
      peak_memory_bytes: 0,
      plates_cached: 0,
    };
  }

  get hasR2() {
    return this.bucket !== null;
  }

  _plateKey(plateId) {
    const num = String(Math.max(0, Math.floor(Number(plateId) || 0))).padStart(3, "0");
    return `${this.prefix}plate_${num}.sdmem`;
  }

  async _rangeGet(key, offset, length) {
    if (!this.bucket) return null;
    const safeLen = Math.max(1, Math.min(MAX_MICRO_FRAME_BYTES, Math.floor(Number(length) || 0)));
    const safeOff = Math.max(0, Math.floor(Number(offset) || 0));
    const obj = await this.bucket.get(key, { range: { offset: safeOff, length: safeLen } });
    const bytes = await readR2ObjectBytes(obj);
    if (!bytes) return null;
    this.stats.range_requests += 1;
    this.stats.bytes_transferred += bytes.byteLength;
    this.stats.peak_memory_bytes = Math.max(this.stats.peak_memory_bytes, bytes.byteLength * 3);
    if (this.stats.peak_memory_bytes >= MAX_PEAK_MEMORY_BYTES) {
      throw new Error("R2PlateReader exceeded <20MB peak Worker memory budget");
    }
    return bytes;
  }

  async loadManifest() {
    if (!this.bucket) return null;
    if (this.manifestCache) return this.manifestCache;
    const key = `${this.prefix}plate_manifest.json`;
    const obj = await this.bucket.get(key);
    const bytes = await readR2ObjectBytes(obj);
    if (!bytes) return null;
    this.stats.range_requests += 1;
    this.stats.bytes_transferred += bytes.byteLength;
    this.stats.peak_memory_bytes = Math.max(this.stats.peak_memory_bytes, bytes.byteLength * 2);
    this.manifestCache = JSON.parse(new TextDecoder().decode(bytes));
    return this.manifestCache;
  }

  async readPlateHeader(plateId) {
    const pid = Math.max(0, Math.floor(Number(plateId) || 0));
    if (this.headerCache.has(pid)) return this.headerCache.get(pid);
    if (!this.bucket) return null;
    const key = this._plateKey(pid);
    const raw = await this._rangeGet(key, 0, SDMEM_V4_TOTAL_HEADER_BYTES);
    if (!raw) return null;
    const hdr = parsePlateV4Header(raw);
    this.headerCache.set(pid, hdr);
    this.stats.plates_cached = this.headerCache.size;
    return hdr;
  }

  /**
   * Fetch 1-2 targeted 64 KB micro-frames from a Coordinate Plate via R2 range GETs.
   * Peak request memory stays strictly < 20 MB.
   */
  async readPlateMicroFrames(plateId, frameIds = [0], { limitRecords = 12 } = {}) {
    if (!this.bucket) {
      return {
        ok: false,
        fallback: "opfs_or_local",
        source_mode: "opfs_fallback",
        plate_id: plateId,
        frames_read: 0,
        bytes_read: 0,
        records: [],
      };
    }
    const hdr = await this.readPlateHeader(plateId);
    if (!hdr || hdr.frameCount === 0) {
      return {
        ok: false,
        fallback: "plate_not_found",
        source_mode: "r2_range",
        plate_id: plateId,
        frames_read: 0,
        bytes_read: 0,
        records: [],
      };
    }

    const wanted = Array.from(
      new Set(
        (Array.isArray(frameIds) ? frameIds : [0])
          .map((x) => Math.max(0, Math.min(hdr.frameCount - 1, Math.floor(Number(x) || 0))))
          .slice(0, this.maxFramesPerQuery),
      ),
    );
    const key = this._plateKey(plateId);
    let bytesRead = 0;
    const records = [];
    let framesRead = 0;

    for (const fid of wanted) {
      const entryOff = hdr.offsets.ftblOff + fid * SDMEM_V4_FRAME_ENTRY_BYTES;
      const entryBytes = await this._rangeGet(key, entryOff, SDMEM_V4_FRAME_ENTRY_BYTES);
      if (!entryBytes) continue;
      bytesRead += entryBytes.byteLength;
      const entry = parseFrameEntry(entryBytes, 0);
      if (entry.compLen <= 0 || entry.compLen > MAX_MICRO_FRAME_BYTES) continue;

      const compBytes = await this._rangeGet(key, hdr.offsets.fblobOff + entry.relOff, entry.compLen);
      if (!compBytes) continue;
      bytesRead += compBytes.byteLength;
      framesRead += 1;

      let rawFrame = compBytes;
      if (hdr.codec === "zlib") {
        rawFrame = await decompressZlibFrame(compBytes);
      }
      this.stats.peak_memory_bytes = Math.max(
        this.stats.peak_memory_bytes,
        compBytes.byteLength + rawFrame.byteLength,
      );
      if (this.stats.peak_memory_bytes >= MAX_PEAK_MEMORY_BYTES) {
        throw new Error("R2 micro-frame exceeded <20MB peak RAM limit");
      }
      const decoded = decodeMicroFrameRecords(rawFrame, Math.max(1, limitRecords - records.length));
      records.push(...decoded);
      if (records.length >= limitRecords) break;
    }

    return {
      ok: true,
      source_mode: "r2_range",
      plate_id: hdr.plateId,
      codec: hdr.codec,
      frame_count: hdr.frameCount,
      frames_read: framesRead,
      bytes_read: bytesRead,
      peak_memory_bytes: this.stats.peak_memory_bytes,
      records,
    };
  }

  getStatus() {
    return {
      bound: this.hasR2,
      ...this.stats,
      max_peak_memory_bytes: MAX_PEAK_MEMORY_BYTES,
      max_frames_per_query: this.maxFramesPerQuery,
    };
  }
}
