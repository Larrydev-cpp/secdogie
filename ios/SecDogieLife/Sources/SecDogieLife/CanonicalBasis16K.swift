import Foundation
import CryptoKit
#if canImport(Accelerate)
import Accelerate
#endif

/// Metadata entry for one frozen anchor concept inside ``SDBAS16K`` (``canonical_basis_16k.bin``).
public struct CanonicalConcept: Codable, Equatable, Sendable {
    public let id: String
    public let domain: String
    public let label: String
    public let definition: String
}

/// Verified frozen 16,384-dim global canonical coordinate basis (``SDBAS16K``).
/// Fail-closed on magic, version, geometry, truncation, or SHA-256 mismatch.
public struct CanonicalBasis16K: Sendable {
    public static let expectedMagic = Data("SDBAS16K".utf8)
    public static let expectedVersion: UInt32 = 1
    public static let headerSize = 64
    public static let maxFileBytes = 4 * 1024 * 1024
    public static let bundledSHA256 = "c0df66830fe5791b62c423ca5373241c2f3e40d3bf2e234d1e11361a2ec4d9e9"

    public enum LoadError: Error, LocalizedError, Equatable {
        case resourceMissing
        case fileTooLarge(Int)
        case truncated(Int)
        case invalidMagic
        case unsupportedVersion(UInt32)
        case invalidGeometry
        case fileSHA256Mismatch(expected: String, actual: String)
        case payloadSHA256Mismatch(expected: String, actual: String)
        case invalidConceptIndex

        public var errorDescription: String? {
            switch self {
            case .resourceMissing: return "Bundled canonical_basis_16k.bin resource not found"
            case .fileTooLarge(let n): return "Canonical basis exceeds max size (\(n) B)"
            case .truncated(let n): return "Canonical basis truncated (\(n) B)"
            case .invalidMagic: return "Invalid SDBAS16K magic"
            case .unsupportedVersion(let v): return "Unsupported SDBAS16K version \(v)"
            case .invalidGeometry: return "Invalid SDBAS16K tensor geometry"
            case .fileSHA256Mismatch(let e, let a): return "File SHA-256 mismatch: expected \(e), got \(a)"
            case .payloadSHA256Mismatch(let e, let a): return "Payload SHA-256 mismatch: expected \(e), got \(a)"
            case .invalidConceptIndex: return "Malformed SDBAS16K concept index JSON"
            }
        }
    }

    public let version: Int
    public let dim: Int
    public let projDim: Int
    public let levels: Int
    public let codebookSize: Int
    public let numConcepts: Int
    public let subDim: Int
    public let fileSHA256: String
    public let payloadSHA256: String
    /// Flat ``dim * 4`` slot indices in ``0..<projDim``.
    public let projSlots: [UInt8]
    /// Flat ``dim * 4`` signs in ``{-1.0, +1.0}``.
    public let projSigns: [Float]
    /// Flat ``levels * 2 * codebookSize * subDim`` float32 centroids.
    public let codebooks: [Float]
    /// Precomputed squared L2 norms for each centroid (``levels * 2 * codebookSize``).
    public let codebookNormSq: [Float]
    /// Bit-packed ``numConcepts * (dim / 8)`` canonical concept vectors (LSB-first bitorder).
    public let conceptVectorsPacked: Data
    public let concepts: [CanonicalConcept]

    /// URL of the frozen ``canonical_basis_16k.bin`` bundled inside ``SecDogieLife``.
    public static var bundledURL: URL? {
        Bundle.module.url(forResource: "canonical_basis_16k", withExtension: "bin")
    }

    /// Load the frozen canonical basis bundled inside ``SecDogieLife``.
    public static func loadBundled(verifySHA256: Bool = true) throws -> CanonicalBasis16K {
        guard let url = bundledURL else {
            throw LoadError.resourceMissing
        }
        return try load(from: url, expectedSHA256: verifySHA256 ? bundledSHA256 : "")
    }

    /// Load and SHA-256 verify ``canonical_basis_16k.bin`` from any file URL.
    public static func load(from url: URL, expectedSHA256: String = "") throws -> CanonicalBasis16K {
        let raw = try Data(contentsOf: url, options: .mappedIfSafe)
        return try parse(raw, expectedSHA256: expectedSHA256)
    }

