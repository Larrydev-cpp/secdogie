import Foundation
import CryptoKit
#if canImport(Accelerate)
import Accelerate
#endif

/// Ranked associative lookup hit returned by ``MmapMemoryShard``.
public struct MemoryLookupHitSwift: Equatable, Sendable {
    public let slotId: UInt32
    public let conceptId: String
    public let similarity: Float
    public let valueVec: [Float]
    public let metadata: [String: String]
}

/// Summary result of a sparse Product-Key ``SDMEM001`` query.
public struct MemoryQueryResultSwift: Equatable, Sendable {
    public let hits: [MemoryLookupHitSwift]
    public let slotsScanned: Int
    public let totalVirtualSlots: Int
    public let scanFraction: Double
}

/// Input record for writing a compact ``SDMEM001`` v2 shard inside the iOS App Sandbox.
public struct SDMEMWriteRecord: Sendable {
    public let conceptId: String
    public let keyText: String
    public let valueVec: [Float]
    public let salience: Float
    public let metadata: [String: String]

    public init(
        conceptId: String,
        keyText: String,
        valueVec: [Float],
        salience: Float = 1.0,
        metadata: [String: String] = [:]
    ) {
        self.conceptId = conceptId
        self.keyText = keyText
        self.valueVec = valueVec
        self.salience = salience
        self.metadata = metadata
    }
}

/// Zero-copy OS ``mmap`` pager for ``SDMEM001`` v1/v2 shards with 5-in-1 Base-3 ternary packing.
/// Matches Python ``citadel/cortex/memory_layer.py:MmapMemoryShard`` bit-for-bit.
public final class MmapMemoryShardSwift: @unchecked Sendable {
    public static let magic = Data("SDMEM001".utf8)
    public static let headerSize = 44  // <8sIIIIIIIQ
    public static let slotMetaSize = 10  // <IfH
    public static let slotIndexSize = 8  // <II
    public static let metaOffsetSize = 12  // <QI
    public static let streamChunkBytes = 4 * 1024 * 1024

    public enum ShardError: Error, LocalizedError, Equatable {
        case sha256Mismatch(expected: String, actual: String)
        case invalidHeader
        case truncated(expected: Int, actual: Int)
        case invalidFooter

        public var errorDescription: String? {
            switch self {
            case .sha256Mismatch(let e, let a): return "SDMEM001 SHA-256 mismatch: expected \(e), got \(a)"
            case .invalidHeader: return "Invalid SDMEM001 shard magic or version"
            case .truncated(let e, let a): return "Truncated SDMEM001 shard: need \(e) B, got \(a) B"
            case .invalidFooter: return "Malformed SDMEM001 footer JSON"
            }
        }
    }

    /// Precomputed 256 x 5 Base-3 decode LUT (code 0 -> 0, 1 -> +1, 2 -> -1).
    private static let base3DecodeLUT: [[Int8]] = {
        var lut = [[Int8]](repeating: [0, 0, 0, 0, 0], count: 256)
        for byte in 0..<256 {
            var v = byte
            var row: [Int8] = [0, 0, 0, 0, 0]
            for k in 0..<5 {
                let d = v % 3
                v /= 3
                row[k] = d == 1 ? 1 : (d == 2 ? -1 : 0)
            }
            lut[byte] = row
        }
        return lut
    }()

    public let url: URL
    public let diskBytes: Int
    public let version: Int
    public let numSubkeys: Int
    public let virtualSlots: Int
    public let keyDim: Int
    public let halfDim: Int
    public let valueDim: Int
    public let occupiedSlots: Int

    private let pkKeyLen: Int
    private let pkValLen: Int
    private let strideBytes: Int
    private let mapped: Data
    private let c1: [Float]  // numSubkeys * halfDim
    private let c2: [Float]  // numSubkeys * halfDim
    private let recordsOffset: Int
    private let slotIndexOffset: Int
    private let metaOffsetsOffset: Int
    private let metaBlobOffset: Int
    private let metaBlobLen: Int
    private let v1SlotMap: [UInt32: [Int]]?
    private let v1Meta: [[String: Any]]?

