import Foundation

/// Exact 30-byte Hippocampal Memory Anchor wire-compatible with Python ``citadel/cortex/hippocampal_anchor.py``.
///
/// Layout (Little-Endian scalars, Big-Endian 48-bit HLC epoch):
/// - 0..1   (2 B): headerFlags (version 4b | modality 4b | confidence 4b | consolidation 4b)
/// - 2..17  (16 B): rvqCoord16K (8 x UInt16 = 128-bit 8-level RVQ index over 16,384-dim space)
/// - 18..23 (6 B): causalEpoch (48-bit Hybrid Logical Clock + causal parent short tag)
/// - 24..27 (4 B): worldModelVer (snapshotVer UInt16 + activationSeed UInt16)
/// - 28..29 (2 B): crc16Integrity (CRC-16-CCITT over bytes 0..27, poly 0x1021, init 0xFFFF)
public struct HippocampalAnchor30B: Equatable, Hashable, Sendable {
    public static let byteSize = 30
    public static let formatVersion: UInt8 = 1

    public static let modalityEpisode: UInt8 = 0
    public static let modalitySemantic: UInt8 = 1
    public static let modalityProcedure: UInt8 = 2
    public static let modalitySleepConsolidated: UInt8 = 3

    public let headerFlags: UInt16
    public let rvqCodes: [UInt16]   // exactly 8 elements (16 bytes)
    public let causalEpoch: Data    // exactly 6 bytes
    public let snapshotVer: UInt16
    public let activationSeed: UInt16

    public enum CodecError: Error, Equatable {
        case invalidLength(Int)
        case invalidFieldSize
        case crcMismatch(expected: UInt16, actual: UInt16)
    }

    public init(
        headerFlags: UInt16,
        rvqCodes: [UInt16],
        causalEpoch: Data,
        snapshotVer: UInt16,
        activationSeed: UInt16
    ) throws {
        guard rvqCodes.count == 8, causalEpoch.count == 6 else {
            throw CodecError.invalidFieldSize
        }
        self.headerFlags = headerFlags
        self.rvqCodes = rvqCodes
        self.causalEpoch = Data(causalEpoch)
        self.snapshotVer = snapshotVer
        self.activationSeed = activationSeed
    }

    /// Pack 4-bit version, modality, confidence (0...15), and consolidation (0...15).
    public static func packHeaderFlags(
        version: UInt8 = formatVersion,
        modality: UInt8 = modalityEpisode,
        confidence: UInt8 = 12,
        consolidation: UInt8 = 1
    ) -> UInt16 {
        let v = UInt16(version & 0x0F)
        let m = UInt16(modality & 0x0F)
        let c = UInt16(min(15, confidence))
        let s = UInt16(min(15, consolidation))
        return (v << 12) | (m << 8) | (c << 4) | s
    }

    /// Unpack 16-bit headerFlags into ``(version, modality, confidence, consolidation)``.
    public static func unpackHeaderFlags(_ flags: UInt16) -> (version: UInt8, modality: UInt8, confidence: UInt8, consolidation: UInt8) {
        (
            UInt8((flags >> 12) & 0x0F),
            UInt8((flags >> 8) & 0x0F),
            UInt8((flags >> 4) & 0x0F),
            UInt8(flags & 0x0F)
        )
    }

    /// Pack a 48-bit causal epoch (6 bytes big-endian): 32-bit tick + 8-bit logical counter + 8-bit parent tag.
    public static func packCausalEpoch6B(
        hlcTick: UInt32,
        logicalCounter: UInt8 = 0,
        parentTag: UInt8 = 0
    ) -> Data {
        var out = Data(count: 6)
        out[0] = UInt8((hlcTick >> 24) & 0xFF)
        out[1] = UInt8((hlcTick >> 16) & 0xFF)
        out[2] = UInt8((hlcTick >> 8) & 0xFF)
        out[3] = UInt8(hlcTick & 0xFF)
        out[4] = logicalCounter
        out[5] = parentTag
        return out
    }

