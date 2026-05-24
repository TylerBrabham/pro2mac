@preconcurrency import CoreBluetooth
import Foundation

let switch2InputCharacteristic = CBUUID(string: "7492866c-ec3e-4619-8258-32755ffcc0f9")

@MainActor
final class BLEController: NSObject, @preconcurrency CBCentralManagerDelegate, @preconcurrency CBPeripheralDelegate {
    private var central: CBCentralManager!
    private var target: CBPeripheral?
    private let nameFragment: String
    private let dumpRaw: Bool
    private let onInput: (Data) -> Void
    private let scanTimeoutSeconds: TimeInterval

    init(nameFragment: String, dumpRaw: Bool, scanTimeoutSeconds: TimeInterval, onInput: @escaping (Data) -> Void) {
        self.nameFragment = nameFragment
        self.dumpRaw = dumpRaw
        self.scanTimeoutSeconds = scanTimeoutSeconds
        self.onInput = onInput
        super.init()
        central = CBCentralManager(delegate: self, queue: .main)
    }

    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        switch central.state {
        case .poweredOn:
            print("[ble] Scanning for controller containing '\(nameFragment)'...")
            central.scanForPeripherals(withServices: nil, options: [
                CBCentralManagerScanOptionAllowDuplicatesKey: false
            ])
            DispatchQueue.main.asyncAfter(deadline: .now() + scanTimeoutSeconds) { [weak self] in
                guard let self, self.target == nil else {
                    return
                }
                self.central.stopScan()
                fputs("[ble] Scan timed out after \(Int(self.scanTimeoutSeconds))s. Put the controller in BLE advertising mode and retry.\n", stderr)
                fputs("[ble] If this only fails in Codex, run the command directly in Terminal so CoreBluetooth can prompt for permission.\n", stderr)
                Foundation.exit(3)
            }
        case .unauthorized:
            fputs("[ble] Bluetooth permission denied. Grant Bluetooth access to the terminal/app running this bridge.\n", stderr)
            Foundation.exit(2)
        case .unsupported:
            fputs("[ble] CoreBluetooth reported unsupported. On an M4 Mac this usually means this process lacks access to Bluetooth services.\n", stderr)
            fputs("[ble] Run the command directly in Terminal and grant Bluetooth permission if prompted.\n", stderr)
            Foundation.exit(2)
        case .poweredOff:
            fputs("[ble] Bluetooth is off.\n", stderr)
            Foundation.exit(2)
        default:
            print("[ble] Waiting for Bluetooth, state=\(central.state.rawValue)")
        }
    }

    func centralManager(
        _ central: CBCentralManager,
        didDiscover peripheral: CBPeripheral,
        advertisementData: [String: Any],
        rssi RSSI: NSNumber
    ) {
        let localName = advertisementData[CBAdvertisementDataLocalNameKey] as? String
        let name = peripheral.name ?? localName ?? ""
        guard name.localizedCaseInsensitiveContains(nameFragment) else {
            return
        }

        print("[ble] Found \(name) [\(peripheral.identifier.uuidString)]")
        target = peripheral
        central.stopScan()
        central.connect(peripheral)
    }

    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        print("[ble] Connected.")
        peripheral.delegate = self
        peripheral.discoverServices(nil)
    }

    func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral, error: Error?) {
        fputs("[ble] Failed to connect: \(error?.localizedDescription ?? "unknown error")\n", stderr)
        Foundation.exit(2)
    }

    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral, error: Error?) {
        if let error {
            fputs("[ble] Disconnected: \(error.localizedDescription)\n", stderr)
        } else {
            print("[ble] Disconnected.")
        }
        Foundation.exit(0)
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        if let error {
            fputs("[ble] Service discovery failed: \(error.localizedDescription)\n", stderr)
            Foundation.exit(2)
        }
        peripheral.services?.forEach { service in
            peripheral.discoverCharacteristics(nil, for: service)
        }
    }

    func peripheral(
        _ peripheral: CBPeripheral,
        didDiscoverCharacteristicsFor service: CBService,
        error: Error?
    ) {
        if let error {
            fputs("[ble] Characteristic discovery failed: \(error.localizedDescription)\n", stderr)
            Foundation.exit(2)
        }

        for characteristic in service.characteristics ?? [] where characteristic.uuid == switch2InputCharacteristic {
            print("[ble] Subscribing to input notifications.")
            peripheral.setNotifyValue(true, for: characteristic)
            return
        }
    }

    func peripheral(
        _ peripheral: CBPeripheral,
        didUpdateValueFor characteristic: CBCharacteristic,
        error: Error?
    ) {
        if let error {
            fputs("[ble] Input notification failed: \(error.localizedDescription)\n", stderr)
            return
        }
        guard characteristic.uuid == switch2InputCharacteristic, let data = characteristic.value else {
            return
        }
        if dumpRaw {
            let hex = data.map { String(format: "%02X", $0) }.joined(separator: " ")
            print("[raw] [\(data.count) bytes] \(hex)")
        }
        onInput(data)
    }
}
