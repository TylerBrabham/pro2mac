import Foundation

enum Switch2Control: CaseIterable {
    case a
    case b
    case x
    case y
    case l
    case r
    case zl
    case zr
    case plus
    case minus
    case leftStickClick
    case rightStickClick
    case home
    case capture
    case gripLeft
    case gripRight
    case dpadUp
    case dpadDown
    case dpadLeft
    case dpadRight
    case leftStickUp
    case leftStickDown
    case leftStickLeft
    case leftStickRight
    case rightStickUp
    case rightStickDown
    case rightStickLeft
    case rightStickRight
}

struct Switch2State {
    private var pressed = Set<Switch2Control>()

    mutating func set(_ control: Switch2Control, _ isPressed: Bool) {
        if isPressed {
            pressed.insert(control)
        } else {
            pressed.remove(control)
        }
    }

    func isPressed(_ control: Switch2Control) -> Bool {
        pressed.contains(control)
    }
}

struct Switch2Parser {
    static func parseBLE(_ data: Data) -> GamepadReport? {
        let bytes = [UInt8](data)
        guard bytes.count >= 12 else {
            return nil
        }

        let b3 = bytes[3]
        let b4 = bytes[4]
        let b5 = bytes[5]

        var report = GamepadReport()

        // Buttons 1-8: A, B, X, Y, L, R, ZL, ZR.
        if b3 & 0x08 != 0 { report.buttons1 |= 1 << 0 }
        if b3 & 0x04 != 0 { report.buttons1 |= 1 << 1 }
        if b3 & 0x02 != 0 { report.buttons1 |= 1 << 2 }
        if b3 & 0x01 != 0 { report.buttons1 |= 1 << 3 }
        if b4 & 0x40 != 0 { report.buttons1 |= 1 << 4 }
        if b4 & 0x02 != 0 { report.buttons1 |= 1 << 5 }
        if b4 & 0x80 != 0 { report.buttons1 |= 1 << 6 }
        if b4 & 0x04 != 0 { report.buttons1 |= 1 << 7 }

        // Buttons 9-16: +, -, LS, RS, Home, Capture, GL, GR.
        if b3 & 0x20 != 0 { report.buttons2 |= 1 << 0 }
        if b4 & 0x01 != 0 { report.buttons2 |= 1 << 1 }
        if b4 & 0x08 != 0 { report.buttons2 |= 1 << 2 }
        if b4 & 0x10 != 0 { report.buttons2 |= 1 << 3 }
        if b3 & 0x10 != 0 { report.buttons2 |= 1 << 4 }
        if b3 & 0x40 != 0 { report.buttons2 |= 1 << 5 }
        if b5 & 0x10 != 0 { report.buttons2 |= 1 << 6 }
        if b5 & 0x20 != 0 { report.buttons2 |= 1 << 7 }

        let hat = b5 & 0x0F
        report.hat = hat <= 7 ? hat : 8

        let lxRaw = Int(((bytes[7] & 0x0F) << 8) | bytes[6])
        let lyRaw = Int((bytes[8] << 4) | ((bytes[7] & 0xF0) >> 4))
        let rxRaw = Int(((bytes[10] & 0x0F) << 8) | bytes[9])
        let ryRaw = Int((bytes[11] << 4) | ((bytes[10] & 0xF0) >> 4))

        report.leftX = scaleAxis(lxRaw)
        report.leftY = scaleAxis(lyRaw)
        report.rightX = scaleAxis(rxRaw)
        report.rightY = scaleAxis(ryRaw)

        return report
    }

    static func parseBLEState(_ data: Data) -> Switch2State? {
        let bytes = [UInt8](data)
        guard bytes.count >= 12 else {
            return nil
        }

        let b3 = bytes[3]
        let b4 = bytes[4]
        let b5 = bytes[5]
        var state = Switch2State()

        state.set(.a, b3 & 0x08 != 0)
        state.set(.b, b3 & 0x04 != 0)
        state.set(.x, b3 & 0x02 != 0)
        state.set(.y, b3 & 0x01 != 0)
        state.set(.plus, b3 & 0x20 != 0)
        state.set(.home, b3 & 0x10 != 0)
        state.set(.capture, b3 & 0x40 != 0)

        state.set(.minus, b4 & 0x01 != 0)
        state.set(.r, b4 & 0x02 != 0)
        state.set(.zr, b4 & 0x04 != 0)
        state.set(.leftStickClick, b4 & 0x08 != 0)
        state.set(.rightStickClick, b4 & 0x10 != 0)
        state.set(.l, b4 & 0x40 != 0)
        state.set(.zl, b4 & 0x80 != 0)

        let hat = b5 & 0x0F
        state.set(.dpadUp, [0, 1, 7].contains(hat))
        state.set(.dpadRight, [1, 2, 3].contains(hat))
        state.set(.dpadDown, [3, 4, 5].contains(hat))
        state.set(.dpadLeft, [5, 6, 7].contains(hat))
        state.set(.gripLeft, b5 & 0x10 != 0)
        state.set(.gripRight, b5 & 0x20 != 0)

        let lxRaw = Int(((bytes[7] & 0x0F) << 8) | bytes[6])
        let lyRaw = Int((bytes[8] << 4) | ((bytes[7] & 0xF0) >> 4))
        let rxRaw = Int(((bytes[10] & 0x0F) << 8) | bytes[9])
        let ryRaw = Int((bytes[11] << 4) | ((bytes[10] & 0xF0) >> 4))

        let deadzone = 0x300
        let center = 0x800
        state.set(.leftStickLeft, lxRaw < center - deadzone)
        state.set(.leftStickRight, lxRaw > center + deadzone)
        state.set(.leftStickUp, lyRaw < center - deadzone)
        state.set(.leftStickDown, lyRaw > center + deadzone)
        state.set(.rightStickLeft, rxRaw < center - deadzone)
        state.set(.rightStickRight, rxRaw > center + deadzone)
        state.set(.rightStickUp, ryRaw < center - deadzone)
        state.set(.rightStickDown, ryRaw > center + deadzone)

        return state
    }

    private static func scaleAxis(_ value: Int) -> UInt8 {
        let clamped = max(0, min(4095, value))
        return UInt8((clamped * 255) / 4095)
    }
}
