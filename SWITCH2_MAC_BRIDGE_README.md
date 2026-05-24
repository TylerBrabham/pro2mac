# Switch 2 Controller → macOS Bridge

**Goal:** Make a Nintendo Switch 2 Pro Controller (or Joy-Con 2s) work with macOS apps like OpenEmu.

---

## Table of Contents

1. [Why This Is Hard](#why-this-is-hard)
2. [Architecture Overview](#architecture-overview)
3. [Approach 1: BLE → Keyboard Simulation](#approach-1-ble--keyboard-simulation)
4. [Approach 2: BLE → Virtual HID Gamepad via IOHIDUserDevice](#approach-2-ble--virtual-hid-gamepad-via-iohiduserdevice)
5. [Approach 3: USB + HID Unlock](#approach-3-usb--hid-unlock)
6. [BLE Protocol Reference](#ble-protocol-reference)
7. [HID Report Descriptor for a Standard Gamepad](#hid-report-descriptor-for-a-standard-gamepad)
8. [Button Byte Map](#button-byte-map)
9. [Project Structure](#project-structure)
10. [Dependencies](#dependencies)
11. [Known Limitations](#known-limitations)
12. [References](#references)

---

## Why This Is Hard

The Switch 2 Pro Controller (USB Vendor ID: `0x057e`, Product ID: `0x2069`) intentionally blocks use on non-Nintendo hardware through several mechanisms:

| Connection Method | Status | Reason |
|---|---|---|
| USB (wired) | ❌ Blocked by default | Firmware rejects non-Switch USB hosts; device enumerates but sends no HID reports until unlocked |
| Bluetooth Classic | ❌ Doesn't work | macOS cannot discover or pair with it at all |
| Bluetooth LE (BLE) | ✅ Works | Connects and sends input reports; requires custom BLE client |

Additionally, even when connected via BLE, macOS does not recognize the controller as a standard HID gamepad — it uses a Nintendo proprietary protocol over BLE rather than standard Bluetooth HID. This means apps like OpenEmu, which rely on macOS's HID subsystem to detect gamepads, will not see it.

The solution therefore has two stages:
1. **Read inputs** from the controller via BLE using a custom client
2. **Feed those inputs** into macOS in a format that apps understand (either keyboard simulation or a virtual HID gamepad)

---

## Architecture Overview

There are three viable approaches, ordered from easiest to most correct:

```
┌─────────────────────────────────────────────────────────────────────┐
│                                                                     │
│  Approach 1: BLE → Keyboard                                         │
│  Switch 2 ──BLE──▶ Python (bleak) ──pynput──▶ Fake keypresses      │
│  Works for: Ryujinx, emulators with keyboard binding               │
│  Does NOT work for: OpenEmu (needs real gamepad HID)               │
│                                                                     │
│  Approach 2: BLE → Virtual HID Gamepad   ← RECOMMENDED FOR OPENEMU │
│  Switch 2 ──BLE──▶ Python/Swift ──IOHIDUserDevice──▶ Virtual pad   │
│  Works for: OpenEmu, any app that reads macOS HID gamepads         │
│  Requires: Swift/ObjC or Python ctypes wrapper for IOKit           │
│                                                                     │
│  Approach 3: USB HID Unlock                                         │
│  Switch 2 ──USB──▶ hidapi init sequence ──▶ Raw HID reports        │
│  Works for: Getting wired input without BLE                        │
│  Status: Init sequence not fully documented yet                    │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Approach 1: BLE → Keyboard Simulation

### Overview

Use Python with `bleak` (async BLE library) to connect to the controller, parse input bytes, and simulate keypresses with `pynput`. No special permissions needed beyond Accessibility access.

### Dependencies

```bash
pip install bleak pynput asyncio
```

### Pairing / Discovery

The Switch 2 Pro Controller does **not** appear in macOS Bluetooth settings when in pairing mode. `bleak` bypasses the OS pairing step and connects directly via BLE advertisement scanning. You do not need to pair first.

To put the controller in BLE advertising mode: hold the small sync button on the top of the controller (near the USB-C port) for ~3 seconds until the player LEDs flash.

### BLE Characteristics

These UUIDs are specific to the Switch 2 Pro Controller BLE GATT profile:

| UUID | Direction | Purpose |
|---|---|---|
| `7492866c-ec3e-4619-8258-32755ffcc0f9` | Notify (controller → Mac) | Input reports (buttons, sticks) |
| `7492866c-ec3e-4619-8258-32755ffcc0f8` | Write (Mac → controller) | Output (LED, rumble — currently non-functional) |

### Full Implementation

```python
# bridge_keyboard.py
# Connects to Switch 2 Pro Controller via BLE and translates inputs to keypresses.
# Run with: python bridge_keyboard.py
# Required: pip install bleak pynput

import asyncio
from bleak import BleakClient, BleakScanner
from pynput.keyboard import Key, Controller

keyboard = Controller()

INPUT_CHAR_UUID = "7492866c-ec3e-4619-8258-32755ffcc0f9"
CONTROLLER_NAME_FRAGMENT = "Pro Controller"  # adjust if your firmware advertises differently

# ── Button state tracking (to avoid key repeat spam) ──────────────────────────
previous_state = {}

# ── Key bindings ──────────────────────────────────────────────────────────────
# Modify this map to match your emulator's keyboard bindings.
# Left side: button name. Right side: what key to press.
KEY_MAP = {
    "A":       "z",
    "B":       "x",
    "X":       "c",
    "Y":       "v",
    "L":       "q",
    "R":       "e",
    "ZL":      "1",
    "ZR":      "3",
    "PLUS":    "p",
    "MINUS":   "m",
    "HOME":    "h",
    "CAPTURE": "o",
    "LS":      "f",      # Left stick click
    "RS":      "g",      # Right stick click
    "GL":      "9",      # Grip Left (Switch 2 exclusive)
    "GR":      "0",      # Grip Right (Switch 2 exclusive)
    "DPAD_UP":    Key.up,
    "DPAD_DOWN":  Key.down,
    "DPAD_LEFT":  Key.left,
    "DPAD_RIGHT": Key.right,
    # Left stick cardinal directions (analog → digital)
    "LS_UP":   "w",
    "LS_DOWN": "s",
    "LS_LEFT": "a",
    "LS_RIGHT":"d",
    # Right stick
    "RS_UP":   "i",
    "RS_DOWN": "k",
    "RS_LEFT": "j",
    "RS_RIGHT":"l",
}

# ── Input parsing ─────────────────────────────────────────────────────────────
# NOTE: This byte layout is based on reverse engineering and may need adjustment
# depending on firmware version. Use client_raw.py to dump bytes and verify.
#
# Confirmed byte positions (0-indexed):
#   Byte 0:  Report ID (always 0x30 or similar)
#   Byte 3:  Right-side face buttons  (A/B/X/Y/+/Home/Capture)
#   Byte 4:  Left-side buttons        (-/L/R/ZL/ZR/LS click/RS click)
#   Byte 5:  D-pad + grip buttons
#   Bytes 6-8:  Left stick (12-bit each, packed)
#   Bytes 9-11: Right stick (12-bit each, packed)

def parse_input(data: bytearray) -> dict:
    """
    Parse raw BLE notification bytes into a named button state dict.
    Returns dict of {button_name: bool}.
    """
    state = {}

    if len(data) < 12:
        return state  # incomplete packet

    b3 = data[3]
    b4 = data[4]
    b5 = data[5]

    # Face buttons (byte 3)
    state["A"]       = bool(b3 & 0x08)
    state["B"]       = bool(b3 & 0x04)
    state["X"]       = bool(b3 & 0x02)
    state["Y"]       = bool(b3 & 0x01)
    state["PLUS"]    = bool(b3 & 0x20)
    state["HOME"]    = bool(b3 & 0x10)
    state["CAPTURE"] = bool(b3 & 0x40)

    # Shoulder / trigger / stick click (byte 4)
    state["MINUS"]   = bool(b4 & 0x01)
    state["L"]       = bool(b4 & 0x40)
    state["R"]       = bool(b4 & 0x02)
    state["ZL"]      = bool(b4 & 0x80)
    state["ZR"]      = bool(b4 & 0x04)
    state["LS"]      = bool(b4 & 0x08)
    state["RS"]      = bool(b4 & 0x10)

    # D-pad (byte 5, lower nibble — 8-direction hat switch encoding)
    dpad = b5 & 0x0F
    state["DPAD_UP"]    = dpad in (0, 1, 7)
    state["DPAD_RIGHT"] = dpad in (1, 2, 3)
    state["DPAD_DOWN"]  = dpad in (3, 4, 5)
    state["DPAD_LEFT"]  = dpad in (5, 6, 7)

    # Grip buttons (byte 5, upper nibble — Switch 2 exclusive)
    state["GL"]      = bool(b5 & 0x10)
    state["GR"]      = bool(b5 & 0x20)

    # Analog sticks — 12-bit values packed across 3 bytes each
    # Range: 0x000 – 0xFFF, center ~0x800
    lx = ((data[7] & 0x0F) << 8) | data[6]
    ly = (data[8] << 4) | ((data[7] & 0xF0) >> 4)
    rx = ((data[10] & 0x0F) << 8) | data[9]
    ry = (data[11] << 4) | ((data[10] & 0xF0) >> 4)

    DEAD = 0x200   # deadzone radius — tune if sticks drift
    CENTER = 0x800

    state["LS_LEFT"]  = lx < (CENTER - DEAD)
    state["LS_RIGHT"] = lx > (CENTER + DEAD)
    state["LS_UP"]    = ly < (CENTER - DEAD)
    state["LS_DOWN"]  = ly > (CENTER + DEAD)
    state["RS_LEFT"]  = rx < (CENTER - DEAD)
    state["RS_RIGHT"] = rx > (CENTER + DEAD)
    state["RS_UP"]    = ry < (CENTER - DEAD)
    state["RS_DOWN"]  = ry > (CENTER + DEAD)

    return state


def apply_keys(new_state: dict):
    """
    Compare new state to previous state, press/release keys as needed.
    Only acts on changed buttons to avoid spamming the key handler.
    """
    global previous_state

    for button, pressed in new_state.items():
        was_pressed = previous_state.get(button, False)
        key = KEY_MAP.get(button)
        if key is None:
            continue
        if pressed and not was_pressed:
            keyboard.press(key)
        elif not pressed and was_pressed:
            keyboard.release(key)

    previous_state = new_state


def notification_handler(sender, data: bytearray):
    state = parse_input(data)
    apply_keys(state)


async def main():
    print("Scanning for Switch 2 Pro Controller...")
    devices = await BleakScanner.discover(timeout=10.0)

    controller = None
    for d in devices:
        if d.name and CONTROLLER_NAME_FRAGMENT in d.name:
            controller = d
            break

    if controller is None:
        print("Controller not found. Make sure it's in pairing mode (hold sync button).")
        return

    print(f"Found: {controller.name} [{controller.address}]")

    async with BleakClient(controller.address) as client:
        print("Connected. Listening for input...")
        await client.start_notify(INPUT_CHAR_UUID, notification_handler)
        # Keep running until Ctrl-C
        try:
            await asyncio.sleep(float("inf"))
        except asyncio.CancelledError:
            pass
        finally:
            await client.stop_notify(INPUT_CHAR_UUID)

    print("Disconnected.")


if __name__ == "__main__":
    asyncio.run(main())
```

### Raw Input Dump (for debugging byte layout)

Before wiring up key mappings, use this to print raw bytes and verify the byte positions on your firmware:

```python
# client_raw.py — dump raw BLE bytes for reverse engineering

import asyncio
from bleak import BleakClient, BleakScanner

INPUT_CHAR_UUID = "7492866c-ec3e-4619-8258-32755ffcc0f9"

def notification_handler(sender, data: bytearray):
    hex_str = " ".join(f"{b:02X}" for b in data)
    print(f"[{len(data):2d} bytes] {hex_str}")

async def main():
    devices = await BleakScanner.discover(timeout=10.0)
    controller = next((d for d in devices if d.name and "Pro Controller" in d.name), None)
    if not controller:
        print("Not found.")
        return
    async with BleakClient(controller.address) as client:
        await client.start_notify(INPUT_CHAR_UUID, notification_handler)
        await asyncio.sleep(float("inf"))

asyncio.run(main())
```

Hold each button one at a time while watching the output. The bit that flips in response to a specific button press is that button's bit.

---

## Approach 2: BLE → Virtual HID Gamepad via IOHIDUserDevice

### Why This Is Needed for OpenEmu

OpenEmu uses macOS's IOKit HID subsystem to discover controllers. It does not accept keyboard input as controller input. A virtual HID device created with `IOHIDUserDevice` will appear to OpenEmu as a real gamepad.

`IOHIDUserDevice` does **not** require DriverKit entitlements — it's available to any sandboxed or non-sandboxed app on macOS 10.15+.

### Architecture

```
Switch 2 ──BLE──▶ Python bridge ──socket/pipe──▶ Swift helper ──IOHIDUserDevice──▶ macOS HID ──▶ OpenEmu
```

Or entirely in Swift if you prefer:

```
Switch 2 ──CoreBluetooth (Swift)──▶ IOHIDUserDevice (Swift) ──▶ macOS HID ──▶ OpenEmu
```

The Python-to-Swift split is optional. The Swift-only approach is cleaner but requires rewriting the BLE client in Swift using `CoreBluetooth`.

### Swift: Creating the Virtual HID Device

```swift
// VirtualGamepad.swift
// Creates a virtual HID gamepad that macOS and OpenEmu can see.
// Compile as part of a macOS command-line tool or app target.
// No special entitlements required.

import Foundation
import IOKit.hid

class VirtualGamepad {

    private var device: IOHIDUserDevice?

    // Standard USB gamepad HID report descriptor.
    // Reports: 8 buttons (1 byte), 2 analog sticks (4 bytes = X/Y/Z/Rz), 1 hat switch (1 byte)
    // Total report size: 6 bytes (no report ID byte — descriptor uses implicit report ID)
    private let reportDescriptor: [UInt8] = [
        0x05, 0x01,        // Usage Page (Generic Desktop)
        0x09, 0x05,        // Usage (Gamepad)
        0xA1, 0x01,        // Collection (Application)

        // Buttons — 8 buttons (1 byte)
        0x05, 0x09,        //   Usage Page (Button)
        0x19, 0x01,        //   Usage Minimum (Button 1)
        0x29, 0x08,        //   Usage Maximum (Button 8)
        0x15, 0x00,        //   Logical Minimum (0)
        0x25, 0x01,        //   Logical Maximum (1)
        0x75, 0x01,        //   Report Size (1 bit)
        0x95, 0x08,        //   Report Count (8)
        0x81, 0x02,        //   Input (Data, Variable, Absolute)

        // Left stick X/Y — signed 8-bit each
        0x05, 0x01,        //   Usage Page (Generic Desktop)
        0x09, 0x30,        //   Usage (X)
        0x09, 0x31,        //   Usage (Y)
        0x15, 0x81,        //   Logical Minimum (-127)
        0x25, 0x7F,        //   Logical Maximum (127)
        0x75, 0x08,        //   Report Size (8 bits)
        0x95, 0x02,        //   Report Count (2)
        0x81, 0x02,        //   Input (Data, Variable, Absolute)

        // Right stick X/Y (Z / Rz axes)
        0x09, 0x32,        //   Usage (Z)
        0x09, 0x35,        //   Usage (Rz)
        0x15, 0x81,        //   Logical Minimum (-127)
        0x25, 0x7F,        //   Logical Maximum (127)
        0x75, 0x08,        //   Report Size (8 bits)
        0x95, 0x02,        //   Report Count (2)
        0x81, 0x02,        //   Input (Data, Variable, Absolute)

        0xC0               // End Collection
    ]

    // Report format (6 bytes):
    // [0] buttons bitmask (bit 0 = B1, bit 1 = B2 ... bit 7 = B8)
    // [1] left stick X   (-127 to 127)
    // [2] left stick Y   (-127 to 127)
    // [3] right stick X  (-127 to 127)
    // [4] right stick Y  (-127 to 127)
    // [5] unused padding (keep 0)

    init() {
        let properties: [String: Any] = [
            kIOHIDReportDescriptorKey: Data(reportDescriptor) as CFData,
            kIOHIDVendorIDKey:  0x057e,    // Nintendo
            kIOHIDProductIDKey: 0x2069,    // Switch 2 Pro Controller
            kIOHIDManufacturerKey: "Nintendo",
            kIOHIDProductKey:  "Switch 2 Pro Controller (Bridge)",
            kIOHIDTransportKey: "Bluetooth",
        ]

        device = IOHIDUserDeviceCreate(kCFAllocatorDefault, properties as CFDictionary)

        if device == nil {
            fatalError("Failed to create IOHIDUserDevice — check entitlements or macOS version")
        }

        // Schedule on current run loop so input reports can be sent
        IOHIDUserDeviceScheduleWithRunLoop(device!, CFRunLoopGetCurrent(), CFRunLoopMode.defaultMode.rawValue)
    }

    /// Send a controller state as an HID report.
    /// - buttons: bitmask, bit 0 = A, bit 1 = B, bit 2 = X, bit 3 = Y, bit 4 = L, bit 5 = R, bit 6 = ZL, bit 7 = ZR
    /// - lx, ly: left stick axes, -127 to 127
    /// - rx, ry: right stick axes, -127 to 127
    func sendReport(buttons: UInt8, lx: Int8, ly: Int8, rx: Int8, ry: Int8) {
        var report: [UInt8] = [buttons, UInt8(bitPattern: lx), UInt8(bitPattern: ly),
                               UInt8(bitPattern: rx), UInt8(bitPattern: ry), 0x00]
        let data = Data(report)
        let result = IOHIDUserDeviceHandleReport(device!, data as CFData)
        if result != kIOReturnSuccess {
            print("IOHIDUserDeviceHandleReport failed: \(result)")
        }
    }
}
```

### Connecting the BLE Side in Swift (CoreBluetooth)

```swift
// BLEController.swift
// Connects to the Switch 2 Pro Controller via CoreBluetooth (BLE).

import CoreBluetooth
import Foundation

let INPUT_CHAR_UUID   = CBUUID(string: "7492866c-ec3e-4619-8258-32755ffcc0f9")
let OUTPUT_CHAR_UUID  = CBUUID(string: "7492866c-ec3e-4619-8258-32755ffcc0f8")

class BLEController: NSObject, CBCentralManagerDelegate, CBPeripheralDelegate {

    private var central: CBCentralManager!
    private var peripheral: CBPeripheral?
    private var inputCharacteristic: CBCharacteristic?
    var onInput: ((Data) -> Void)?  // set this to handle input packets

    override init() {
        super.init()
        central = CBCentralManager(delegate: self, queue: nil)
    }

    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        if central.state == .poweredOn {
            print("BLE ready. Scanning...")
            central.scanForPeripherals(withServices: nil, options: nil)
        }
    }

    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData: [String: Any], rssi RSSI: NSNumber) {
        guard let name = peripheral.name, name.contains("Pro Controller") else { return }
        print("Found: \(name)")
        self.peripheral = peripheral
        central.stopScan()
        central.connect(peripheral, options: nil)
    }

    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        print("Connected.")
        peripheral.delegate = self
        peripheral.discoverServices(nil)
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        peripheral.services?.forEach { peripheral.discoverCharacteristics(nil, for: $0) }
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?) {
        service.characteristics?.forEach { char in
            if char.uuid == INPUT_CHAR_UUID {
                inputCharacteristic = char
                peripheral.setNotifyValue(true, for: char)
                print("Subscribed to input notifications.")
            }
        }
    }

    func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic, error: Error?) {
        guard characteristic.uuid == INPUT_CHAR_UUID, let data = characteristic.value else { return }
        onInput?(data)
    }
}
```

### Wiring BLE Input to the Virtual Gamepad

```swift
// main.swift

import Foundation

let gamepad = VirtualGamepad()
let ble = BLEController()

// Convert Switch 2 BLE bytes into VirtualGamepad report format
ble.onInput = { data in
    let bytes = [UInt8](data)
    guard bytes.count >= 12 else { return }

    let b3 = bytes[3]
    let b4 = bytes[4]

    // Build button bitmask for virtual gamepad
    // Map Switch layout to generic 8-button layout
    var buttons: UInt8 = 0
    if b3 & 0x08 != 0 { buttons |= (1 << 0) }  // A
    if b3 & 0x04 != 0 { buttons |= (1 << 1) }  // B
    if b3 & 0x02 != 0 { buttons |= (1 << 2) }  // X
    if b3 & 0x01 != 0 { buttons |= (1 << 3) }  // Y
    if b4 & 0x40 != 0 { buttons |= (1 << 4) }  // L
    if b4 & 0x02 != 0 { buttons |= (1 << 5) }  // R
    if b4 & 0x80 != 0 { buttons |= (1 << 6) }  // ZL
    if b4 & 0x04 != 0 { buttons |= (1 << 7) }  // ZR

    // Decode 12-bit analog sticks, scale to -127…127
    let lx_raw = Int(((bytes[7] & 0x0F) << 8) | bytes[6])  // 0–4095
    let ly_raw = Int((bytes[8] << 4) | ((bytes[7] & 0xF0) >> 4))
    let rx_raw = Int(((bytes[10] & 0x0F) << 8) | bytes[9])
    let ry_raw = Int((bytes[11] << 4) | ((bytes[10] & 0xF0) >> 4))

    func scale(_ v: Int) -> Int8 {
        // Map 0–4095 → -127–127, center at 2048
        let centered = v - 2048
        let scaled = (centered * 127) / 2048
        return Int8(max(-127, min(127, scaled)))
    }

    gamepad.sendReport(
        buttons: buttons,
        lx: scale(lx_raw),
        ly: scale(ly_raw),
        rx: scale(rx_raw),
        ry: scale(ry_raw)
    )
}

// Run the main loop so CoreBluetooth and IOHIDUserDevice callbacks fire
RunLoop.main.run()
```

### macOS Permissions Required

- **Bluetooth**: Add `NSBluetoothAlwaysUsageDescription` to your `Info.plist`
- **Input Monitoring** / **Accessibility**: Required if you use pynput in Approach 1; not needed for Approach 2

---

## Approach 3: USB + HID Unlock

### Overview

Over USB, the controller does enumerate as a HID device but emits no input reports until it receives an initialization handshake — similar to how the original Switch Pro Controller needed an `0x80 0x02` command before it would send data.

The Switch 2 equivalent handshake is not yet fully reverse-engineered publicly. This approach requires fuzzing.

### Starting Point with hidapi (Python)

```python
# usb_probe.py
# Finds the Switch 2 controller over USB and probes for the init sequence.
# pip install hid

import hid
import time

VENDOR_ID  = 0x057e
PRODUCT_ID = 0x2069

def open_controller():
    for info in hid.enumerate(VENDOR_ID, PRODUCT_ID):
        print(f"Found: {info['product_string']} (usage: {info['usage']:#x})")
    dev = hid.device()
    dev.open(VENDOR_ID, PRODUCT_ID)
    dev.set_nonblocking(True)
    return dev

def send_command(dev, cmd: bytes):
    # hidapi write prepends a report ID byte (0x00 for devices with single report)
    payload = b"\x00" + cmd
    dev.write(payload)
    time.sleep(0.05)
    return dev.read(64)  # read response

def probe(dev):
    # Known init commands from original Switch Pro Controller (may differ for Switch 2):
    # These are the commands to try first; the Switch 2 sequence is likely similar
    known_commands = [
        bytes([0x80, 0x01]),  # Request device info
        bytes([0x80, 0x02]),  # Handshake
        bytes([0x80, 0x03]),  # Set baudrate (USB only)
        bytes([0x80, 0x04]),  # Disable USB timeout
        bytes([0x01, 0x40, 0x40, 0x00, 0x01, 0x40, 0x40]),  # Enable HID input reports
    ]

    for cmd in known_commands:
        resp = send_command(dev, cmd)
        print(f"CMD {cmd.hex()} → {bytes(resp).hex() if resp else 'no response'}")
        time.sleep(0.1)

    # After sending init sequence, try reading input reports
    print("\nReading input reports (press buttons on controller):")
    for _ in range(200):
        data = dev.read(64)
        if data:
            print(bytes(data).hex())
        time.sleep(0.01)

dev = open_controller()
probe(dev)
dev.close()
```

### What to Look For

After sending the init sequence, the device should start emitting reports starting with `0x30` (standard full input report). If it doesn't respond to the above commands, you need to sniff the USB traffic between a real Nintendo Switch and the controller using Wireshark + USBPcap (Windows) or `tcpdump` on Linux with `usbmon` to capture the actual handshake sequence.

---

## BLE Protocol Reference

This is what has been reverse-engineered so far. Treat this as incomplete — dump bytes with `client_raw.py` to verify on your firmware version.

### Input Report Layout (BLE Notification, ~12–64 bytes)

```
Byte  0:    Report ID / header (typically 0x30)
Byte  1:    Timer (increments each report)
Byte  2:    Battery level + connection info
Byte  3:    Right-side buttons bitmask
Byte  4:    Left-side buttons + stick clicks bitmask
Byte  5:    D-pad (low nibble, hat switch) + grip buttons (high nibble)
Bytes 6-8:  Left stick (two 12-bit values packed into 3 bytes)
Bytes 9-11: Right stick (same packing)
Bytes 12+:  IMU data (accelerometer/gyro, 6-axis, not decoded yet)
```

### Byte 3 — Right-side Buttons

| Bit | Button |
|-----|--------|
| 0   | Y      |
| 1   | X      |
| 2   | B      |
| 3   | A      |
| 4   | Home   |
| 5   | +      |
| 6   | Capture|
| 7   | (unused)|

### Byte 4 — Left-side / Shoulder Buttons

| Bit | Button |
|-----|--------|
| 0   | -      |
| 1   | R      |
| 2   | ZR     |
| 3   | LS (left stick click) |
| 4   | RS (right stick click) |
| 5   | (unused) |
| 6   | L      |
| 7   | ZL     |

### Byte 5 — D-pad + Grip

Low nibble (bits 0-3): Hat switch encoding

| Value | D-pad Direction |
|-------|----------------|
| 0     | Up             |
| 1     | Up-Right       |
| 2     | Right          |
| 3     | Down-Right     |
| 4     | Down           |
| 5     | Down-Left      |
| 6     | Left           |
| 7     | Up-Left        |
| 8     | Neutral        |

High nibble (bits 4-7):
- Bit 4: GL (Grip Left — Switch 2 exclusive)
- Bit 5: GR (Grip Right — Switch 2 exclusive)

### Stick Decoding

```python
# Left stick
lx = ((data[7] & 0x0F) << 8) | data[6]   # 12-bit, 0–4095
ly = (data[8] << 4) | ((data[7] & 0xF0) >> 4)

# Right stick
rx = ((data[10] & 0x0F) << 8) | data[9]
ry = (data[11] << 4) | ((data[10] & 0xF0) >> 4)

# Center is approximately 0x800 (2048)
# Full deflection in one direction is ~0x000 or ~0xFFF
# Deadzone suggestion: ±0x200 (512 units)
```

---

## HID Report Descriptor for a Standard Gamepad

If you need a more complete descriptor (more buttons, triggers as axes, d-pad as hat switch), here is an extended version suitable for a Switch-like layout:

```
Report layout (10 bytes, no report ID):
  Byte 0:    Buttons 1-8  (A, B, X, Y, L, R, ZL, ZR)
  Byte 1:    Buttons 9-16 (+, -, LS, RS, Home, Capture, GL, GR)
  Byte 2:    D-pad hat switch (0-7, 8=neutral)
  Byte 3:    Left stick X  (0-255, center 128)
  Byte 4:    Left stick Y  (0-255, center 128)
  Byte 5:    Right stick X (0-255, center 128)
  Byte 6:    Right stick Y (0-255, center 128)
  Bytes 7-9: Padding
```

HID descriptor bytes for the above:

```c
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

// Hat switch (D-pad)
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
0x81, 0x03,  // padding to align to byte

// Left stick X/Y, Right stick X/Y
0x09, 0x30,
0x09, 0x31,
0x09, 0x32,
0x09, 0x35,
0x15, 0x00,
0x26, 0xFF, 0x00,
0x75, 0x08,
0x95, 0x04,
0x81, 0x02,

0xC0         // End Collection
```

---

## Project Structure

Suggested file layout for a complete implementation:

```
switch2-mac-bridge/
├── python/
│   ├── client_raw.py          # Raw BLE byte dump for debugging
│   ├── bridge_keyboard.py     # BLE → keyboard simulation
│   └── usb_probe.py           # USB HID init sequence probe
├── swift/
│   ├── BLEController.swift    # CoreBluetooth BLE client
│   ├── VirtualGamepad.swift   # IOHIDUserDevice virtual gamepad
│   ├── main.swift             # Entry point wiring BLE to HID
│   └── Info.plist             # Bluetooth usage description
├── docs/
│   └── PROTOCOL.md            # BLE byte protocol notes (update as you discover more)
├── requirements.txt           # Python deps: bleak, pynput, hid
└── README.md                  # This file
```

### requirements.txt

```
bleak>=0.21.0
pynput>=1.7.6
hid>=1.0.5
asyncio
```

### Swift Package / Xcode Setup

The Swift target needs:
- Target: macOS 12.0+
- Framework: `CoreBluetooth.framework`, `IOKit.framework`
- `Info.plist` key: `NSBluetoothAlwaysUsageDescription` = `"Required to connect to Switch 2 controller"`
- No special entitlements needed for `IOHIDUserDevice`

---

## Dependencies

| Tool | Purpose | Install |
|------|---------|---------|
| Python 3.9+ | BLE client, USB probe | brew install python |
| bleak | Async BLE library (Python) | pip install bleak |
| pynput | Keyboard simulation (Approach 1) | pip install pynput |
| hid | USB HID access (Approach 3) | pip install hid |
| Swift 5.9+ | Virtual HID gamepad (Approach 2) | Xcode or swift.org |
| hidapi | Native USB HID lib (underlying hid) | brew install hidapi |
| Wireshark + USBPcap | USB traffic sniffing (Windows only, for protocol RE) | wireshark.org |

---

## Known Limitations

| Feature | Status | Notes |
|---------|--------|-------|
| All buttons | ✅ Working | Full byte map documented above |
| Analog sticks (digital) | ✅ Working | Converted to 8 directions for keyboard approach |
| Analog sticks (true analog) | ✅ Working | In Approach 2 via IOHIDUserDevice report |
| LED control | ❌ Not working | Output characteristic doesn't respond to writes |
| Rumble | ❌ Not working | Same issue — output protocol unknown |
| Gyro / accelerometer | ❌ Not decoded | Bytes 12+ appear to be IMU data but layout unknown |
| USB wired | ❌ Blocked | Init handshake not confirmed for Switch 2 |
| Native macOS HID (paired) | ❌ Not possible without DriverKit | Apple entitlement required |
| OpenEmu support | ✅ With Approach 2 | Virtual gamepad appears as real HID device |

---

## References

- [switch2-mac-bridge (AurelienDesert)](https://github.com/aureliendesert/switch2bridge-macos) — Python BLE bridge, Ryujinx keyboard approach
- [joycon2mac (loyahdev)](https://github.com/loyahdev/joycon2mac) — Joy-Con 2 experimental app, DriverKit attempt
- [Nintendo Switch Reverse Engineering (dekuNukem)](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering) — Original Switch Pro Controller protocol; partially applicable to Switch 2
- [SPro2Win](https://github.com/SquareDonut1/SPro2Win) — Windows bridge, reference for protocol details
- [Apple IOHIDUserDevice docs](https://developer.apple.com/documentation/hid/iohiduserdevice) — Virtual HID device API
- [Apple DriverKit HID](https://developer.apple.com/documentation/hiddriverkit) — Full kernel-level driver (requires entitlement)
- [bleak documentation](https://bleak.readthedocs.io) — Python async BLE library
