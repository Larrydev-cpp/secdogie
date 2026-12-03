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
}
