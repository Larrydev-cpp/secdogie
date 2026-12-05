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
        XCTAssertFalse(coord.acceptSilentPushWake(now: base.addingTimeInterval(180)))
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
        slab.append(a1.toData())  // duplicate -> skipped idempotently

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

    func testBlake2bPythonGoldenVectors() {
        XCTAssertEqual(
            Blake2b.hashHex(Data("abc".utf8), digestSize: 64),
            "ba80a53f981c4d0d6a2797b69f12f6e94c212f14685ac4b74b12bb6fdbffa2d17d87c5392aab792dc252d5de4533cc9518d38aa8dbf1925ab92386edd4009923"
        )
        XCTAssertEqual(
            Blake2b.hashHex(Data("hyperdimensional".utf8), digestSize: 8, personalization: "sd-rvq64"),
            "9395e40565001d22"
        )
        XCTAssertEqual(
            Blake2b.hashHex(Data("SecDogie 16K basis".utf8), digestSize: 2, personalization: "sd-seed"),
            "b19e"
        )
        XCTAssertEqual(
            Blake2b.hashHex(Data("quantum".utf8), digestSize: 16, personalization: "sd-pkkey"),
            "85939b438ab898b57cae0b1bab792233"
        )
        XCTAssertEqual(
            Blake2b.hashHex(Data("海马体".utf8), digestSize: 8, personalization: "sd-rvq64"),
            "4d5455917fd621ca"
        )
    }

    func testCanonicalBasisBundledSHA256AndBitExactPythonAnchors() throws {
        let basis = try CanonicalBasis16K.loadBundled(verifySHA256: true)
        XCTAssertEqual(basis.fileSHA256, "c0df66830fe5791b62c423ca5373241c2f3e40d3bf2e234d1e11361a2ec4d9e9")
        XCTAssertEqual(basis.payloadSHA256, "65093724709532c72897ba714393521117e2621eed00fddee79beeaa039fa203")
        XCTAssertEqual(basis.dim, 16_384)
        XCTAssertEqual(basis.projDim, 64)
        XCTAssertEqual(basis.levels, 8)
        XCTAssertEqual(basis.codebookSize, 256)
        XCTAssertEqual(basis.numConcepts, 256)
        XCTAssertEqual(basis.concepts.first?.id, "stem:energy_conservation")
        XCTAssertEqual(basis.concepts.first?.domain, "stem")

        let q = RVQ16KQuantizerSwift(basis: basis)

        // Sparse 16K projection & RVQ parity
        XCTAssertEqual(
            q.encodeSparse16K([3, 127, 512, 4096, 8191, 16383]),
            [15276, 42299, 39407, 59531, 9676, 53126, 62566, 65038]
        )

        // 3 full bit-exact 30-byte Python golden HippocampalAnchors
        let a1 = try q.encodeText(
            "hyperdimensional kanerva memory",
            modality: 0, confidence: 12, consolidation: 1,
            hlcTick: 1_740_000_100, logicalCounter: 3, parentTag: 42, snapshotVer: 1
        )
        XCTAssertEqual(a1.rvqCodes, [12320, 9685, 56398, 16314, 38196, 28868, 17402, 60559])
        XCTAssertEqual(a1.hexString(), "c1102030d5254edcba3f3495c470fa438fec67b64b64032a01003317171b")
        XCTAssertEqual(a1.digestHex(), "aa5ce9a20e0729c8")

        let a2 = try q.encodeText(
            "海马体 30B anchor verification test_v2",
            modality: 0, confidence: 12, consolidation: 1,
            hlcTick: 1_740_000_200, logicalCounter: 7, parentTag: 15, snapshotVer: 2
        )
        XCTAssertEqual(a2.rvqCodes, [14329, 46096, 54974, 3799, 62192, 20995, 1635, 11387])
        XCTAssertEqual(a2.hexString(), "c110f93710b4bed6d70ef0f2035263067b2c67b64bc8070f020033f47c3a")
        XCTAssertEqual(a2.digestHex(), "01c0e05138562d21")

        let a3 = try q.encodeText(
            "zero pixel accessibility tree UIA invoke",
            modality: 0, confidence: 12, consolidation: 1,
            hlcTick: 1_740_000_300, logicalCounter: 1, parentTag: 9, snapshotVer: 3
        )
        XCTAssertEqual(a3.rvqCodes, [16487, 54774, 29017, 32793, 33124, 43238, 61644, 645])
        XCTAssertEqual(a3.hexString(), "c1106740f6d5597119806481e6a8ccf0850267b64c2c01090300a57210e1")
        XCTAssertEqual(a3.digestHex(), "ed1dc71f4e0a78a1")

        // Fail-closed on basis payload tampering
        let basisURL = try XCTUnwrap(Bundle.module.url(forResource: "canonical_basis_16k", withExtension: "bin"))
        var tampered = try Data(contentsOf: basisURL)
        tampered[128] ^= 0xFF
        XCTAssertThrowsError(try CanonicalBasis16K.parse(tampered))
    }

    func testMmapMemoryShardV2GoldenParityAndTamperFailClosed() throws {
        // 5-in-1 Base-3 packing golden vector
        let trits: [Int8] = [-1, 0, 1, 0, -1, 1, 1, 0, -1, 0, 0, 1, -1]
        let packed = MmapMemoryShardSwift.packTernary5in1(trits)
        XCTAssertEqual(packed.map { String(format: "%02x", $0) }.joined(), "ad3a15")
        XCTAssertEqual(MmapMemoryShardSwift.unpackTernary5in1(packed, count: trits.count), trits)

        // _hash_vec golden parity
        let hv = MmapMemoryShardSwift.hashVec("product key memory shard", dim: 16, salt: "sd-pkkey")
        let expectedHV: [Float] = [
            0.0, -0.147442, 0.294884, -0.147442, -0.147442, 0.442326, -0.294884, 0.147442,
            0.147442, -0.442326, -0.147442, 0.147442, 0.294884, 0.294884, -0.147442, 0.294884,
        ]
        XCTAssertEqual(hv.count, expectedHV.count)
        for i in 0..<expectedHV.count {
            XCTAssertEqual(hv[i], expectedHV[i], accuracy: 1e-4, "index \(i)")
        }

        // Golden Python-generated SDMEM001 v2 shard query parity
        let goldenURL = try XCTUnwrap(Bundle.module.url(forResource: "golden_v2", withExtension: "sdmem"))
        let goldenSHA = "a52798aea18fa01ee086206e090c0f17513b4ae8b5762c33f1ea1529f96dfd81"
        let shard = try MmapMemoryShardSwift(url: goldenURL, expectedSHA256: goldenSHA)
        XCTAssertEqual(shard.version, 2)
        XCTAssertEqual(shard.occupiedSlots, 6)
        XCTAssertEqual(shard.diskBytes, 2923)

        let r1 = shard.queryText("energy conservation thermodynamics", topK: 2, probeK: 4)
        XCTAssertEqual(r1.slotsScanned, 1)
        let h1 = try XCTUnwrap(r1.hits.first)
        XCTAssertEqual(h1.conceptId, "stem:energy")
        XCTAssertEqual(h1.slotId, 222)
        XCTAssertEqual(h1.similarity, 0.65983, accuracy: 1e-3)
        XCTAssertEqual(h1.metadata["summary"], "Energy conservation law")

        let r2 = shard.queryText("海马体 锚点同步", topK: 2, probeK: 4)
        XCTAssertEqual(r2.slotsScanned, 1)
        let h2 = try XCTUnwrap(r2.hits.first)
        XCTAssertEqual(h2.conceptId, "zh:coral")
        XCTAssertEqual(h2.slotId, 249)
        XCTAssertEqual(h2.similarity, 0.58174, accuracy: 1e-3)

        // Tamper detection fail-closed
        let tmpDir = FileManager.default.temporaryDirectory.appendingPathComponent("sdmem-test-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: tmpDir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: tmpDir) }
        var badData = try Data(contentsOf: goldenURL)
        badData[badData.count - 5] ^= 0x40
        let badURL = tmpDir.appendingPathComponent("tampered.sdmem")
        try badData.write(to: badURL)
        XCTAssertThrowsError(try MmapMemoryShardSwift(url: badURL, expectedSHA256: goldenSHA))

        // Atomic v2 writer round-trip
        let writtenURL = tmpDir.appendingPathComponent("local_ios.sdmem")
        let sha = try SDMEMShardWriter.writeV2(
            records: [
                SDMEMWriteRecord(
                    conceptId: "ios:coral",
                    keyText: "tidal coral offline anchor",
                    valueVec: MmapMemoryShardSwift.hashVec("coral offline", dim: 32, salt: "sd-val"),
                    metadata: ["summary": "Tidal Coral offline iOS anchor"]
                ),
            ],
            to: writtenURL
        )
        let reopened = try MmapMemoryShardSwift(url: writtenURL, expectedSHA256: sha)
        let rw = reopened.queryText("tidal coral offline anchor", topK: 1, probeK: 4)
        XCTAssertEqual(rw.hits.first?.conceptId, "ios:coral")
    }

    func testLocalBrainOfflineDialoguePPRPersistenceAndBGProcessingSleep() throws {
        let tmpDir = FileManager.default.temporaryDirectory.appendingPathComponent("sdbrain-test-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: tmpDir) }

        let goldenURL = try XCTUnwrap(Bundle.module.url(forResource: "golden_v2", withExtension: "sdmem"))
        let engine = try LocalBrainEngine(stateDirectory: tmpDir, nodeId: "iphone-test")
        try engine.mountShard(at: goldenURL)
        XCTAssertTrue(engine.did.hasPrefix("did:key:z"))

        let first = try engine.respondToDialogue("energy conservation thermodynamics", locale: "en")
        XCTAssertTrue(first.matchedShardConcepts.contains("stem:energy"))
        XCTAssertEqual(first.anchor.toData().count, 30)

        // Build 2-hop HippoRAG chain: coral -> reef -> tide
        _ = try engine.respondToDialogue("coral reef ecosystem", locale: "en")
        _ = try engine.respondToDialogue("reef tide rhythm", locale: "en")
        let ppr = engine.runHippoRAGPPR(seedTokens: ["coral"], topK: 5)
        XCTAssertTrue(ppr.contains(where: { $0.token == "reef" || $0.token == "tide" }))

        let snapBefore = engine.snapshot()
        XCTAssertEqual(snapBefore.anchorCount, 3)
        XCTAssertEqual(snapBefore.dialogueHistory.count, 6)

        // BGProcessingTask offline Synthetic Sleep via LifeBackgroundCoordinator
        let coord = LifeBackgroundCoordinator(brain: engine)
        let reviewed = coord.runSyntheticSleepPass()
        XCTAssertEqual(reviewed, 4)
        XCTAssertEqual(coord.currentMode, .syntheticSleep)

        // Cold restart reload into a brand-new LocalBrainEngine instance
        let reloaded = try LocalBrainEngine(stateDirectory: tmpDir, nodeId: "iphone-test")
        let snapAfter = reloaded.snapshot()
        XCTAssertEqual(snapAfter.did, snapBefore.did)
        XCTAssertEqual(snapAfter.anchorCount, 4)
        XCTAssertEqual(snapAfter.sleepCycles, 1)
        XCTAssertEqual(snapAfter.worldModelVer, 2)
        XCTAssertEqual(snapAfter.dialogueHistory.count, 7)

        // Idempotent slab merge returns 0 duplicates
        let slab = engine.exportAnchorSlab()
        XCTAssertEqual(slab.count, 4 * 30)
        XCTAssertEqual(reloaded.mergeAnchorSlab(slab), 0)
    }
}
