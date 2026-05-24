# pro2mac

Nintendo Switch 2 controller experiments for macOS.

## OpenEmu: BLE Virtual Gamepad

The OpenEmu path is a Swift bridge that reads the controller over Bluetooth LE and creates a virtual macOS HID gamepad for OpenEmu.

Hold the controller sync button near USB-C until the player LEDs flash, then run:

```bash
./pro2openemu-ble
```

The bridge scans for a BLE device containing `Pro Controller`, creates `Switch 2 Pro Controller (Bridge)`, and launches OpenEmu.

Options:

```bash
./pro2openemu-ble --dump-raw
./pro2openemu-ble --no-launch
./pro2openemu-ble --name-fragment "Pro Controller"
```

If Bluetooth permission is requested, grant it to the terminal/app running the bridge.

Important: Apple SDK headers state that `IOHIDUserDevice` virtual HID creation may require the restricted `com.apple.developer.hid.virtual.device` entitlement. If the bridge prints `Failed to create IOHIDUserDevice`, macOS is enforcing that restriction and we will need a different virtual-device backend.

## Wired USB Initializer

The older wired USB initializer can turn on the controller's player-one LED, but OpenEmu does not currently list the controller natively after that. It is kept for diagnostics and future Dolphin/SDL work.

Plug the controller into the Mac with a data-capable USB cable, then run:

```bash
./pro2openemu
```

The launcher creates `.venv`, installs the small Python dependency set, sends the USB initialization sequence, checks that HID reports are arriving, and opens OpenEmu. If PyUSB reports that no backend is available, install libusb first:

```bash
brew install libusb
```

If OpenEmu opens but the game does not respond:

1. Quit OpenEmu.
2. Run `./pro2openemu` again and confirm the controller's player-one LED turns on.
3. Grant OpenEmu permission in `System Settings > Privacy & Security > Input Monitoring`.
4. Open `OpenEmu > Settings > Controls`, choose the console/core, and check whether `Switch 2 Pro Controller` appears in the input device menu.

The HID read test may fail from terminals that do not have macOS input permissions. That does not necessarily mean OpenEmu cannot read the controller.

OpenEmu also needs macOS Input Monitoring permission:

```text
System Settings > Privacy & Security > Input Monitoring > OpenEmu
```

If OpenEmu still does not see the controller after initialization, use the experimental keyboard bridge:

```bash
./pro2openemu --keyboard-bridge
```

In that mode, OpenEmu uses its existing keyboard bindings. The script auto-selects a profile from OpenEmu's last controls screen when possible. You can force one:

```bash
./pro2openemu --keyboard-bridge --keyboard-profile snes
./pro2openemu --keyboard-bridge --keyboard-profile n64
./pro2openemu --keyboard-bridge --keyboard-profile gc
```

For the bridge to press keys into OpenEmu, grant your terminal app Accessibility permission in `System Settings > Privacy & Security > Accessibility`.

If the cursor or game moves while the controller is untouched, leave the sticks centered during startup and let calibration finish. You can also raise the threshold or temporarily disable stick output:

```bash
./pro2openemu --keyboard-bridge --keyboard-profile n64 --stick-threshold 0.85
./pro2openemu --keyboard-bridge --keyboard-profile n64 --no-sticks
```

Right-stick output is disabled by default because the current wired USB parser can misread the neutral right stick as repeated N64 C-button keys. Re-enable it only for testing:

```bash
./pro2openemu --keyboard-bridge --keyboard-profile n64 --right-stick
```

If button presses look shifted in keyboard bridge mode, try:

```bash
./pro2openemu --keyboard-bridge --report-offset 1
```

## Diagnostics

Initialize and test without launching OpenEmu:

```bash
./pro2openemu --no-launch
```

Skip the HID read test:

```bash
./pro2openemu --no-test
```

## Notes

This project currently focuses on wired USB. The USB initialization sequence is adapted from `dannydarvish/Switch2ProMac`. The optional keyboard bridge parser is based on the BLE report layout documented by `aureliendesert/switch2bridge-macos`, but it is intentionally a fallback because it converts analog stick input to keyboard directions.
