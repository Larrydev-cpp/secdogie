import Foundation

/// Exact 15-byte (120-bit) dynamic-decay hippocampal memory pointer wire-compatible
/// with Python ``citadel/secdogie_citadel/cortex/decay_memory.py`` and JS ``mintAnchor15bHex``.
///
/// Little-Endian binary layout:
/// - `0..1`   (2 B): `plateId: UInt16` — SDMEM001 v4 Coordinate Plate ID
/// - `2..5`   (4 B): `conceptPrimitiveId: UInt32` — understood concept primitive ID
/// - `6..10`  (5 B): `sparseResidualSlot` — 40-bit irreducible novelty residual
/// - `11`     (1 B): `decayWeight: UInt8` — Ebbinghaus retention weight (0...255)
/// - `12`     (1 B): `timeBucket: UInt8` — discrete epoch time bucket
/// - `13..14` (2 B): `crc16CCITT: UInt16` — CRC-16-CCITT (poly 0x1021, init 0xFFFF) over `0..12`
public struct MemoryAnchor15B: Equatable, Hashable, Sendable, Codable {
    public static let byteSize = 15
    public static let residualByteSize = 5

    public let plateId: UInt16
    public let conceptPrimitiveId: UInt32
    public let sparseResidualSlot: Data
    public let decayWeight: UInt8
    public let timeBucket: UInt8

    public enum CodecError: Error, Equatable {
        case invalidLength(Int)
        case invalidResidualLength(Int)
        case invalidHex
        case crcMismatch(expected: UInt16, actual: UInt16)
    }

    public init(
        plateId: UInt16,
        conceptPrimitiveId: UInt32,
        sparseResidualSlot: Data,
        decayWeight: UInt8 = 192,
        timeBucket: UInt8 = 0
    ) throws {
        guard sparseResidualSlot.count == Self.residualByteSize else {
            throw CodecError.invalidResidualLength(sparseResidualSlot.count)
        }
        self.plateId = plateId
        self.conceptPrimitiveId = conceptPrimitiveId
        self.sparseResidualSlot = Data(sparseResidualSlot)
        self.decayWeight = decayWeight
        self.timeBucket = timeBucket
    }

    /// Derive deterministic 5-byte (40-bit) irreducible novelty tag matching Python `compute_residual_5b`.
    public static func computeResidual5B(_ material: String) -> Data {
        Blake2b.hash(Data(material.utf8), digestSize: 5, personalization: Data("rf-res40".utf8))
    }

    /// Derive deterministic 32-bit concept primitive ID matching Python `compute_primitive_id_32b`.
    public static func computePrimitiveId32B(plateId: UInt16, primitiveKey: String) -> UInt32 {
        let src = "\(plateId):\(primitiveKey)"
        let digest = Blake2b.hash(Data(src.utf8), digestSize: 4, personalization: Data("rf-prm32".utf8))
        return UInt32(digest[0])
            | (UInt32(digest[1]) << 8)
            | (UInt32(digest[2]) << 16)
            | (UInt32(digest[3]) << 24)
    }

    /// Convenience factory matching Python/JS semantic anchor creation.
    public static func mint(
        plateId: UInt16,
        primitiveKey: String,
        noveltyMaterial: String,
        decayWeight: UInt8 = 192,
        timeBucket: UInt8 = 0
    ) -> MemoryAnchor15B {
        let pid = computePrimitiveId32B(plateId: plateId, primitiveKey: primitiveKey)
        let res = computeResidual5B(noveltyMaterial)
        // `res` is guaranteed 5 bytes by Blake2b digestSize: 5
        return try! MemoryAnchor15B(
            plateId: plateId,
            conceptPrimitiveId: pid,
            sparseResidualSlot: res,
            decayWeight: decayWeight,
            timeBucket: timeBucket
        )
    }

