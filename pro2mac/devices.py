from __future__ import annotations

from dataclasses import dataclass


NINTENDO_VENDOR_ID = 0x057E


@dataclass(frozen=True)
class NintendoDevice:
    product_id: int
    name: str


SUPPORTED_DEVICES = {
    0x2069: NintendoDevice(0x2069, "Nintendo Switch 2 Pro Controller"),
    0x2073: NintendoDevice(0x2073, "Nintendo Switch 2 GameCube Controller"),
}


def product_name(product_id: int) -> str:
    device = SUPPORTED_DEVICES.get(product_id)
    return device.name if device else f"Nintendo device 0x{product_id:04x}"