    public static func parse(_ raw: Data, expectedSHA256: String = "") throws -> CanonicalBasis16K {
        guard raw.count <= maxFileBytes else { throw LoadError.fileTooLarge(raw.count) }
        guard raw.count >= headerSize else { throw LoadError.truncated(raw.count) }

        let fileDigest = SHA256.hash(data: raw).map { String(format: "%02x", $0) }.joined()
        let want = expectedSHA256.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !want.isEmpty && fileDigest != want {
            throw LoadError.fileSHA256Mismatch(expected: want, actual: fileDigest)
        }

        let base = raw.startIndex
        guard Data(raw[base..<(base + 8)]) == expectedMagic else {
            throw LoadError.invalidMagic
        }

        @inline(__always)
        func readU32(_ rel: Int) -> UInt32 {
            let p = base + rel
            return UInt32(raw[p])
                | (UInt32(raw[p + 1]) << 8)
                | (UInt32(raw[p + 2]) << 16)
                | (UInt32(raw[p + 3]) << 24)
        }

        let version = readU32(8)
        guard version == expectedVersion else { throw LoadError.unsupportedVersion(version) }
        let dim = Int(readU32(12))
        let projDim = Int(readU32(16))
        let levels = Int(readU32(20))
        let codebookSize = Int(readU32(24))
        let numConcepts = Int(readU32(28))
        guard dim > 0, dim % 8 == 0, projDim > 0, levels == 8, projDim % levels == 0, codebookSize > 0 else {
            throw LoadError.invalidGeometry
        }

        let hdrPayloadSHA = raw[(base + 32)..<(base + 64)].map { String(format: "%02x", $0) }.joined()
        let payload = raw[(base + headerSize)..<raw.endIndex]
        let actualPayloadSHA = SHA256.hash(data: payload).map { String(format: "%02x", $0) }.joined()
        guard actualPayloadSHA == hdrPayloadSHA else {
            throw LoadError.payloadSHA256Mismatch(expected: hdrPayloadSHA, actual: actualPayloadSHA)
        }

        let subDim = projDim / levels
        let slotsN = dim * 4
        let signsN = dim * 4
        let booksElems = levels * 2 * codebookSize * subDim
        let booksN = booksElems * 4
        let packedN = numConcepts * (dim / 8)
        let minPayload = slotsN + signsN + booksN + packedN + 4
        guard payload.count >= minPayload else {
            throw LoadError.truncated(raw.count)
        }

        var off = payload.startIndex
        let projSlots = Array(raw[off..<(off + slotsN)])
        off += slotsN

        var projSigns = [Float](repeating: 0, count: signsN)
        for i in 0..<signsN {
            projSigns[i] = Float(Int8(bitPattern: raw[off + i]))
        }
        off += signsN

        var codebooks = [Float](repeating: 0, count: booksElems)
        for i in 0..<booksElems {
            let p = off + i * 4
            let bits = UInt32(raw[p])
                | (UInt32(raw[p + 1]) << 8)
                | (UInt32(raw[p + 2]) << 16)
                | (UInt32(raw[p + 3]) << 24)
            codebooks[i] = Float(bitPattern: bits)
        }
        off += booksN

        let totalCentroids = levels * 2 * codebookSize
        var normSq = [Float](repeating: 0, count: totalCentroids)
        for c in 0..<totalCentroids {
            let cOff = c * subDim
            var acc: Float = 0
            for d in 0..<subDim {
                let v = codebooks[cOff + d]
                acc += v * v
            }
            normSq[c] = acc
        }

        let conceptPacked = Data(raw[off..<(off + packedN)])
        off += packedN

        let jsonLen = Int(
            UInt32(raw[off])
            | (UInt32(raw[off + 1]) << 8)
            | (UInt32(raw[off + 2]) << 16)
            | (UInt32(raw[off + 3]) << 24)
        )
        off += 4
        guard off + jsonLen == raw.endIndex else {
            throw LoadError.invalidConceptIndex
        }
        let jsonSlice = Data(raw[off..<(off + jsonLen)])
        let concepts: [CanonicalConcept]
        do {
            concepts = try JSONDecoder().decode([CanonicalConcept].self, from: jsonSlice)
        } catch {
            throw LoadError.invalidConceptIndex
        }
        guard concepts.count == numConcepts else {
            throw LoadError.invalidConceptIndex
        }

        return CanonicalBasis16K(
            version: Int(version),
            dim: dim,
            projDim: projDim,
            levels: levels,
            codebookSize: codebookSize,
            numConcepts: numConcepts,
            subDim: subDim,
            fileSHA256: fileDigest,
            payloadSHA256: actualPayloadSHA,
            projSlots: projSlots,
            projSigns: projSigns,
            codebooks: codebooks,
            codebookNormSq: normSq,
            conceptVectorsPacked: conceptPacked,
            concepts: concepts
        )
    }

