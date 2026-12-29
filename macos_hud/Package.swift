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
    dependencies: [
        .package(url: "https://github.com/stephenafrazzone/SQLite.swift.git", from: "0.15.0"),
    ],
    targets: [
        .executableTarget(
            name: "TokenCraftHUD",
            dependencies: [
                .product(name: "SQLite", package: "SQLite.swift"),
            ],
            path: "Sources"
        )
    ]
)
