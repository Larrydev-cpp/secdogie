import Foundation

/// Pure-Swift RFC 7693 BLAKE2b implementation supporting custom digest lengths (1...64)
/// and personalization strings (0...16 bytes) for bit-exact parity with Python ``hashlib.blake2b``.
public enum Blake2b {
    private static let iv: [UInt64] = [
        0x6a09e667f3bcc908, 0xbb67ae8584caa73b,
        0x3c6ef372fe94f82b, 0xa54ff53a5f1d36f1,
        0x510e527fade682d1, 0x9b05688c2b3e6c1f,
        0x1f83d9abfb41bd6b, 0x5be0cd19137e2179,
    ]

    private static let sigma: [[Int]] = [
        [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
        [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
        [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
        [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
        [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
        [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
        [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
        [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
        [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
        [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
    ]

    @inline(__always)
    private static func rotr64(_ x: UInt64, _ n: UInt64) -> UInt64 {
        (x >> n) | (x << (64 &- n))
    }

    @inline(__always)
    private static func mix(
        _ v: inout [UInt64],
        _ a: Int,
        _ b: Int,
        _ c: Int,
        _ d: Int,
        _ x: UInt64,
        _ y: UInt64
    ) {
        v[a] = v[a] &+ v[b] &+ x
        v[d] = rotr64(v[d] ^ v[a], 32)
        v[c] = v[c] &+ v[d]
        v[b] = rotr64(v[b] ^ v[c], 24)
        v[a] = v[a] &+ v[b] &+ y
        v[d] = rotr64(v[d] ^ v[a], 16)
        v[c] = v[c] &+ v[d]
        v[b] = rotr64(v[b] ^ v[c], 63)
    }

    @inline(__always)
    private static func loadLE64(_ bytes: [UInt8], offset: Int) -> UInt64 {
        var out: UInt64 = 0
        for i in 0..<8 {
            out |= UInt64(bytes[offset + i]) << UInt64(i * 8)
        }
        return out
    }

    private static func compress(
        _ h: inout [UInt64],
        block: [UInt8],
        t0: UInt64,
        t1: UInt64,
        isLast: Bool
    ) {
        var m = [UInt64](repeating: 0, count: 16)
        for i in 0..<16 {
            m[i] = loadLE64(block, offset: i * 8)
        }

        var v = [UInt64](repeating: 0, count: 16)
        for i in 0..<8 {
            v[i] = h[i]
            v[i + 8] = iv[i]
        }
        v[12] ^= t0
        v[13] ^= t1
        if isLast {
            v[14] = ~v[14]
        }

        for r in 0..<12 {
            let s = sigma[r % 10]
            mix(&v, 0, 4, 8, 12, m[s[0]], m[s[1]])
            mix(&v, 1, 5, 9, 13, m[s[2]], m[s[3]])
            mix(&v, 2, 6, 10, 14, m[s[4]], m[s[5]])
            mix(&v, 3, 7, 11, 15, m[s[6]], m[s[7]])
            mix(&v, 0, 5, 10, 15, m[s[8]], m[s[9]])
            mix(&v, 1, 6, 11, 12, m[s[10]], m[s[11]])
            mix(&v, 2, 7, 8, 13, m[s[12]], m[s[13]])
            mix(&v, 3, 4, 9, 14, m[s[14]], m[s[15]])
        }

        for i in 0..<8 {
            h[i] ^= v[i] ^ v[i + 8]
        }
    }

    /// Compute BLAKE2b digest of ``input``.
    /// - Parameters:
    ///   - input: Message bytes.
    ///   - digestSize: Output length in bytes (1...64, clamped if outside range).
    ///   - key: Optional MAC key (0...64 bytes).
    ///   - personalization: Optional personalization bytes (0...16 bytes).
    public static func hash(
        _ input: Data,
        digestSize: Int = 64,
        key: Data = Data(),
        personalization: Data = Data()
    ) -> Data {
        let outLen = max(1, min(64, digestSize))
        let keyBytes = Array(key.prefix(64))
        let personBytes = Array(personalization.prefix(16))

        var param = [UInt8](repeating: 0, count: 64)
        param[0] = UInt8(outLen)
        param[1] = UInt8(keyBytes.count)
        param[2] = 1  // fanout
        param[3] = 1  // depth
        for i in 0..<personBytes.count {
            param[48 + i] = personBytes[i]
        }

        var h = iv
        for i in 0..<8 {
            h[i] ^= loadLE64(param, offset: i * 8)
        }

        var buf = [UInt8](repeating: 0, count: 128)
        var bufLen = 0
        var t0: UInt64 = 0
        var t1: UInt64 = 0

        @inline(__always)
        func addCounter(_ inc: UInt64) {
            let (next, overflow) = t0.addingReportingOverflow(inc)
            t0 = next
            if overflow {
                t1 &+= 1
            }
        }

        if !keyBytes.isEmpty {
            for i in 0..<keyBytes.count {
                buf[i] = keyBytes[i]
            }
            bufLen = 128
        }

        let msg = Array(input)
        var pos = 0
        while pos < msg.count {
            if bufLen == 128 {
                addCounter(128)
                compress(&h, block: buf, t0: t0, t1: t1, isLast: false)
                bufLen = 0
            }
            let take = min(128 - bufLen, msg.count - pos)
            for i in 0..<take {
                buf[bufLen + i] = msg[pos + i]
            }
            bufLen += take
            pos += take
        }

        addCounter(UInt64(bufLen))
        if bufLen < 128 {
            for i in bufLen..<128 {
                buf[i] = 0
            }
        }
        compress(&h, block: buf, t0: t0, t1: t1, isLast: true)

        var out = Data(count: outLen)
        for i in 0..<outLen {
            out[i] = UInt8((h[i >> 3] >> UInt64((i & 7) * 8)) & 0xFF)
        }
        return out
    }

    public static func hashHex(
        _ input: Data,
        digestSize: Int = 64,
        personalization: String = ""
    ) -> String {
        let digest = hash(
            input,
            digestSize: digestSize,
            personalization: Data(personalization.utf8)
        )
        return digest.map { String(format: "%02x", $0) }.joined()
    }
}
