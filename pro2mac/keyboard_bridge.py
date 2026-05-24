from __future__ import annotations

import time
from dataclasses import dataclass, field

import hid
from pynput.keyboard import Controller, Key

from .devices import NINTENDO_VENDOR_ID


OPENEMU_PROFILES = {
    "nes": {
        "A": "a",
        "B": "s",
        "PLUS": Key.enter,
        "MINUS": Key.shift,
        "DUP": Key.up,
        "DDOWN": Key.down,
        "DLEFT": Key.left,
        "DRIGHT": Key.right,
        "LUP": Key.up,
        "LDOWN": Key.down,
        "LLEFT": Key.left,
        "LRIGHT": Key.right,
    },
    "snes": {
        "A": "d",
        "B": "s",
        "X": "w",
        "Y": "a",
        "L": "e",
        "R": "q",
        "PLUS": Key.enter,
        "MINUS": Key.shift,
        "DUP": Key.up,
        "DDOWN": Key.down,
        "DLEFT": Key.left,
        "DRIGHT": Key.right,
        "LUP": Key.up,
        "LDOWN": Key.down,
        "LLEFT": Key.left,
        "LRIGHT": Key.right,
    },
    "gba": {
        "A": "d",
        "B": "s",
        "L": "q",
        "R": "e",
        "PLUS": Key.enter,
        "MINUS": Key.shift,
        "DUP": Key.up,
        "DDOWN": Key.down,
        "DLEFT": Key.left,
        "DRIGHT": Key.right,
        "LUP": Key.up,
        "LDOWN": Key.down,
        "LLEFT": Key.left,
        "LRIGHT": Key.right,
    },
    "n64": {
        "A": "v",
        "B": "z",
        "X": "h",
        "Y": "k",
        "L": "q",
        "PLUS": Key.enter,
        "DUP": "w",
        "DDOWN": "s",
        "DLEFT": "a",
        "DRIGHT": "d",
        "LUP": Key.up,
        "LDOWN": Key.down,
        "LLEFT": Key.left,
        "LRIGHT": Key.right,
        "RUP": "h",
        "RDOWN": "k",
        "RLEFT": "j",
        "RRIGHT": "l",
    },
    "gc": {
        "A": "x",
        "B": "z",
        "X": "s",
        "Y": "a",
        "L": "q",
        "R": "d",
        "ZL": "f",
        "ZR": "f",
        "PLUS": Key.enter,
        "DUP": Key.up,
        "DDOWN": Key.down,
        "DLEFT": Key.left,
        "DRIGHT": Key.right,
        "LUP": Key.up,
        "LDOWN": Key.down,
        "LLEFT": Key.left,
        "LRIGHT": Key.right,
    },
}


