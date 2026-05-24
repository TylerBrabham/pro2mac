import Foundation

enum BridgeError: Error, CustomStringConvertible {
    case virtualHIDCreationFailed

    var description: String {
        switch self {
        case .virtualHIDCreationFailed:
            return """
            Failed to create IOHIDUserDevice.
            macOS may require the restricted com.apple.developer.hid.virtual.device entitlement for virtual HID devices.
            """
        }
    }
}

enum BridgeMode: String {
    case virtualGamepad
    case keyboard
}

struct Options {
    var nameFragment = "Pro Controller"
    var launchOpenEmu = true
    var dumpRaw = false
    var mode: BridgeMode = .virtualGamepad
    var scanTimeoutSeconds: TimeInterval = 20
}

func parseOptions() -> Options {
    var options = Options()
    var args = Array(CommandLine.arguments.dropFirst())

    while let arg = args.first {
        args.removeFirst()
        switch arg {
        case "--name-fragment":
            if let value = args.first {
                options.nameFragment = value
                args.removeFirst()
            }
        case "--no-launch":
            options.launchOpenEmu = false
        case "--dump-raw":
            options.dumpRaw = true
        case "--keyboard":
            options.mode = .keyboard
        case "--virtual-gamepad":
            options.mode = .virtualGamepad
        case "--scan-timeout":
            if let value = args.first, let seconds = TimeInterval(value) {
                options.scanTimeoutSeconds = seconds
                args.removeFirst()
            }
        case "--help", "-h":
            print("""
            Usage: switch2-openemu-bridge [options]

            Options:
              --name-fragment TEXT   BLE device name fragment to scan for. Default: Pro Controller
              --no-launch            Do not launch OpenEmu after bridge startup.
              --dump-raw             Print raw BLE input notifications.
              --keyboard             Send OpenEmu keyboard controls instead of creating a virtual gamepad.
              --virtual-gamepad       Create a virtual HID gamepad. Default, but requires Apple's restricted entitlement.
              --scan-timeout SECONDS  BLE scan timeout. Default: 20.
              --help                 Show this help.

            Put the controller in BLE advertising mode by holding the sync button near USB-C until LEDs flash.
            """)
            Foundation.exit(0)
        default:
            fputs("Unknown argument: \(arg)\n", stderr)
            Foundation.exit(2)
        }
    }

    return options
}

func launchOpenEmu() {
    let process = Process()
    process.executableURL = URL(fileURLWithPath: "/usr/bin/open")
    process.arguments = ["/Applications/OpenEmu.app"]
    do {
        try process.run()
        print("[openemu] Launched OpenEmu.")
    } catch {
        fputs("[openemu] Failed to launch OpenEmu: \(error.localizedDescription)\n", stderr)
    }
}

let options = parseOptions()

print("Switch 2 Pro Controller -> OpenEmu Bridge")
print("=========================================")
print("[mode] \(options.mode == .keyboard ? "BLE input -> keyboard events" : "BLE input -> IOHIDUserDevice virtual gamepad")")
print("[hint] Hold the controller sync button until player LEDs flash before starting, or restart this command after doing so.")

let gamepad: VirtualGamepad?
let keyboardBridge: KeyboardBridge?

switch options.mode {
case .virtualGamepad:
    do {
        gamepad = try VirtualGamepad()
        keyboardBridge = nil
        print("[hid] Created virtual gamepad: Switch 2 Pro Controller (Bridge)")
    } catch {
        fputs("[error] \(error)\n", stderr)
        fputs("[hint] Use --keyboard for the entitlement-free fallback.\n", stderr)
        Foundation.exit(1)
    }
case .keyboard:
    gamepad = nil
    keyboardBridge = KeyboardBridge()
    print("[keyboard] Using OpenEmu default keyboard bindings.")
    print("[keyboard] Grant Accessibility permission to this terminal/app if key events are blocked.")
}

if options.launchOpenEmu {
    launchOpenEmu()
}

let ble = BLEController(
    nameFragment: options.nameFragment,
    dumpRaw: options.dumpRaw,
    scanTimeoutSeconds: options.scanTimeoutSeconds
) { data in
    switch options.mode {
    case .virtualGamepad:
        guard let report = Switch2Parser.parseBLE(data) else {
            return
        }
        gamepad?.send(report)
    case .keyboard:
        guard let state = Switch2Parser.parseBLEState(data) else {
            return
        }
        keyboardBridge?.apply(state)
    }
}

withExtendedLifetime(ble) {
    RunLoop.main.run()
}