    /// Serialize into exact 15-byte wire representation with trailing CRC-16-CCITT.
    public func toData() -> Data {
        var buf = Data(capacity: Self.byteSize)
        buf.append(UInt8(plateId & 0xFF))
        buf.append(UInt8((plateId >> 8) & 0xFF))
        buf.append(UInt8(conceptPrimitiveId & 0xFF))
        buf.append(UInt8((conceptPrimitiveId >> 8) & 0xFF))
        buf.append(UInt8((conceptPrimitiveId >> 16) & 0xFF))
        buf.append(UInt8((conceptPrimitiveId >> 24) & 0xFF))
        buf.append(sparseResidualSlot)
        buf.append(decayWeight)
        buf.append(timeBucket)
        let crc = HippocampalAnchor30B.crc16CCITT(buf)
        buf.append(UInt8(crc & 0xFF))
        buf.append(UInt8((crc >> 8) & 0xFF))
        return buf
    }

    /// Fail-closed decode of an exact 15-byte binary buffer with CRC-16-CCITT verification.
    public static func fromData(_ raw: Data) throws -> MemoryAnchor15B {
        guard raw.count == Self.byteSize else {
            throw CodecError.invalidLength(raw.count)
        }
        let s = raw.startIndex
        let body = Data(raw[s..<(s + 13)])
        let expectedCrc = UInt16(raw[s + 13]) | (UInt16(raw[s + 14]) << 8)
        let actualCrc = HippocampalAnchor30B.crc16CCITT(body)
        guard expectedCrc == actualCrc else {
            throw CodecError.crcMismatch(expected: expectedCrc, actual: actualCrc)
        }
        let plateId = UInt16(body[0]) | (UInt16(body[1]) << 8)
        let primitiveId = UInt32(body[2])
            | (UInt32(body[3]) << 8)
            | (UInt32(body[4]) << 16)
            | (UInt32(body[5]) << 24)
        let residual = Data(body[6..<11])
        return try MemoryAnchor15B(
            plateId: plateId,
            conceptPrimitiveId: primitiveId,
            sparseResidualSlot: residual,
            decayWeight: body[11],
            timeBucket: body[12]
        )
    }

    /// Lowercase 30-character hex representation of the 15-byte wire payload.
    public func toHex() -> String {
        toData().map { String(format: "%02x", $0) }.joined()
    }

    /// Fail-closed hex decoder (must be 30 hex chars and pass CRC-16).
    public static func fromHex(_ hex: String) throws -> MemoryAnchor15B {
        let cleaned = hex.trimmingCharacters(in: .whitespacesAndNewlines)
        guard cleaned.count == Self.byteSize * 2 else {
            throw CodecError.invalidHex
        }
        var data = Data(capacity: Self.byteSize)
        var idx = cleaned.startIndex
        for _ in 0..<Self.byteSize {
            let next = cleaned.index(idx, offsetBy: 2)
            guard let byte = UInt8(cleaned[idx..<next], radix: 16) else {
                throw CodecError.invalidHex
            }
            data.append(byte)
            idx = next
        }
        return try fromData(data)
    }

    /// Expand a 15B dynamic-decay anchor into a backward-compatible 30B `HippocampalAnchor30B`.
    public func toLegacy30B() -> HippocampalAnchor30B {
        let confidence = UInt8(min(15, Int(decayWeight) / 17))
        let flags = HippocampalAnchor30B.packHeaderFlags(
            version: HippocampalAnchor30B.formatVersion,
            modality: HippocampalAnchor30B.modalitySemantic,
            confidence: confidence,
            consolidation: 2
        )
        let r0 = UInt16(sparseResidualSlot[0]) | (UInt16(sparseResidualSlot[1]) << 8)
        let r1 = UInt16(sparseResidualSlot[2]) | (UInt16(sparseResidualSlot[3]) << 8)
        let r2 = UInt16(sparseResidualSlot[4])
        let codes: [UInt16] = [
            plateId,
            UInt16(conceptPrimitiveId & 0xFFFF),
            UInt16((conceptPrimitiveId >> 16) & 0xFFFF),
            r0,
            r1,
            r2,
            UInt16(decayWeight),
            UInt16(timeBucket),
        ]
        let epoch = HippocampalAnchor30B.packCausalEpoch6B(
            hlcTick: UInt32(timeBucket),
            logicalCounter: decayWeight,
            parentTag: UInt8(plateId & 0xFF)
        )
        return try! HippocampalAnchor30B(
            headerFlags: flags,
            rvqCodes: codes,
            causalEpoch: epoch,
            snapshotVer: 4,
            activationSeed: plateId
        )
    }

