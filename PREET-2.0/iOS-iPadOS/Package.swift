// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "PreetCompanionIOS",
    platforms: [.iOS(.v17)],
    products: [
        .library(name: "PreetCompanion", targets: ["PreetCompanion"])
    ],
    targets: [
        .target(
            name: "PreetCompanion",
            path: "PreetCompanion"
        )
    ]
)
