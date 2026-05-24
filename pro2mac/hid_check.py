from __future__ import annotations

import time

import hid

from .devices import NINTENDO_VENDOR_ID, product_name


def enumerate_hid(product_id: int | None = None) -> list[dict]:
    if product_id is None:
        return list(hid.enumerate(NINTENDO_VENDOR_ID))
    return list(hid.enumerate(NINTENDO_VENDOR_ID, product_id))


def find_supported_hid(product_ids: set[int]) -> int | None:
    for device in enumerate_hid():
        product_id = device.get("product_id")
        if product_id in product_ids:
            return product_id
    return None


def wait_for_hid(product_id: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if enumerate_hid(product_id):
            return True
        time.sleep(0.2)
    return False


def read_hid_reports(product_id: int, duration: float = 3.0) -> int:
    hid_devices = enumerate_hid(product_id)
    if not hid_devices:
        raise RuntimeError(f"No HID devices found for product ID 0x{product_id:04x}.")

    device = hid.device()
    last_error = None
    for info in hid_devices:
        path = info.get("path")
        if not path:
            continue
        try:
            device.open_path(path)
            break
        except OSError as exc:
            last_error = exc
    else:
        try:
            device.open(NINTENDO_VENDOR_ID, product_id)
        except OSError as exc:
            raise RuntimeError(f"Could not open HID device: {exc or last_error}") from exc

    device.set_nonblocking(True)

    print(f"[hid] Reading {product_name(product_id)} reports for {duration:.1f}s.")
    print("[hid] Press a few buttons or move a stick.")

    start = time.monotonic()
    count = 0
    last_report = None
    try:
        while time.monotonic() - start < duration:
            report = device.read(64)
            if report:
                count += 1
                if report != last_report:
                    preview = " ".join(f"{byte:02X}" for byte in report[:24])
                    print(f"[hid] Report {count}: {preview}")
                    last_report = report
            time.sleep(0.01)
    finally:
        device.close()

    print(f"[hid] Received {count} reports.")
    return count