@dataclass
class KeyboardBridge:
    product_id: int
    profile_name: str
    report_offset: int = 0
    stick_threshold: float = 0.65
    enable_sticks: bool = True
    enable_right_stick: bool = False
    calibration_seconds: float = 1.0
    keyboard: Controller = field(default_factory=Controller)
    pressed: set = field(default_factory=set)
    left_center: tuple[float, float] = (2048.0, 2048.0)
    right_center: tuple[float, float] = (2048.0, 2048.0)

    @property
    def keys(self) -> dict:
        return OPENEMU_PROFILES[self.profile_name]

    def press_or_release(self, key, active: bool) -> None:
        if active and key not in self.pressed:
            self.pressed.add(key)
            self.keyboard.press(key)
        elif not active and key in self.pressed:
            self.pressed.remove(key)
            self.keyboard.release(key)

    def release_all(self) -> None:
        for key in list(self.pressed):
            try:
                self.keyboard.release(key)
            except Exception:
                pass
        self.pressed.clear()

    def raw_sticks(self, report: list[int]) -> tuple[int, int, int, int] | None:
        data = report[self.report_offset :]
        if len(data) < 11:
            return None

        lx_raw = data[5] | ((data[6] & 0x0F) << 8)
        ly_raw = ((data[6] & 0xF0) >> 4) | (data[7] << 4)
        rx_raw = data[8] | ((data[9] & 0x0F) << 8)
        ry_raw = ((data[9] & 0xF0) >> 4) | (data[10] << 4)
        return lx_raw, ly_raw, rx_raw, ry_raw

    def calibrate(self, device: hid.device) -> None:
        if not self.enable_sticks or self.calibration_seconds <= 0:
            return

        print(f"[bridge] Calibrating neutral sticks for {self.calibration_seconds:.1f}s. Do not touch the sticks.")
        samples = []
        deadline = time.monotonic() + self.calibration_seconds
        while time.monotonic() < deadline:
            report = device.read(64)
            if report:
                sticks = self.raw_sticks(report)
                if sticks is not None:
                    samples.append(sticks)
            time.sleep(0.005)

        if len(samples) < 5:
            print("[bridge] Not enough reports to calibrate sticks; using default centers.")
            return

        self.left_center = (
            sum(sample[0] for sample in samples) / len(samples),
            sum(sample[1] for sample in samples) / len(samples),
        )
        self.right_center = (
            sum(sample[2] for sample in samples) / len(samples),
            sum(sample[3] for sample in samples) / len(samples),
        )
        print(
            "[bridge] Stick centers: "
            f"L=({self.left_center[0]:.0f},{self.left_center[1]:.0f}) "
            f"R=({self.right_center[0]:.0f},{self.right_center[1]:.0f})"
        )

    def handle_report(self, report: list[int]) -> None:
        data = report[self.report_offset :]
        if len(data) < 11:
            return

        b2, b3, b4 = data[2], data[3], data[4]
        key_states = {
            "B": bool(b2 & 0x01),
            "A": bool(b2 & 0x02),
            "Y": bool(b2 & 0x04),
            "X": bool(b2 & 0x08),
            "R": bool(b2 & 0x10),
            "ZR": bool(b2 & 0x20),
            "PLUS": bool(b2 & 0x40),
            "RS": bool(b2 & 0x80),
            "DDOWN": bool(b3 & 0x01),
            "DRIGHT": bool(b3 & 0x02),
            "DLEFT": bool(b3 & 0x04),
            "DUP": bool(b3 & 0x08),
            "L": bool(b3 & 0x10),
            "ZL": bool(b3 & 0x20),
            "MINUS": bool(b3 & 0x40),
            "LS": bool(b3 & 0x80),
            "HOME": bool(b4 & 0x01),
            "GR": bool(b4 & 0x04),
            "GL": bool(b4 & 0x08),
            "CAPTURE": bool(b4 & 0x10),
        }

        for button, active in key_states.items():
            key = self.keys.get(button)
            if key is not None:
                self.press_or_release(key, active)

        if not self.enable_sticks:
            return

        sticks = self.raw_sticks(report)
        if sticks is None:
            return

        lx_raw, ly_raw, rx_raw, ry_raw = sticks
        lx = (lx_raw - self.left_center[0]) / 2048.0
        ly = (ly_raw - self.left_center[1]) / 2048.0

        stick_states = {
            "LUP": ly > self.stick_threshold,
            "LDOWN": ly < -self.stick_threshold,
            "LLEFT": lx < -self.stick_threshold,
            "LRIGHT": lx > self.stick_threshold,
        }
        if self.enable_right_stick:
            rx = (rx_raw - self.right_center[0]) / 2048.0
            ry = (ry_raw - self.right_center[1]) / 2048.0
            stick_states.update(
                {
                    "RUP": ry > self.stick_threshold,
                    "RDOWN": ry < -self.stick_threshold,
                    "RLEFT": rx < -self.stick_threshold,
                    "RRIGHT": rx > self.stick_threshold,
                }
            )

        for direction, active in stick_states.items():
            key = self.keys.get(direction)
            if key is not None:
                self.press_or_release(key, active)

    def run_forever(self) -> None:
        device = hid.device()
        device.open(NINTENDO_VENDOR_ID, self.product_id)
        device.set_nonblocking(True)
        print(f"[bridge] Keyboard bridge is active with OpenEmu '{self.profile_name}' profile.")
        if not self.enable_right_stick:
            print("[bridge] Right-stick output is disabled to avoid USB report drift.")
        print("[bridge] Keep this terminal open. Press Ctrl-C here to stop it.")
        self.calibrate(device)
        try:
            while True:
                report = device.read(64)
                if report:
                    self.handle_report(report)
                time.sleep(0.005)
        finally:
            self.release_all()
            device.close()