    /// Unpack bit-packed canonical concept row ``index`` into bipolar ``{-1.0, +1.0}`` floats (LSB-first).
    public func unpackConceptBipolar(at index: Int) -> [Float] {
        guard index >= 0 && index < numConcepts else { return [] }
        let rowBytes = dim / 8
        let start = index * rowBytes
        var out = [Float](repeating: -1.0, count: dim)
        for b in 0..<rowBytes {
            let byte = conceptVectorsPacked[start + b]
            let base = b * 8
            for k in 0..<8 {
                if (byte & (1 << k)) != 0 {
                    out[base + k] = 1.0
                }
            }
        }
        return out
    }
}

/// Pure-Swift tokenizer matching Python ``citadel/cortex/ternary_core.py:_tokenize_coord`` exactly.
public func secdogieTokenizeCoord(_ text: String) -> [String] {
    var tokens: [String] = []
    var buf = ""

    @inline(__always)
    func flush() {
        if !buf.isEmpty {
            tokens.append(buf.lowercased())
            buf.removeAll(keepingCapacity: true)
        }
    }

    for scalar in text.unicodeScalars {
        let v = scalar.value
        if (0x4E00...0x9FFF).contains(v) || (0x3400...0x4DBF).contains(v) {
            flush()
            tokens.append(String(scalar))
        } else if scalar == "_" || scalar.properties.isAlphabetic || scalar.properties.numericType != nil {
            buf.unicodeScalars.append(scalar)
        } else {
            flush()
        }
    }
    flush()
    return tokens
}

/// Bit-exact 8-level Residual Vector Quantizer over the frozen 16,384-dim canonical basis.
/// Uses Apple ``Accelerate`` (``vDSP``) vector primitives for sub-millisecond iOS encoding.
public final class RVQ16KQuantizerSwift: Sendable {
    public let basis: CanonicalBasis16K
    private static let rvqPerson = Data("sd-rvq64".utf8)
    private static let seedPerson = Data("sd-seed".utf8)

    public init(basis: CanonicalBasis16K) {
        self.basis = basis
    }

    public static func loadBundled(verifySHA256: Bool = true) throws -> RVQ16KQuantizerSwift {
        RVQ16KQuantizerSwift(basis: try CanonicalBasis16K.loadBundled(verifySHA256: verifySHA256))
    }

    @inline(__always)
    public static func l2Norm(_ v: [Float]) -> Float {
        #if canImport(Accelerate)
        var sumSq: Float = 0
        vDSP_svesq(v, 1, &sumSq, vDSP_Length(v.count))
        return sqrtf(sumSq)
        #else
        var sumSq: Float = 0
        for x in v { sumSq += x * x }
        return sqrtf(sumSq)
        #endif
    }

    @inline(__always)
    public static func dot(_ a: [Float], _ b: [Float]) -> Float {
        let n = min(a.count, b.count)
        guard n > 0 else { return 0 }
        #if canImport(Accelerate)
        var result: Float = 0
        vDSP_dotpr(a, 1, b, 1, &result, vDSP_Length(n))
        return result
        #else
        var result: Float = 0
        for i in 0..<n { result += a[i] * b[i] }
        return result
        #endif
    }

    @inline(__always)
    public static func cosine(_ a: [Float], _ b: [Float]) -> Float {
        let na = l2Norm(a)
        let nb = l2Norm(b)
        guard na > 1e-8 && nb > 1e-8 else { return 0 }
        return dot(a, b) / (na * nb)
    }