    /// Constant <= 4 MB RAM streaming SHA-256 verifier for multi-GB ``SDMEM001`` shards.
    public static func sha256Streaming(url: URL, chunkBytes: Int = streamChunkBytes) throws -> String {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var hasher = SHA256()
        let step = max(65_536, chunkBytes)
        while true {
            let chunk: Data
            if let next = try handle.read(upToCount: step) {
                chunk = next
            } else {
                break
            }
            if chunk.isEmpty { break }
            hasher.update(data: chunk)
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    /// Pack ``{-1, 0, +1}`` ternary values 5-per-byte in Base-3 (matches Python ``pack_ternary_5in1``).
    public static func packTernary5in1(_ trits: [Int8]) -> Data {
        guard !trits.isEmpty else { return Data() }
        let pow3: [Int] = [1, 3, 9, 27, 81]
        let groups = (trits.count + 4) / 5
        var out = Data(count: groups)
        for g in 0..<groups {
            var acc = 0
            let base = g * 5
            for k in 0..<5 {
                let idx = base + k
                let t: Int8 = idx < trits.count ? trits[idx] : 0
                let code = t > 0 ? 1 : (t < 0 ? 2 : 0)
                acc += code * pow3[k]
            }
            out[g] = UInt8(acc & 0xFF)
        }
        return out
    }

    /// Unpack 5-in-1 Base-3 packed bytes into ``count`` ternary ``Int8`` values in ``{-1, 0, +1}``.
    public static func unpackTernary5in1(_ raw: Data, count: Int) -> [Int8] {
        guard count > 0 else { return [] }
        var out = [Int8](repeating: 0, count: count)
        var written = 0
        for byte in raw {
            let row = base3DecodeLUT[Int(byte)]
            for k in 0..<5 {
                if written >= count { return out }
                out[written] = row[k]
                written += 1
            }
        }
        return out
    }

    /// Deterministic balanced signed unit vector matching Python ``memory_layer.py:_hash_vec``.
    public static func hashVec(_ text: String, dim: Int, salt: String = "sd-pkmem") -> [Float] {
        guard dim > 0 else { return [] }
        let toks = secdogieTokenizeCoord(text)
        guard !toks.isEmpty else { return [Float](repeating: 0, count: dim) }
        let saltData = Data(salt.utf8)
        var vec = [Float](repeating: 0, count: dim)
        let dimU = UInt64(dim)
        for tok in toks {
            let digest = Blake2b.hash(Data(tok.utf8), digestSize: 16, personalization: saltData)
            var s0: UInt64 = 0
            var s1: UInt64 = 0
            for i in 0..<8 {
                s0 |= UInt64(digest[i]) << UInt64(i * 8)
                s1 |= UInt64(digest[i + 8]) << UInt64(i * 8)
            }
            var state = s0 ^ 0x9E3779B97F4A7C15
            for k in 0..<8 {
                state = (state &* 6364136223846793005) &+ s1 &+ UInt64(k)
                let idx = Int((state >> 16) % dimU)
                let sign: Float = (state >> 63) == 0 ? 1.0 : -1.0
                vec[idx] += sign
            }
        }
        let norm = RVQ16KQuantizerSwift.l2Norm(vec)
        guard norm > 1e-8 else { return vec }
        let inv = 1.0 / norm
        for i in 0..<dim { vec[i] *= inv }
        return vec
    }

    @inline(__always)
    private static func readU32(_ data: Data, at rel: Int) -> UInt32 {
        let p = data.startIndex + rel
        return UInt32(data[p])
            | (UInt32(data[p + 1]) << 8)
            | (UInt32(data[p + 2]) << 16)
            | (UInt32(data[p + 3]) << 24)
    }

    @inline(__always)
    private static func readU64(_ data: Data, at rel: Int) -> UInt64 {
        let p = data.startIndex + rel
        var out: UInt64 = 0
        for i in 0..<8 {
            out |= UInt64(data[p + i]) << UInt64(i * 8)
        }
        return out
    }

    @inline(__always)
    private static func readF32(_ data: Data, at rel: Int) -> Float {
        Float(bitPattern: readU32(data, at: rel))
    }

    public init(url: URL, expectedSHA256: String = "") throws {
        self.url = url
        let want = expectedSHA256.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !want.isEmpty {
            let got = try Self.sha256Streaming(url: url)
            guard got == want else {
                throw ShardError.sha256Mismatch(expected: want, actual: got)
            }
        }
        let data = try Data(contentsOf: url, options: .mappedIfSafe)
        guard data.count >= Self.headerSize else {
            throw ShardError.truncated(expected: Self.headerSize, actual: data.count)
        }
        let b = data.startIndex
        guard Data(data[b..<(b + 8)]) == Self.magic else {
            throw ShardError.invalidHeader
        }
        let ver = Int(Self.readU32(data, at: 8))
        guard ver == 1 || ver == 2 else { throw ShardError.invalidHeader }

        let numSub = Int(Self.readU32(data, at: 12))
        let kDim = Int(Self.readU32(data, at: 16))
        let vDim = Int(Self.readU32(data, at: 20))
        let nRecs = Int(Self.readU32(data, at: 24))
        let pkK = Int(Self.readU32(data, at: 28))
        let pkV = Int(Self.readU32(data, at: 32))
        let footerLen = Int(Self.readU64(data, at: 36))
        guard numSub > 0, kDim >= 2, kDim % 2 == 0, vDim > 0 else {
            throw ShardError.invalidHeader
        }

        let hDim = kDim / 2
        let cElems = numSub * hDim
        let cBytes = cElems * 4
        let recsOff = Self.headerSize + 2 * cBytes
        let stride = Self.slotMetaSize + 4 + pkK + pkV
        guard recsOff + nRecs * stride <= data.count else {
            throw ShardError.truncated(expected: recsOff + nRecs * stride, actual: data.count)
        }

        var c1Arr = [Float](repeating: 0, count: cElems)
        var c2Arr = [Float](repeating: 0, count: cElems)
        for i in 0..<cElems {
            c1Arr[i] = Self.readF32(data, at: Self.headerSize + i * 4)
            c2Arr[i] = Self.readF32(data, at: Self.headerSize + cBytes + i * 4)
        }

        self.mapped = data
        self.diskBytes = data.count
        self.version = ver
        self.numSubkeys = numSub
        self.virtualSlots = numSub * numSub
        self.keyDim = kDim
        self.halfDim = hDim
        self.valueDim = vDim
        self.occupiedSlots = nRecs
        self.pkKeyLen = pkK
        self.pkValLen = pkV
        self.strideBytes = stride
        self.c1 = c1Arr
        self.c2 = c2Arr
        self.recordsOffset = recsOff
        self.metaBlobLen = footerLen

        if ver == 1 {
            let footerOff = recsOff + nRecs * stride
            guard footerOff + footerLen <= data.count else {
                throw ShardError.truncated(expected: footerOff + footerLen, actual: data.count)
            }
            let rawFooter = Data(data[(b + footerOff)..<(b + footerOff + footerLen)])
            guard let parsed = try? JSONSerialization.jsonObject(with: rawFooter) as? [[String: Any]] else {
                throw ShardError.invalidFooter
            }
            var map: [UInt32: [Int]] = [:]
            for item in parsed {
                if let sid = item["slot_id"] as? Int, let row = item["row"] as? Int {
                    map[UInt32(sid), default: []].append(row)
                }
            }
            self.v1Meta = parsed
            self.v1SlotMap = map
            self.slotIndexOffset = 0
            self.metaOffsetsOffset = 0
            self.metaBlobOffset = footerOff
        } else {
            let siOff = recsOff + nRecs * stride
            let moOff = siOff + nRecs * Self.slotIndexSize
            let mbOff = moOff + nRecs * Self.metaOffsetSize
            let endOff = mbOff + footerLen
            guard endOff <= data.count else {
                throw ShardError.truncated(expected: endOff, actual: data.count)
            }
            self.v1Meta = nil
            self.v1SlotMap = nil
            self.slotIndexOffset = siOff
            self.metaOffsetsOffset = moOff
            self.metaBlobOffset = mbOff
        }
    }

    private func rowsForSlotV2(_ targetSlot: UInt32) -> [Int] {
        guard occupiedSlots > 0 else { return [] }
        var lo = 0
        var hi = occupiedSlots
        while lo < hi {
            let mid = (lo + hi) >> 1
            let sid = Self.readU32(mapped, at: slotIndexOffset + mid * Self.slotIndexSize)
            if sid < targetSlot {
                lo = mid + 1
            } else {
                hi = mid
            }
        }
        var rows: [Int] = []
        var idx = lo
        while idx < occupiedSlots {
            let base = slotIndexOffset + idx * Self.slotIndexSize
            let sid = Self.readU32(mapped, at: base)
            if sid != targetSlot { break }
            rows.append(Int(Self.readU32(mapped, at: base + 4)))
            idx += 1
        }
        return rows
    }

    private func readKeyOnly(rowIndex: Int) -> (slotId: UInt32, keyVec: [Float]) {
        let off = recordsOffset + rowIndex * strideBytes
        let slotId = Self.readU32(mapped, at: off)
        let kScale = Self.readF32(mapped, at: off + 4)
        let kOff = mapped.startIndex + off + Self.slotMetaSize + 4
        let raw = mapped[kOff..<(kOff + pkKeyLen)]
        let trits = Self.unpackTernary5in1(raw, count: keyDim)
        var vec = [Float](repeating: 0, count: keyDim)
        for i in 0..<keyDim {
            vec[i] = Float(trits[i]) * kScale
        }
        return (slotId, vec)
    }

    private func readValueAndMeta(rowIndex: Int) -> (slotId: UInt32, conceptId: String, valueVec: [Float], meta: [String: String]) {
        let off = recordsOffset + rowIndex * strideBytes
        let rowSlot = Self.readU32(mapped, at: off)
        let vScale = Self.readF32(mapped, at: off + Self.slotMetaSize)
        let vOff = mapped.startIndex + off + Self.slotMetaSize + 4 + pkKeyLen
        let raw = mapped[vOff..<(vOff + pkValLen)]
        let trits = Self.unpackTernary5in1(raw, count: valueDim)
        var vec = [Float](repeating: 0, count: valueDim)
        for i in 0..<valueDim {
            vec[i] = Float(trits[i]) * vScale
        }

        if version == 1, let list = v1Meta, rowIndex < list.count {
            let obj = list[rowIndex]
            let sid = UInt32((obj["slot_id"] as? Int) ?? Int(rowSlot))
            let cid = (obj["concept_id"] as? String) ?? ""
            var md: [String: String] = [:]
            if let dict = obj["metadata"] as? [String: Any] {
                for (k, v) in dict { md[k] = "\(v)" }
            }
            return (sid, cid, vec, md)
        }

        let moPos = metaOffsetsOffset + rowIndex * Self.metaOffsetSize
        let relOff = Int(Self.readU64(mapped, at: moPos))
        let mLen = Int(Self.readU32(mapped, at: moPos + 8))
        let mStart = mapped.startIndex + metaBlobOffset + relOff
        guard relOff >= 0, mLen >= 0, metaBlobOffset + relOff + mLen <= diskBytes else {
            return (rowSlot, "", vec, [:])
        }
        let blob = Data(mapped[mStart..<(mStart + mLen)])
        guard let obj = try? JSONSerialization.jsonObject(with: blob) as? [String: Any] else {
            return (rowSlot, "", vec, [:])
        }
        let sid = UInt32((obj["s"] as? Int) ?? Int(rowSlot))
        let cid = (obj["c"] as? String) ?? ""
        var md: [String: String] = [:]
        if let dict = obj["m"] as? [String: Any] {
            for (k, v) in dict { md[k] = "\(v)" }
        }
        return (sid, cid, vec, md)
    }

    /// On-demand zero-copy ``mmap`` Product-Key lookup decoding values & JSON only for final ``topK``.
    public func query(_ keyVec: [Float], topK: Int = 5, probeK: Int = 8) -> MemoryQueryResultSwift {
        let qn = RVQ16KQuantizerSwift.l2Norm(keyVec)
        guard qn > 1e-8, occupiedSlots > 0, keyVec.count >= keyDim else {
            return MemoryQueryResultSwift(hits: [], slotsScanned: 0, totalVirtualSlots: virtualSlots, scanFraction: 0)
        }
        var qU = [Float](repeating: 0, count: keyDim)
        let invQ = 1.0 / qn
        for i in 0..<keyDim { qU[i] = keyVec[i] * invQ }

        let pk = min(numSubkeys, max(2, probeK))
        var sLeft = [Float](repeating: 0, count: numSubkeys)
        var sRight = [Float](repeating: 0, count: numSubkeys)
        qU.withUnsafeBufferPointer { qBuf in
            guard let qPtr = qBuf.baseAddress else { return }
            c1.withUnsafeBufferPointer { c1Buf in
                guard let p1 = c1Buf.baseAddress else { return }
                for i in 0..<numSubkeys {
                    #if canImport(Accelerate)
                    vDSP_dotpr(p1 + i * halfDim, 1, qPtr, 1, &sLeft[i], vDSP_Length(halfDim))
                    #else
                    var acc: Float = 0
                    for d in 0..<halfDim { acc += p1[i * halfDim + d] * qPtr[d] }
                    sLeft[i] = acc
                    #endif
                }
            }
            c2.withUnsafeBufferPointer { c2Buf in
                guard let p2 = c2Buf.baseAddress else { return }
                for j in 0..<numSubkeys {
                    #if canImport(Accelerate)
                    vDSP_dotpr(p2 + j * halfDim, 1, qPtr + halfDim, 1, &sRight[j], vDSP_Length(halfDim))
                    #else
                    var acc: Float = 0
                    for d in 0..<halfDim { acc += p2[j * halfDim + d] * qPtr[halfDim + d] }
                    sRight[j] = acc
                    #endif
                }
            }
        }

        let topL = (0..<numSubkeys).sorted { sLeft[$0] > sLeft[$1] }.prefix(pk)
        let topR = (0..<numSubkeys).sorted { sRight[$0] > sRight[$1] }.prefix(pk)
        var pairs: [(score: Float, slotId: UInt32)] = []
        pairs.reserveCapacity(pk * pk)
        for i in topL {
            for j in topR {
                pairs.append((sLeft[i] + sRight[j], UInt32(i * numSubkeys + j)))
            }
        }
        pairs.sort { $0.score > $1.score }

        var scanned = 0
        var scored: [(sim: Float, slotId: UInt32, rowIdx: Int)] = []
        for pair in pairs.prefix(pk * 2) {
            let rows = version == 1 ? (v1SlotMap?[pair.slotId] ?? []) : rowsForSlotV2(pair.slotId)
            for rowIdx in rows {
                scanned += 1
                let (rowSid, kVec) = readKeyOnly(rowIndex: rowIdx)
                let kn = RVQ16KQuantizerSwift.l2Norm(kVec)
                let sim: Float = kn > 1e-8 ? (RVQ16KQuantizerSwift.dot(qU, kVec) / kn) : 0
                scored.append((sim, rowSid, rowIdx))
            }
        }
        scored.sort { $0.sim > $1.sim }

        let kLim = max(1, topK)
        var hits: [MemoryLookupHitSwift] = []
        hits.reserveCapacity(min(kLim, scored.count))
        for item in scored.prefix(kLim) {
            let rec = readValueAndMeta(rowIndex: item.rowIdx)
            let rounded = (Double(item.sim) * 100_000.0).rounded() / 100_000.0
            hits.append(MemoryLookupHitSwift(
                slotId: rec.slotId,
                conceptId: rec.conceptId,
                similarity: Float(rounded),
                valueVec: rec.valueVec,
                metadata: rec.meta
            ))
        }
        let frac = (Double(scanned) / Double(max(1, virtualSlots)) * 1_000_000.0).rounded() / 1_000_000.0
        return MemoryQueryResultSwift(
            hits: hits,
            slotsScanned: scanned,
            totalVirtualSlots: virtualSlots,
            scanFraction: frac
        )
    }

    public func queryText(_ text: String, topK: Int = 5, probeK: Int = 8) -> MemoryQueryResultSwift {
        query(Self.hashVec(text, dim: keyDim, salt: "sd-pkkey"), topK: topK, probeK: probeK)
    }
}

/// Atomic ``SDMEM001`` v2 shard writer for persisting local iOS memory shards inside App Sandbox.
public enum SDMEMShardWriter {
    @inline(__always)
    private static func quantizeTernary(_ v: [Float]) -> (packed: Data, scale: Float) {
        guard !v.isEmpty else { return (Data(), 0) }
        var sumAbs: Float = 0
        for x in v { sumAbs += abs(x) }
        let meanAbs = sumAbs / Float(v.count)
        let thresh = meanAbs * 0.5
        var trits = [Int8](repeating: 0, count: v.count)
        var nzSum: Float = 0
        var nzCount = 0
        for i in 0..<v.count {
            if v[i] > thresh {
                trits[i] = 1
                nzSum += abs(v[i])
                nzCount += 1
            } else if v[i] < -thresh {
                trits[i] = -1
                nzSum += abs(v[i])
                nzCount += 1
            }
        }
        let scale: Float = nzCount > 0 ? (nzSum / Float(nzCount)) : (meanAbs > 1e-8 ? meanAbs : 1.0)
        return (MmapMemoryShardSwift.packTernary5in1(trits), scale)
    }

    @inline(__always)
    private static func appendU16(_ out: inout Data, _ v: UInt16) {
        var le = v.littleEndian
        withUnsafeBytes(of: &le) { out.append(contentsOf: $0) }
    }

    @inline(__always)
    private static func appendU32(_ out: inout Data, _ v: UInt32) {
        var le = v.littleEndian
        withUnsafeBytes(of: &le) { out.append(contentsOf: $0) }
    }

    @inline(__always)
    private static func appendU64(_ out: inout Data, _ v: UInt64) {
        var le = v.littleEndian
        withUnsafeBytes(of: &le) { out.append(contentsOf: $0) }
    }

    @inline(__always)
    private static func appendF32(_ out: inout Data, _ v: Float) {
        appendU32(&out, v.bitPattern)
    }

    /// Atomically write an ``SDMEM001`` v2 shard to ``url`` and return its SHA-256 hex digest.
    @discardableResult
    public static func writeV2(
        records: [SDMEMWriteRecord],
        to url: URL,
        numSubkeys: Int = 16,
        keyDim: Int = 32,
        valueDim: Int = 32
    ) throws -> String {
        let halfDim = keyDim / 2
        let pkK = (keyDim + 4) / 5
        let pkV = (valueDim + 4) / 5

        // Deterministic unit-normalized subkey routing codebooks
        var c1: [[Float]] = []
        var c2: [[Float]] = []
        c1.reserveCapacity(numSubkeys)
        c2.reserveCapacity(numSubkeys)
        for i in 0..<numSubkeys {
            c1.append(MmapMemoryShardSwift.hashVec("c1_subkey_\(i)", dim: halfDim, salt: "sd-c1"))
            c2.append(MmapMemoryShardSwift.hashVec("c2_subkey_\(i)", dim: halfDim, salt: "sd-c2"))
        }

        var rowData = Data()
        var slotPairs: [(slotId: UInt32, rowIdx: UInt32)] = []
        var metaOffsets = Data()
        var metaBlob = Data()
        slotPairs.reserveCapacity(records.count)

        for (idx, rec) in records.enumerated() {
            let kVec = MmapMemoryShardSwift.hashVec(rec.keyText, dim: keyDim, salt: "sd-pkkey")
            let left = Array(kVec[0..<halfDim])
            let right = Array(kVec[halfDim..<keyDim])
            var bestI = 0
            var bestSI = -Float.infinity
            var bestJ = 0
            var bestSJ = -Float.infinity
            for i in 0..<numSubkeys {
                let s = RVQ16KQuantizerSwift.dot(c1[i], left)
                if s > bestSI { bestSI = s; bestI = i }
            }
            for j in 0..<numSubkeys {
                let s = RVQ16KQuantizerSwift.dot(c2[j], right)
                if s > bestSJ { bestSJ = s; bestJ = j }
            }
            let slotId = UInt32(bestI * numSubkeys + bestJ)
            let qk = quantizeTernary(kVec)
            var vPad = [Float](repeating: 0, count: valueDim)
            for d in 0..<min(valueDim, rec.valueVec.count) { vPad[d] = rec.valueVec[d] }
            let qv = quantizeTernary(vPad)

            appendU32(&rowData, slotId)
            appendF32(&rowData, qk.scale)
            appendU16(&rowData, 1)
            appendF32(&rowData, qv.scale)
            rowData.append(qk.packed)
            rowData.append(qv.packed)

            slotPairs.append((slotId, UInt32(idx)))

            let metaDict: [String: Any] = [
                "s": Int(slotId),
                "c": rec.conceptId,
                "w": Double(rec.salience),
                "m": rec.metadata,
            ]
            let json = try JSONSerialization.data(withJSONObject: metaDict, options: [.sortedKeys])
            appendU64(&metaOffsets, UInt64(metaBlob.count))
            appendU32(&metaOffsets, UInt32(json.count))
            metaBlob.append(json)
        }

        slotPairs.sort { a, b in
            a.slotId != b.slotId ? a.slotId < b.slotId : a.rowIdx < b.rowIdx
        }
        var slotIndexData = Data(capacity: slotPairs.count * 8)
        for p in slotPairs {
            appendU32(&slotIndexData, p.slotId)
            appendU32(&slotIndexData, p.rowIdx)
        }

        var full = Data()
        full.append(MmapMemoryShardSwift.magic)
        appendU32(&full, 2)  // version 2
        appendU32(&full, UInt32(numSubkeys))
        appendU32(&full, UInt32(keyDim))
        appendU32(&full, UInt32(valueDim))
        appendU32(&full, UInt32(records.count))
        appendU32(&full, UInt32(pkK))
        appendU32(&full, UInt32(pkV))
        appendU64(&full, UInt64(metaBlob.count))
        for row in c1 { for f in row { appendF32(&full, f) } }
        for row in c2 { for f in row { appendF32(&full, f) } }
        full.append(rowData)
        full.append(slotIndexData)
        full.append(metaOffsets)
        full.append(metaBlob)

        try FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        try full.write(to: url, options: .atomic)
        return SHA256.hash(data: full).map { String(format: "%02x", $0) }.joined()
    }
}
