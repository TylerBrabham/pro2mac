// swift-tools-version: 6.0

import PackageDescription

let package = Package(
    name: "Switch2OpenEmuBridge",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "switch2-openemu-bridge", targets: ["Switch2OpenEmuBridge"])
    ],
    targets: [
        .executableTarget(
            name: "Switch2OpenEmuBridge",
            linkerSettings: [
                .linkedFramework("CoreBluetooth"),
                .linkedFramework("IOKit")
            ]
        )
    ]
)
