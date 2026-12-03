import XCTest
@testable import SecDogieLife

final class SecDogieLifeTests: XCTestCase {
    func testAnchor30BRoundTripAndCRCFailClosed() throws {
        let epoch = Data([0x00, 0x00, 0x10, 0x20, 0x05, 0xAB])
        let anc = try HippocampalAnchor30B(
            headerFlags: 0x13C5,
            rvqCodes: [1, 2, 3, 4, 5, 6, 7, 8],
            causalEpoch: epoch,
            snapshotVer: 2,
            activationSeed: 0xBEEF
        )
        let bytes = anc.toData()
        XCTAssertEqual(bytes.count, 30)

        let decoded = try HippocampalAnchor30B.fromData(bytes)
        XCTAssertEqual(decoded, anc)

        var bad = bytes
        bad[10] ^= 0x01
        XCTAssertThrowsError(try HippocampalAnchor30B.fromData(bad))
    }

    func testSilentAPNsRateLimitMaxThreePerHour() {
        let coord = LifeBackgroundCoordinator()
        let base = Date(timeIntervalSince1970: 1_740_000_000)
        XCTAssertTrue(coord.acceptSilentPushWake(now: base))
        XCTAssertTrue(coord.acceptSilentPushWake(now: base.addingTimeInterval(60)))
        XCTAssertTrue(coord.acceptSilentPushWake(now: base.addingTimeInterval(120)))
        // 4th wake within 1 hour must be refused to honor Apple APNs guidelines
        XCTAssertFalse(coord.acceptSilentPushWake(now: base.addingTimeInterval(180)))
        // After 1 hour window expires, wake is allowed again
        XCTAssertTrue(coord.acceptSilentPushWake(now: base.addingTimeInterval(3601)))
    }

    func testDeltaSlabMergeDeduplicationSyntheticSleepAndProactiveStream() throws {
        let coord = LifeBackgroundCoordinator()
        let a1 = try HippocampalAnchor30B(
            headerFlags: 0x13C5,
            rvqCodes: [1, 2, 3, 4, 5, 6, 7, 8],
            causalEpoch: Data([0x00, 0x00, 0x01, 0x02, 0x03, 0x04]),
            snapshotVer: 2,
            activationSeed: 0x1111
        )
        let a2 = try HippocampalAnchor30B(
            headerFlags: 0x13C6,
            rvqCodes: [9, 10, 11, 12, 13, 14, 15, 16],
            causalEpoch: Data([0x00, 0x00, 0x01, 0x02, 0x03, 0x05]),
            snapshotVer: 2,
            activationSeed: 0x2222
        )
        var slab = Data()
        slab.append(a1.toData())
        slab.append(a2.toData())
        slab.append(a1.toData())  // duplicate -> must be skipped idempotently

        XCTAssertEqual(coord.mergeDeltaSlab(slab), 2)
        XCTAssertEqual(coord.mergeDeltaSlab(slab), 0)
        XCTAssertEqual(coord.runSyntheticSleepPass(), 2)
        XCTAssertEqual(coord.currentMode, .syntheticSleep)

        coord.enqueueProactiveUtterance(
            ProactiveUtteranceItem(
                id: "ev-1",
                provenance: "Node 4 离线合并 · +2×30B",
                text: "已无冲突合流 2 条离线 30B 锚点。",
                surpriseScore: 0.78
            )
        )
        XCTAssertEqual(coord.proactiveStream.count, 1)
        XCTAssertEqual(coord.proactiveStream.first?.id, "ev-1")
    }
}