    /// Unpack 6-byte big-endian causal epoch into ``(tick, logicalCounter, parentTag)``.
    public static func unpackCausalEpoch6B(_ raw6: Data) throws -> (tick: UInt32, logicalCounter: UInt8, parentTag: UInt8) {
        guard raw6.count == 6 else { throw CodecError.invalidFieldSize }
        let b = raw6.startIndex
        let t: UInt32 =
            (UInt32(raw6[b]) << 24) |
            (UInt32(raw6[b + 1]) << 16) |
            (UInt32(raw6[b + 2]) << 8) |
            UInt32(raw6[b + 3])
        return (t, raw6[b + 4], raw6[b + 5])
    }

    public var version: UInt8 { Self.unpackHeaderFlags(headerFlags).version }
    public var modality: UInt8 { Self.unpackHeaderFlags(headerFlags).modality }
    public var confidence: UInt8 { Self.unpackHeaderFlags(headerFlags).confidence }
    public var consolidation: UInt8 { Self.unpackHeaderFlags(headerFlags).consolidation }

    /// Standard CRC-16-CCITT (poly 0x1021, init 0xFFFF) matching Python ``crc16_ccitt``.
    public static func crc16CCITT(_ data: Data) -> UInt16 {
        var crc: UInt16 = 0xFFFF
        for byte in data {
            crc ^= UInt16(byte) << 8
            for _ in 0..<8 {
                if (crc & 0x8000) != 0 {
                    crc = (crc << 1) ^ 0x1021
                } else {
                    crc = crc << 1
                }
            }
        }
        return crc
    }

    public func toData() -> Data {
        var body = Data(capacity: Self.byteSize)
        var leFlags = headerFlags.littleEndian
        withUnsafeBytes(of: &leFlags) { body.append(contentsOf: $0) }
        for code in rvqCodes {
            var leCode = code.littleEndian
            withUnsafeBytes(of: &leCode) { body.append(contentsOf: $0) }
        }
        body.append(causalEpoch)
        var leSnap = snapshotVer.littleEndian
        withUnsafeBytes(of: &leSnap) { body.append(contentsOf: $0) }
        var leSeed = activationSeed.littleEndian
        withUnsafeBytes(of: &leSeed) { body.append(contentsOf: $0) }

        var leCrc = Self.crc16CCITT(body).littleEndian
        withUnsafeBytes(of: &leCrc) { body.append(contentsOf: $0) }
        return body
    }

    /// 16-hex BLAKE2b-64 content digest matching Python ``HippocampalAnchor.digest_hex()`` (person=``sd-anc30``).
    public func digestHex() -> String {
        Blake2b.hashHex(toData(), digestSize: 8, personalization: "sd-anc30")
    }

    public func hexString() -> String {
        toData().map { String(format: "%02x", $0) }.joined()
    }

    public static func fromData(_ data: Data) throws -> HippocampalAnchor30B {
        guard data.count == Self.byteSize else {
            throw CodecError.invalidLength(data.count)
        }
        let s = data.startIndex
        let body = data[s..<(s + 28)]
        let expected = Self.crc16CCITT(body)
        let actual = UInt16(data[s + 28]) | (UInt16(data[s + 29]) << 8)
        guard expected == actual else {
            throw CodecError.crcMismatch(expected: expected, actual: actual)
        }
        let flags = UInt16(data[s]) | (UInt16(data[s + 1]) << 8)
        var codes: [UInt16] = []
        codes.reserveCapacity(8)
        for i in 0..<8 {
            let off = s + 2 + i * 2
            codes.append(UInt16(data[off]) | (UInt16(data[off + 1]) << 8))
        }
        let epoch = Data(data[(s + 18)..<(s + 24)])
        let snap = UInt16(data[s + 24]) | (UInt16(data[s + 25]) << 8)
        let seed = UInt16(data[s + 26]) | (UInt16(data[s + 27]) << 8)
        return try HippocampalAnchor30B(
            headerFlags: flags,
            rvqCodes: codes,
            causalEpoch: epoch,
            snapshotVer: snap,
            activationSeed: seed
        )
    }
}