    /// Normalize vector in-place if ``norm > threshold``.
    @inline(__always)
    private static func normalize(_ v: inout [Float], threshold: Float = 1e-6) {
        let n = l2Norm(v)
        guard n > threshold else { return }
        #if canImport(Accelerate)
        var inv = 1.0 / n
        vDSP_vsmul(v, 1, &inv, &v, 1, vDSP_Length(v.count))
        #else
        let inv = 1.0 / n
        for i in 0..<v.count { v[i] *= inv }
        #endif
    }

    /// Project sparse 16,384-dim active indices into a unit-normalized ``projDim`` vector.
    public func projectSparse16K(_ activeIndices: [Int]) -> [Float] {
        var vec = [Float](repeating: 0, count: basis.projDim)
        for idx in activeIndices where idx >= 0 && idx < basis.dim {
            let base = idx * 4
            for k in 0..<4 {
                let slot = Int(basis.projSlots[base + k])
                if slot < basis.projDim {
                    vec[slot] += basis.projSigns[base + k]
                }
            }
        }
        Self.normalize(&vec, threshold: 1e-6)
        return vec
    }

    /// Project text via balanced Rademacher BLAKE2b hashing (matches Python ``project_text_16k``).
    public func projectText16K(_ text: String) -> [Float] {
        let toks = secdogieTokenizeCoord(text)
        guard !toks.isEmpty else {
            return [Float](repeating: 0, count: basis.projDim)
        }
        var counts: [String: Int] = [:]
        var order: [String] = []
        counts.reserveCapacity(toks.count * 2)
        for tok in toks {
            if counts[tok] == nil { order.append(tok) }
            counts[tok, default: 0] += 1
            if tok.count >= 6 && tok.unicodeScalars.allSatisfy({ $0.value < 128 }) {
                let stem = "stem:\(tok.prefix(5))"
                if counts[stem] == nil { order.append(stem) }
                counts[stem, default: 0] += 1
            }
        }
        var vec = [Float](repeating: 0, count: basis.projDim)
        let nBytes = (basis.projDim + 7) / 8
        for tok in order {
            let tf = counts[tok] ?? 1
            let firstVal = tok.unicodeScalars.first?.value ?? 0
            let baseW: Double = (tok.count >= 4 || firstVal > 127) ? 1.6 : 0.35
            let w = Float(baseW * (1.0 + log(Double(tf))))
            let digest = Blake2b.hash(Data(tok.utf8), digestSize: nBytes, personalization: Self.rvqPerson)
            for bIdx in 0..<nBytes {
                let byte = digest[bIdx]
                let base = bIdx * 8
                for k in 0..<8 {
                    let dimIdx = base + k
                    if dimIdx >= basis.projDim { break }
                    vec[dimIdx] += ((byte & (1 << k)) != 0 ? 1.0 : -1.0) * w
                }
            }
        }
        Self.normalize(&vec, threshold: 1e-6)
        return vec
    }

