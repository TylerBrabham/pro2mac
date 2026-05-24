from __future__ import annotations

import argparse
import plistlib
import subprocess
import sys
import time
from pathlib import Path

import hid
import usb.core

from .devices import NINTENDO_VENDOR_ID, SUPPORTED_DEVICES, product_name
from .hid_check import find_supported_hid, read_hid_reports, wait_for_hid
from .keyboard_bridge import KeyboardBridge, OPENEMU_PROFILES
from .usb_init import ControllerNotFound, initialize_controller, list_nintendo_usb_devices


OPENEMU_APP = Path("/Applications/OpenEmu.app")
OPENEMU_PREFS = Path("~/Library/Preferences/org.openemu.OpenEmu.plist").expanduser()

SYSTEM_TO_PROFILE = {
    "openemu.system.nes": "nes",
    "openemu.system.fds": "nes",
    "openemu.system.snes": "snes",
    "openemu.system.gba": "gba",
    "openemu.system.n64": "n64",
    "openemu.system.gc": "gc",
}


def launch_openemu() -> None:
    if not OPENEMU_APP.exists():
        raise RuntimeError("OpenEmu was not found at /Applications/OpenEmu.app.")
    subprocess.Popen(["open", str(OPENEMU_APP)])
    print("[openemu] Launched OpenEmu.")


