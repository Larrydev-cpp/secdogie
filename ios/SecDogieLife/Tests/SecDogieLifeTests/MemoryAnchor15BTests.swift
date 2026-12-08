import XCTest
@testable import SecDogieLife

final class MemoryAnchor15BTests: XCTestCase {
    func testAnchor15BMatchesPythonGoldenWireVectorAndCRCFailClosed() throws {
        let pid = MemoryAnchor15B.computePrimitiveId32B(plateId: 7, primitiveKey: "golomb")
        let res = MemoryAnchor15B.computeResidual5B("n=7")

        XCTAssertEqual(pid, 2_299_928_195)
        XCTAssertEqual(res.map { String(format: "%02x", $0) }.joined(), "58e85a731a")

        let anchor = try MemoryAnchor15B(
            plateId: 7,
            conceptPrimitiveId: pid,
            sparseResidualSlot: res,
            decayWeight: 220,
            timeBucket: 5
        )
        let wire = anchor.toData()
        XCTAssertEqual(wire.count, 15)
        XCTAssertEqual(anchor.toHex(), "0700831e168958e85a731adc05f0e2")

        let decoded = try MemoryAnchor15B.fromHex("0700831e168958e85a731adc05f0e2")
        XCTAssertEqual(decoded, anchor)

        // Single bit flip must fail closed on CRC-16-CCITT
        var tampered = wire
        tampered[4] ^= 0x01
        XCTAssertThrowsError(try MemoryAnchor15B.fromData(tampered))
    }

    func testAnchor15BInteropWithLegacy30B() throws {
        let anchor15 = MemoryAnchor15B.mint(
            plateId: 42,
            primitiveKey: "hyperdimensional",
            noveltyMaterial: "coordinate_plate_v4",
            decayWeight: 204,
            timeBucket: 12
        )
        let legacy30 = anchor15.toLegacy30B()
        XCTAssertEqual(legacy30.toData().count, 30)

        let roundTripped = MemoryAnchor15B.fromLegacy30B(legacy30)
        XCTAssertEqual(roundTripped.plateId, anchor15.plateId)
        XCTAssertEqual(roundTripped.conceptPrimitiveId, anchor15.conceptPrimitiveId)
        XCTAssertEqual(roundTripped.sparseResidualSlot, anchor15.sparseResidualSlot)
    }

    func testRufaAnchor15BCacheDecayPrunesTrivialAndReinforcesVerified() throws {
        let tmpDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("rufa-15b-cache-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: tmpDir) }

        let cache = RufaAnchor15BCache(directory: tmpDir)

        // Trivial, highly derivable memory with low initial weight -> should be pruned on decay
        let trivial = MemoryAnchor15B.mint(
            plateId: 1,
            primitiveKey: "trivial",
            noveltyMaterial: "boilerplate",
            decayWeight: 48,
            timeBucket: 0
        )
        cache.upsert(DecayAnchorRecord15B(
            anchor: trivial,
            surpriseScore: 0.05,
            derivabilityScore: 0.96,
            machineVerified: false
        ))

        // Machine-verified discovery -> must be reinforced & protected against decay
        let verified = MemoryAnchor15B.mint(
            plateId: 2,
            primitiveKey: "theorem",
            noveltyMaterial: "ed25519_allowlist",
            decayWeight: 180,
            timeBucket: 0
        )
        cache.upsert(DecayAnchorRecord15B(
            anchor: verified,
            surpriseScore: 0.92,
            derivabilityScore: 0.10,
            machineVerified: true
        ))

        let report = cache.runDecaySweep(currentBucket: 24)
        XCTAssertEqual(report.prunedCount, 1)
        XCTAssertEqual(report.reinforcedCount, 1)
        XCTAssertEqual(report.activeCount, 1)
        XCTAssertEqual(report.slabBytes15B, 15)
        XCTAssertEqual(report.legacy30BEquivalentBytes, 30)

        // Reload from sandbox slab verifies cold persistence
        let reloaded = RufaAnchor15BCache(directory: tmpDir)
        XCTAssertEqual(reloaded.count, 1)
        XCTAssertEqual(reloaded.allAnchors().first?.plateId, 2)
        XCTAssertGreaterThan(reloaded.allAnchors().first?.decayWeight ?? 0, 180)
    }
}
