// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "SecDogieLife",
    platforms: [
        .iOS(.v17),
        .macOS(.v14),
    ],
    products: [
        .library(
            name: "SecDogieLife",
            targets: ["SecDogieLife"]
        ),
    ],
    targets: [
        .target(
            name: "SecDogieLife",
            path: "Sources/SecDogieLife",
            resources: [
                .copy("Resources/canonical_basis_16k.bin"),
            ]
        ),
        .testTarget(
            name: "SecDogieLifeTests",
            dependencies: ["SecDogieLife"],
            path: "Tests/SecDogieLifeTests",
            resources: [
                .copy("Resources/golden_v2.sdmem"),
            ]
        ),
    ]
)