def activate_openemu() -> None:
    subprocess.run(
        ["osascript", "-e", 'tell application "OpenEmu" to activate'],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("[openemu] Activated OpenEmu. Keyboard bridge input goes to the focused app/window.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Initialize a wired Switch 2 controller and launch OpenEmu on macOS."
    )
    parser.add_argument("--no-launch", action="store_true", help="Initialize and test only; do not launch OpenEmu.")
    parser.add_argument("--no-test", action="store_true", help="Skip the short HID report read test.")
    parser.add_argument("--diagnose", action="store_true", help="Print USB/HID diagnostics and exit.")
    parser.add_argument(
        "--keyboard-bridge",
        action="store_true",
        help="After launching OpenEmu, keep running and translate controller input to keyboard keys.",
    )
    parser.add_argument(
        "--keyboard-profile",
        choices=["auto", *OPENEMU_PROFILES.keys()],
        default="auto",
        help="OpenEmu keyboard profile to emit in keyboard bridge mode.",
    )
    parser.add_argument(
        "--report-offset",
        type=int,
        default=0,
        help="Byte offset for the keyboard bridge parser. Try 1 if buttons are shifted.",
    )
    parser.add_argument(
        "--activation-delay",
        type=float,
        default=2.0,
        help="Seconds to wait after activating OpenEmu before keyboard bridge starts.",
    )
    parser.add_argument(
        "--stick-threshold",
        type=float,
        default=0.65,
        help="Analog stick threshold for keyboard bridge directions. Higher reduces drift.",
    )
    parser.add_argument(
        "--no-sticks",
        action="store_true",
        help="Disable analog-stick-to-keyboard output in keyboard bridge mode.",
    )
    parser.add_argument(
        "--right-stick",
        action="store_true",
        help="Enable right-stick-to-keyboard output. Disabled by default because current USB parsing can drift.",
    )
    parser.add_argument(
        "--calibration-seconds",
        type=float,
        default=1.0,
        help="Seconds to sample neutral stick position before keyboard bridge starts.",
    )
    return parser


def detect_keyboard_profile() -> str:
    try:
        with OPENEMU_PREFS.open("rb") as prefs_file:
            prefs = plistlib.load(prefs_file)
    except Exception:
        return "snes"
    system = prefs.get("lastControlsPlugin") or prefs.get("lastSidebarSelection")
    return SYSTEM_TO_PROFILE.get(system, "snes")


def diagnose() -> int:
    print("Switch 2 Pro Controller Diagnostics")
    print("===================================")

    print("[usb] Supported product IDs:")
    for product_id in SUPPORTED_DEVICES:
        print(f"      0x{NINTENDO_VENDOR_ID:04x}:0x{product_id:04x} {product_name(product_id)}")

    try:
        devices = list_nintendo_usb_devices()
    except Exception as exc:
        print(f"[usb] Could not enumerate Nintendo USB devices: {exc}")
        devices = []

    if devices:
        print("[usb] Nintendo USB devices visible to PyUSB:")
        for vendor_id, product_id in devices:
            supported = "supported" if product_id in SUPPORTED_DEVICES else "unknown"
            print(f"      0x{vendor_id:04x}:0x{product_id:04x} {product_name(product_id)} ({supported})")
    else:
        print("[usb] No Nintendo USB devices visible to PyUSB.")

    try:
        all_usb = list(usb.core.find(find_all=True))
        print(f"[usb] PyUSB can enumerate {len(all_usb)} total USB devices.")
    except Exception as exc:
        print(f"[usb] PyUSB total enumeration failed: {exc}")

    try:
        hid_devices = [dev for dev in hid.enumerate() if dev.get("vendor_id") == NINTENDO_VENDOR_ID]
    except Exception as exc:
        print(f"[hid] Could not enumerate HID devices: {exc}")
        hid_devices = []

    if hid_devices:
        print("[hid] Nintendo HID devices visible to hidapi:")
        for dev in hid_devices:
            product_id = dev.get("product_id", 0)
            manufacturer = dev.get("manufacturer_string") or "unknown manufacturer"
            product = dev.get("product_string") or product_name(product_id)
            path = dev.get("path")
            if isinstance(path, bytes):
                path = path.decode(errors="replace")
            print(f"      0x{NINTENDO_VENDOR_ID:04x}:0x{product_id:04x} {product} - {manufacturer}")
            print(f"      path: {path}")
    else:
        print("[hid] No Nintendo HID devices visible to hidapi.")

    print("")
    print("If both USB and HID lists are empty, check the cable first: many USB-C cables charge but do not carry data.")
    print("If a Nintendo device appears with an unknown product ID, send that ID so support can be added.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.diagnose:
        return diagnose()

    print("Switch 2 Pro Controller for OpenEmu", flush=True)
    print("====================================", flush=True)
    print("[note] For native controller input, OpenEmu needs Input Monitoring permission.", flush=True)
    print("[note] System Settings > Privacy & Security > Input Monitoring > enable OpenEmu.", flush=True)
    if args.keyboard_bridge:
        print("[note] Keyboard bridge mode also needs Accessibility permission for this terminal.", flush=True)

    print("[usb] Attempting wired USB initialization...", flush=True)
    try:
        result = initialize_controller(verbose=True)
        product_id = result.product_id
    except Exception as exc:
        product_id = find_supported_hid(set(SUPPORTED_DEVICES))
        if product_id is None:
            if isinstance(exc, ControllerNotFound):
                print(f"[error] {exc}", file=sys.stderr)
            else:
                print(f"[error] USB initialization failed and no supported HID fallback was found: {exc}", file=sys.stderr)
            return 1
        print(f"[warn] USB initialization was not completed: {exc}", file=sys.stderr)
        print(f"[hid] Falling back because {product_name(product_id)} is already visible as HID.")

    print("[usb] Initialization path complete.", flush=True)
    print("[hid] Waiting for HID device...", flush=True)
    if wait_for_hid(product_id, timeout=5.0):
        print("[hid] Controller is visible as an HID device.")
    else:
        print("[warn] Controller did not appear through hidapi after initialization.", file=sys.stderr)

    if not args.no_test:
        try:
            read_hid_reports(product_id, duration=3.0)
        except Exception as exc:
            print(f"[warn] HID read test failed: {exc}", file=sys.stderr)

    if not args.no_launch:
        try:
            launch_openemu()
            time.sleep(1.0)
        except Exception as exc:
            print(f"[error] {exc}", file=sys.stderr)
            return 1

    if args.keyboard_bridge:
        profile = detect_keyboard_profile() if args.keyboard_profile == "auto" else args.keyboard_profile
        print(f"[bridge] Using OpenEmu keyboard profile: {profile}", flush=True)
        activate_openemu()
        if args.activation_delay > 0:
            print(f"[bridge] Starting in {args.activation_delay:.1f}s. Click the OpenEmu game window if needed.", flush=True)
            time.sleep(args.activation_delay)
        try:
            KeyboardBridge(
                product_id=product_id,
                profile_name=profile,
                report_offset=args.report_offset,
                stick_threshold=args.stick_threshold,
                enable_sticks=not args.no_sticks,
                enable_right_stick=args.right_stick,
                calibration_seconds=args.calibration_seconds,
            ).run_forever()
        except KeyboardInterrupt:
            print("\n[bridge] Stopped.")
        except Exception as exc:
            print(f"[error] Keyboard bridge failed: {exc}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
