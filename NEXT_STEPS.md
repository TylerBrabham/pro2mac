# Switch 2 Controller on macOS: Current Status and Next Steps

## Goal

Make a Nintendo Switch 2 Pro Controller work on an M4 MacBook Pro with OpenEmu first, then Dolphin and Slippi later.

## What Has Been Proven

### Wired USB can be initialized enough to affect the controller

Running the wired initializer can turn on the controller's player-one LED. The likely LED/player command is the final `0x09 0x91 ... 0x01 ...` command in `pro2mac/usb_init.py`.

This proves the Mac can send at least some USB commands to the controller.

### OpenEmu does not accept the controller natively after USB init

After the player-one light turns on, OpenEmu still does not show `Switch 2 Pro Controller` in the input device menu.

That means the USB init sequence alone is not enough for OpenEmu. Steam can work differently because the Steam workaround relies on SDL mapping and Steam input handling after USB init. OpenEmu does not consume that SDL environment.

### `IOHIDUserDevice` virtual gamepad is blocked on this Mac

The Swift bridge successfully reaches the virtual HID creation step, but macOS returns:

```text
[error] Failed to create IOHIDUserDevice.
macOS may require the restricted com.apple.developer.hid.virtual.device entitlement for virtual HID devices.
```

Apple's SDK header also says this API requires the restricted entitlement:

```text
com.apple.developer.hid.virtual.device
```

So a plain local command-line tool cannot create the virtual gamepad OpenEmu needs.

### BLE is not currently viable on this setup

The BLE keyboard/bridge path was tested and did not sync. Running from the agent environment reported CoreBluetooth as unsupported, and running directly did not connect either.

This means the `switch2bridge-macos`/BLE approach is not currently usable for this controller/Mac state.

## What Did Not Work

### Wired USB -> OpenEmu native controller

Status: failed.

Reason: OpenEmu does not list the controller even after USB initialization.

### Wired USB -> keyboard bridge

Status: failed.

Reason: the first keyboard bridge incorrectly parsed wired USB HID reports using a BLE report layout. This produced repeated bogus keys like `jlkjlk...`.

### BLE -> keyboard bridge

Status: failed in practice.

Reason: the controller did not sync/connect over BLE on this setup.

### BLE -> `IOHIDUserDevice` virtual gamepad

Status: blocked.

Reason: `IOHIDUserDevice` requires a restricted Apple entitlement.

## Reference Repos Reviewed

### `dannydarvish/Switch2ProMac`

URL: https://github.com/dannydarvish/Switch2ProMac

Useful part:

- USB init sequence.
- Steam launch with SDL game controller mapping.

Limitation:

- This is Steam-specific. It does not create a macOS-wide gamepad device and does not make OpenEmu recognize the controller.

### `aureliendesert/switch2bridge-macos`

URL: https://github.com/aureliendesert/switch2bridge-macos

Useful part:

- BLE report layout and button/stick byte map.
- BLE-to-keyboard bridge concept.

Limitation:

- It is not a system driver.
- It does not create a gamepad OpenEmu can list.
- It depends on BLE sync working, which did not work here.

### `SWITCH2_MAC_BRIDGE_README.md`

Useful part:

- Correctly identifies virtual HID gamepad as the right OpenEmu architecture.
- Provides BLE protocol notes.

Limitation:

- It claims `IOHIDUserDevice` does not need special entitlement, but the local Apple SDK header and runtime behavior indicate the restricted virtual HID entitlement is required.

## Remaining Viable Paths

### Path A: Use a user-installable virtual HID backend

This is the most realistic path for OpenEmu.

Research and build against an existing macOS virtual HID driver that already has the required system extension/DriverKit plumbing. Candidate area:

- Karabiner's DriverKit virtual HID device.
- Other open-source DriverKit virtual input devices.

Desired architecture:

```text
Switch 2 USB or BLE input -> local bridge -> installed virtual HID driver -> OpenEmu
```

Open questions:

- Can the virtual HID backend expose a gamepad, or only keyboard/mouse devices?
- Does it require user approval in System Settings?
- Can it be distributed or installed locally without Apple-granted private entitlements?

### Path B: Patch OpenEmu to read the controller directly

Instead of creating a virtual system-wide gamepad, patch OpenEmu's input layer to recognize and parse the Switch 2 controller.

Possible approaches:

- Add support for product ID `0x057e:0x2069`.
- Add the USB init sequence before opening input.
- Decode wired HID reports directly if input reports are available.

Risks:

- Requires building OpenEmu locally.
- OpenEmu may not expose the needed low-level USB interface.
- Wired USB report format still needs proper capture and decoding.

### Path C: Fully reverse-engineer wired USB reports

The USB LED command works, but OpenEmu does not receive a standard gamepad. A proper wired bridge would need raw report capture.

Next implementation:

```bash
./pro2openemu --record
```

The recorder should log raw reports for:

- neutral state,
- A/B/X/Y,
- D-pad directions,
- left stick axes,
- right stick axes,
- shoulder buttons,
- plus/minus/home/capture.

Then build a bridge based on the actual wired report layout.

This still needs a destination:

- keyboard fallback, or
- virtual HID backend, or
- OpenEmu patch.

### Path D: Defer OpenEmu and target Dolphin/Slippi first

Dolphin and Slippi may be easier because SDL mappings are relevant there. The Steam repo's approach is closer to Dolphin's input model than OpenEmu's.

Potential plan:

```text
USB init -> SDL_GAMECONTROLLERCONFIG -> Dolphin/Slippi launch
```

This does not solve OpenEmu, but it may get one of the requested emulator targets working sooner.

## Recommended Next Step

Do not continue with BLE or plain `IOHIDUserDevice` for now.

The next useful investigation is:

1. Research Karabiner's DriverKit virtual HID device or another user-installable virtual HID backend.
2. Determine whether it can expose a **gamepad**, not just keyboard/mouse.
3. If yes, write a small bridge that feeds decoded Switch 2 input into that backend.
4. If no, pivot to patching OpenEmu or to Dolphin/Slippi SDL support.

## Current Repo Commands

Wired USB initializer:

```bash
./pro2openemu
```

Wired diagnostics:

```bash
./pro2openemu --diagnose
```

Swift BLE virtual gamepad experiment:

```bash
./pro2openemu-ble
```

Expected current result:

```text
Failed to create IOHIDUserDevice
```

Swift BLE keyboard experiment:

```bash
./pro2openemu-ble-keyboard
```

Expected current result:

```text
BLE does not connect/sync on this setup
```

