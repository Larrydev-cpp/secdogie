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
            path: "Sources/SecDogieLife"
        ),
        .testTarget(
            name: "SecDogieLifeTests",
            dependencies: ["SecDogieLife"],
            path: "Tests/SecDogieLifeTests"
        ),
    ]
)
