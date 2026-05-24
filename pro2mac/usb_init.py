from __future__ import annotations

import sys
import time
from dataclasses import dataclass

import usb.core
import usb.util

from .devices import NINTENDO_VENDOR_ID, SUPPORTED_DEVICES, product_name


USB_INTERFACE = 1

# Initialization sequence adapted from Switch2ProMac's pro2steam.sh.
COMMANDS = [
    bytes([0x03, 0x91, 0x00, 0x0D, 0x00, 0x08, 0x00, 0x00, 0x01, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]),
    bytes([0x07, 0x91, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00]),
    bytes([0x16, 0x91, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00]),
    bytes([0x15, 0x91, 0x00, 0x01, 0x00, 0x0E, 0x00, 0x00, 0x00, 0x02, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]),
    bytes([0x15, 0x91, 0x00, 0x02, 0x00, 0x11, 0x00, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]),
    bytes([0x15, 0x91, 0x00, 0x03, 0x00, 0x01, 0x00, 0x00, 0x00]),
    bytes([0x09, 0x91, 0x00, 0x07, 0x00, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]),
    bytes([0x0C, 0x91, 0x00, 0x02, 0x00, 0x04, 0x00, 0x00, 0x27, 0x00, 0x00, 0x00]),
    bytes([0x11, 0x91, 0x00, 0x03, 0x00, 0x00, 0x00, 0x00]),
    bytes([0x0A, 0x91, 0x00, 0x08, 0x00, 0x14, 0x00, 0x00, 0x01, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x35, 0x00, 0x46, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]),
    bytes([0x0C, 0x91, 0x00, 0x04, 0x00, 0x04, 0x00, 0x00, 0x27, 0x00, 0x00, 0x00]),
    bytes([0x03, 0x91, 0x00, 0x0A, 0x00, 0x04, 0x00, 0x00, 0x09, 0x00, 0x00, 0x00]),
    bytes([0x10, 0x91, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00]),
    bytes([0x01, 0x91, 0x00, 0x0C, 0x00, 0x00, 0x00, 0x00]),
    bytes([0x03, 0x91, 0x00, 0x01, 0x00, 0x00, 0x00]),
    bytes([0x0A, 0x91, 0x00, 0x02, 0x00, 0x04, 0x00, 0x00, 0x03, 0x00, 0x00]),
    bytes([0x09, 0x91, 0x00, 0x07, 0x00, 0x08, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]),
]


@dataclass
class InitResult:
    product_id: int
    product_name: str
    initialized: bool


class ControllerNotFound(RuntimeError):
    pass


def list_nintendo_usb_devices() -> list[tuple[int, int]]:
    try:
        devices = usb.core.find(find_all=True, idVendor=NINTENDO_VENDOR_ID)
    except usb.core.NoBackendError as exc:
        raise RuntimeError("PyUSB could not find a libusb backend. Install it with: brew install libusb") from exc
    return [(dev.idVendor, dev.idProduct) for dev in devices]


def _find_supported_device():
    for product_id in SUPPORTED_DEVICES:
        try:
            device = usb.core.find(idVendor=NINTENDO_VENDOR_ID, idProduct=product_id)
        except usb.core.NoBackendError as exc:
            raise RuntimeError("PyUSB could not find a libusb backend. Install it with: brew install libusb") from exc
        if device is not None:
            return device, product_id
    return None, None


def initialize_controller(verbose: bool = True) -> InitResult:
    device, product_id = _find_supported_device()
    if device is None or product_id is None:
        found = ", ".join(f"0x{vid:04x}:0x{pid:04x}" for vid, pid in list_nintendo_usb_devices())
        suffix = f" Found Nintendo USB devices: {found}." if found else ""
        raise ControllerNotFound(
            "Switch 2 controller not found over USB. Connect it with a data-capable USB cable and turn it on."
            + suffix
        )

    if verbose:
        print(f"[usb] Found {product_name(product_id)} (0x{NINTENDO_VENDOR_ID:04x}:0x{product_id:04x})")

    try:
        try:
            device.set_configuration()
        except usb.core.USBError:
            pass

        config = device.get_active_configuration()
        interface = config[(USB_INTERFACE, 0)]
        endpoint_out = None
        endpoint_in = None

        for endpoint in interface:
            direction = usb.util.endpoint_direction(endpoint.bEndpointAddress)
            if direction == usb.util.ENDPOINT_OUT:
                endpoint_out = endpoint.bEndpointAddress
            elif direction == usb.util.ENDPOINT_IN:
                endpoint_in = endpoint.bEndpointAddress

        if endpoint_out is None:
            raise RuntimeError("Could not find the controller USB bulk OUT endpoint.")

        for index, command in enumerate(COMMANDS, start=1):
            if verbose:
                print(f"[usb] Sending init command {index}/{len(COMMANDS)}")
            device.write(endpoint_out, command, timeout=1000)
            if endpoint_in is not None:
                try:
                    time.sleep(0.01)
                    device.read(endpoint_in, 64, timeout=100)
                except usb.core.USBTimeoutError:
                    pass
            time.sleep(0.05)

        return InitResult(product_id=product_id, product_name=product_name(product_id), initialized=True)
    except usb.core.USBError as exc:
        raise RuntimeError(
            f"USB initialization failed: {exc}. If this is an access error, grant Terminal USB/Input access "
            "in System Settings > Privacy & Security or retry with sudo."
        ) from exc
    finally:
        try:
            usb.util.release_interface(device, USB_INTERFACE)
            usb.util.dispose_resources(device)
        except Exception:
            print("[usb] Warning: failed to release USB interface cleanly.", file=sys.stderr)
