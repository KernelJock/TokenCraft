// swift-tools-version: 5.9

import PackageDescription

let package = Package(
    name: "TokenWhackHUD",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "TokenWhackHUD", targets: ["TokenWhackHUD"]),
    ],
    targets: [
        .executableTarget(
            name: "TokenWhackHUD",
            path: "Sources",
            resources: [
                .process("HUD/Resources")
            ]
        )
    ]
)