    /// Compact a legacy 30B `HippocampalAnchor30B` into an exact 15B dynamic-decay anchor.
    public static func fromLegacy30B(_ legacy: HippocampalAnchor30B) -> MemoryAnchor15B {
        let plateId = legacy.rvqCodes[0]
        let primitiveId = UInt32(legacy.rvqCodes[1]) | (UInt32(legacy.rvqCodes[2]) << 16)
        let res = Data([
            UInt8(legacy.rvqCodes[3] & 0xFF),
            UInt8((legacy.rvqCodes[3] >> 8) & 0xFF),
            UInt8(legacy.rvqCodes[4] & 0xFF),
            UInt8((legacy.rvqCodes[4] >> 8) & 0xFF),
            UInt8(legacy.rvqCodes[5] & 0xFF),
        ])
        let conf = Int(legacy.confidence)
        let decay = UInt8(min(255, max(32, conf * 17)))
        let epochTick = (try? HippocampalAnchor30B.unpackCausalEpoch6B(legacy.causalEpoch).tick) ?? 0
        return try! MemoryAnchor15B(
            plateId: plateId,
            conceptPrimitiveId: primitiveId,
            sparseResidualSlot: res,
            decayWeight: decay,
            timeBucket: UInt8(epochTick & 0xFF)
        )
    }
}

/// Metadata paired with a 15-byte anchor in the local iOS sandbox cache for Ebbinghaus decay.
public struct DecayAnchorRecord15B: Equatable, Sendable, Codable {
    public var anchor: MemoryAnchor15B
    public var surpriseScore: Double
    public var derivabilityScore: Double
    public var machineVerified: Bool

    public init(
        anchor: MemoryAnchor15B,
        surpriseScore: Double = 0.4,
        derivabilityScore: Double = 0.5,
        machineVerified: Bool = false
    ) {
        self.anchor = anchor
        self.surpriseScore = surpriseScore
        self.derivabilityScore = derivabilityScore
        self.machineVerified = machineVerified
    }
}

/// Report produced by a single Ebbinghaus dynamic-decay consolidation pass.
public struct DecaySweepReport15B: Equatable, Sendable {
    public let activeCount: Int
    public let prunedCount: Int
    public let reinforcedCount: Int
    public let slabBytes15B: Int
    public let legacy30BEquivalentBytes: Int
}

/// Sandbox-persisted 15B dynamic-decay hippocampal anchor cache for rufa iOS.
public final class RufaAnchor15BCache: @unchecked Sendable {
    public let slabURL: URL
    public let metaURL: URL
    private let lock = NSLock()
    private var records: [DecayAnchorRecord15B] = []

    public init(directory: URL) {
        self.slabURL = directory.appendingPathComponent("rufa_anchors_15b.slab")
        self.metaURL = directory.appendingPathComponent("rufa_anchors_15b.meta.json")
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        loadFromDisk()
    }

    public var count: Int {
        lock.lock()
        defer { lock.unlock() }
        return records.count
    }

    public var slabBytes: Int { count * MemoryAnchor15B.byteSize }

    public func allAnchors() -> [MemoryAnchor15B] {
        lock.lock()
        defer { lock.unlock() }
        return records.map(\.anchor)
    }

