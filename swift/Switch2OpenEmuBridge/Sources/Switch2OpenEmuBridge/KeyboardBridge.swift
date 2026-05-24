import CoreGraphics
import Foundation

final class KeyboardBridge {
    private var previous = Switch2State()

    // OpenEmu common defaults. This is intentionally conservative: D-pad and
    // left stick share arrow keys, which works for NES/SNES/GBA/N64 analog.
    private let keyMap: [Switch2Control: CGKeyCode] = [
        .a: 0x00,       // A
        .b: 0x01,       // S
        .x: 0x0D,       // W
        .y: 0x02,       // D
        .l: 0x0C,       // Q
        .r: 0x0E,       // E
        .plus: 0x24,    // Return
        .minus: 0x38,   // Shift
        .dpadUp: 0x7E,
        .dpadDown: 0x7D,
        .dpadLeft: 0x7B,
        .dpadRight: 0x7C,
        .leftStickUp: 0x7E,
        .leftStickDown: 0x7D,
        .leftStickLeft: 0x7B,
        .leftStickRight: 0x7C
    ]

    func apply(_ state: Switch2State) {
        for control in Switch2Control.allCases {
            let isPressed = state.isPressed(control)
            let wasPressed = previous.isPressed(control)
            guard isPressed != wasPressed, let keyCode = keyMap[control] else {
                continue
            }
            postKey(keyCode, down: isPressed)
        }
        previous = state
    }

    private func postKey(_ keyCode: CGKeyCode, down: Bool) {
        guard let event = CGEvent(keyboardEventSource: nil, virtualKey: keyCode, keyDown: down) else {
            return
        }
        event.post(tap: .cghidEventTap)
    }
}
