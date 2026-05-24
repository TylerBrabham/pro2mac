import Foundation
import IOKit.hid
import IOKit.hidsystem

struct GamepadReport {
    var buttons1: UInt8 = 0
    var buttons2: UInt8 = 0
    var hat: UInt8 = 8
    var leftX: UInt8 = 128
    var leftY: UInt8 = 128
    var rightX: UInt8 = 128
    var rightY: UInt8 = 128

    var bytes: [UInt8] {
        [buttons1, buttons2, hat, leftX, leftY, rightX, rightY, 0, 0, 0]
    }
}

final class VirtualGamepad {
    private let queue = DispatchQueue(label: "pro2mac.virtual-gamepad")
    private let device: IOHIDUserDevice

    private let reportDescriptor: [UInt8] = [
        0x05, 0x01,  // Usage Page (Generic Desktop)
        0x09, 0x05,  // Usage (Gamepad)
        0xA1, 0x01,  // Collection (Application)

        // 16 buttons
        0x05, 0x09,
        0x19, 0x01,
        0x29, 0x10,
        0x15, 0x00,
        0x25, 0x01,
        0x75, 0x01,
        0x95, 0x10,
        0x81, 0x02,

        // Hat switch, 8 directions plus null state.
        0x05, 0x01,
        0x09, 0x39,
        0x15, 0x00,
        0x25, 0x07,
        0x35, 0x00,
        0x46, 0x3B, 0x01,
        0x65, 0x14,
        0x75, 0x04,
        0x95, 0x01,
        0x81, 0x42,
        0x65, 0x00,
        0x75, 0x04,
        0x95, 0x01,
        0x81, 0x03,

        // Left X/Y, right X/Y.
        0x09, 0x30,
        0x09, 0x31,
        0x09, 0x32,
        0x09, 0x35,
        0x15, 0x00,
        0x26, 0xFF, 0x00,
        0x75, 0x08,
        0x95, 0x04,
        0x81, 0x02,

        0xC0
    ]

    init() throws {
        let properties: [String: Any] = [
            kIOHIDReportDescriptorKey: Data(reportDescriptor),
            kIOHIDVendorIDKey: 0x057E,
            kIOHIDProductIDKey: 0x2069,
            kIOHIDVersionNumberKey: 0x0001,
            kIOHIDManufacturerKey: "pro2mac",
            kIOHIDProductKey: "Switch 2 Pro Controller (Bridge)",
            kIOHIDTransportKey: "Bluetooth",
            kIOHIDPrimaryUsagePageKey: 0x01,
            kIOHIDPrimaryUsageKey: 0x05
        ]

        guard let created = IOHIDUserDeviceCreateWithProperties(
            kCFAllocatorDefault,
            properties as CFDictionary,
            0
        ) else {
            throw BridgeError.virtualHIDCreationFailed
        }

        device = created
        IOHIDUserDeviceSetDispatchQueue(device, queue)
        IOHIDUserDeviceActivate(device)
    }

    deinit {
        IOHIDUserDeviceCancel(device)
    }

    func send(_ report: GamepadReport) {
        let bytes = report.bytes
        let result = bytes.withUnsafeBufferPointer { buffer in
            IOHIDUserDeviceHandleReportWithTimeStamp(
                device,
                mach_absolute_time(),
                buffer.baseAddress!,
                buffer.count
            )
        }

        if result != kIOReturnSuccess {
            fputs("[hid] IOHIDUserDeviceHandleReportWithTimeStamp failed: \(result)\n", stderr)
        }
    }
}