    @discardableResult
    public func upsert(_ record: DecayAnchorRecord15B) -> Bool {
        lock.lock()
        let exists = records.contains {
            $0.anchor.plateId == record.anchor.plateId
                && $0.anchor.conceptPrimitiveId == record.anchor.conceptPrimitiveId
                && $0.anchor.sparseResidualSlot == record.anchor.sparseResidualSlot
        }
        if !exists {
            records.append(record)
            if records.count > 4096 {
                records.removeFirst(records.count - 4096)
            }
        }
        let snapshot = records
        lock.unlock()
        if !exists {
            persistToDisk(snapshot)
        }
        return !exists
    }

    /// Execute one Ebbinghaus decay + high-surprise reinforcement sweep matching Python `DecayMemoryStore`.
    @discardableResult
    public func runDecaySweep(currentBucket: UInt8) -> DecaySweepReport15B {
        lock.lock()
        var kept: [DecayAnchorRecord15B] = []
        var pruned = 0
        var reinforced = 0

        for var rec in records {
            let elapsed = Int((Int(currentBucket) - Int(rec.anchor.timeBucket) + 256) % 256)
            var nextWeight = Int(rec.anchor.decayWeight)

            if rec.machineVerified || rec.surpriseScore >= 0.75 {
                nextWeight = min(255, nextWeight + 24)
                reinforced += 1
            } else {
                let halfLife = max(1.5, 8.0 * (1.15 - min(1.0, rec.derivabilityScore)))
                let factor = exp(-Double(max(1, elapsed)) / halfLife)
                nextWeight = max(0, min(255, Int((Double(nextWeight) * factor).rounded())))
            }

            if nextWeight < 32 && rec.derivabilityScore >= 0.85 && !rec.machineVerified {
                pruned += 1
                continue
            }

            if let updated = try? MemoryAnchor15B(
                plateId: rec.anchor.plateId,
                conceptPrimitiveId: rec.anchor.conceptPrimitiveId,
                sparseResidualSlot: rec.anchor.sparseResidualSlot,
                decayWeight: UInt8(nextWeight),
                timeBucket: rec.anchor.timeBucket
            ) {
                rec.anchor = updated
            }
            kept.append(rec)
        }

        records = kept
        let snapshot = records
        lock.unlock()

        persistToDisk(snapshot)
        return DecaySweepReport15B(
            activeCount: snapshot.count,
            prunedCount: pruned,
            reinforcedCount: reinforced,
            slabBytes15B: snapshot.count * MemoryAnchor15B.byteSize,
            legacy30BEquivalentBytes: snapshot.count * HippocampalAnchor30B.byteSize
        )
    }

    public func exportSlab() -> Data {
        lock.lock()
        let snapshot = records
        lock.unlock()
        var out = Data(capacity: snapshot.count * MemoryAnchor15B.byteSize)
        for rec in snapshot {
            out.append(rec.anchor.toData())
        }
        return out
    }

    private func persistToDisk(_ snapshot: [DecayAnchorRecord15B]) {
        var slab = Data(capacity: snapshot.count * MemoryAnchor15B.byteSize)
        for rec in snapshot {
            slab.append(rec.anchor.toData())
        }
        try? slab.write(to: slabURL, options: .atomic)
        if let meta = try? JSONEncoder().encode(snapshot) {
            try? meta.write(to: metaURL, options: .atomic)
        }
    }

    private func loadFromDisk() {
        if let metaData = try? Data(contentsOf: metaURL),
           let decoded = try? JSONDecoder().decode([DecayAnchorRecord15B].self, from: metaData) {
            records = decoded
            return
        }
        guard let slab = try? Data(contentsOf: slabURL),
              slab.count % MemoryAnchor15B.byteSize == 0 else {
            return
        }
        var loaded: [DecayAnchorRecord15B] = []
        var offset = slab.startIndex
        while offset < slab.endIndex {
            let slice = slab[offset..<(offset + MemoryAnchor15B.byteSize)]
            offset += MemoryAnchor15B.byteSize
            if let anchor = try? MemoryAnchor15B.fromData(slice) {
                loaded.append(DecayAnchorRecord15B(anchor: anchor))
            }
        }
        records = loaded
    }
}