    /// 8 subspaces x 2-stage greedy RVQ -> 8 ``UInt16`` codes (16 bytes).
    public func encodeVector(_ vec: [Float]) -> [UInt16] {
        let subDim = basis.subDim
        let cbSize = basis.codebookSize
        var codes = [UInt16](repeating: 0, count: basis.levels)
        var chunk = [Float](repeating: 0, count: subDim)
        var rem = [Float](repeating: 0, count: subDim)

        basis.codebooks.withUnsafeBufferPointer { cbBuf in
            guard let cbPtr = cbBuf.baseAddress else { return }
            for sub in 0..<basis.levels {
                let vOff = sub * subDim
                for d in 0..<subDim {
                    chunk[d] = (vOff + d < vec.count) ? vec[vOff + d] : 0
                }
                // Stage 0: coarse centroid
                let s0BaseCentroid = (sub * 2) * cbSize
                var best0 = 0
                var bestDist0 = Float.infinity
                for c in 0..<cbSize {
                    let rowPtr = cbPtr + (s0BaseCentroid + c) * subDim
                    var dp: Float = 0
                    #if canImport(Accelerate)
                    vDSP_dotpr(rowPtr, 1, chunk, 1, &dp, vDSP_Length(subDim))
                    #else
                    for d in 0..<subDim { dp += rowPtr[d] * chunk[d] }
                    #endif
                    let dist = basis.codebookNormSq[s0BaseCentroid + c] - 2.0 * dp
                    if dist < bestDist0 {
                        bestDist0 = dist
                        best0 = c
                    }
                }
                let chosen0Ptr = cbPtr + (s0BaseCentroid + best0) * subDim
                for d in 0..<subDim {
                    rem[d] = chunk[d] - chosen0Ptr[d]
                }

                // Stage 1: fine residual centroid
                let s1BaseCentroid = (sub * 2 + 1) * cbSize
                var best1 = 0
                var bestDist1 = Float.infinity
                for c in 0..<cbSize {
                    let rowPtr = cbPtr + (s1BaseCentroid + c) * subDim
                    var dp: Float = 0
                    #if canImport(Accelerate)
                    vDSP_dotpr(rowPtr, 1, rem, 1, &dp, vDSP_Length(subDim))
                    #else
                    for d in 0..<subDim { dp += rowPtr[d] * rem[d] }
                    #endif
                    let dist = basis.codebookNormSq[s1BaseCentroid + c] - 2.0 * dp
                    if dist < bestDist1 {
                        bestDist1 = dist
                        best1 = c
                    }
                }
                codes[sub] = UInt16(((best0 & 0xFF) << 8) | (best1 & 0xFF))
            }
        }
        return codes
    }

    public func encodeSparse16K(_ activeIndices: [Int]) -> [UInt16] {
        encodeVector(projectSparse16K(activeIndices))
    }

    /// Reconstruct unit-normalized semantic vector by summing coarse + fine residual centroids.
    public func decodeCodes(_ codes: [UInt16]) -> [Float] {
        let subDim = basis.subDim
        let cbSize = basis.codebookSize
        var out = [Float](repeating: 0, count: basis.projDim)
        guard codes.count == basis.levels else { return out }
        for sub in 0..<basis.levels {
            let packed = Int(codes[sub])
            let c0 = ((packed >> 8) & 0xFF) % cbSize
            let c1 = (packed & 0xFF) % cbSize
            let p0 = ((sub * 2) * cbSize + c0) * subDim
            let p1 = ((sub * 2 + 1) * cbSize + c1) * subDim
            let vOff = sub * subDim
            for d in 0..<subDim {
                out[vOff + d] = basis.codebooks[p0 + d] + basis.codebooks[p1 + d]
            }
        }
        Self.normalize(&out, threshold: 1e-6)
        return out
    }

    /// Encode arbitrary text into a bit-exact 30-byte ``HippocampalAnchor30B``.
    public func encodeText(
        _ text: String,
        modality: UInt8 = HippocampalAnchor30B.modalityEpisode,
        confidence: UInt8 = 12,
        consolidation: UInt8 = 1,
        hlcTick: UInt32 = 0,
        logicalCounter: UInt8 = 0,
        parentTag: UInt8 = 0,
        snapshotVer: UInt16 = 1,
        corticalBoost: [Float]? = nil
    ) throws -> HippocampalAnchor30B {
        var vec = projectText16K(text)
        if let boost = corticalBoost, boost.count == vec.count {
            for i in 0..<vec.count {
                vec[i] = 0.55 * vec[i] + 0.45 * boost[i]
            }
            Self.normalize(&vec, threshold: 1e-6)
        }
        let codes = encodeVector(vec)
        let seedBytes = Blake2b.hash(Data(text.utf8), digestSize: 2, personalization: Self.seedPerson)
        let actSeed = UInt16(seedBytes[0]) | (UInt16(seedBytes[1]) << 8)
        return try HippocampalAnchor30B(
            headerFlags: HippocampalAnchor30B.packHeaderFlags(
                version: HippocampalAnchor30B.formatVersion,
                modality: modality,
                confidence: confidence,
                consolidation: consolidation
            ),
            rvqCodes: codes,
            causalEpoch: HippocampalAnchor30B.packCausalEpoch6B(
                hlcTick: hlcTick,
                logicalCounter: logicalCounter,
                parentTag: parentTag
            ),
            snapshotVer: snapshotVer,
            activationSeed: actSeed
        )
    }
}
