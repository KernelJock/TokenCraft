// swift-tools-version: 5.9

import PackageDescription

let package = Package(
    name: "TokenCraftHUD",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "TokenCraftHUD", targets: ["TokenCraftHUD"]),
    ],
    targets: [
        .executableTarget(
            name: "TokenCraftHUD",
            path: "Sources"
        )
    ]
)
