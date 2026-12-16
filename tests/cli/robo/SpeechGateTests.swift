// Compile with scripts/macos/Dictation.swift on macOS. No microphone access required.
import Foundation

@main
struct SpeechGateTests {
    static func main() {
        for rate in [16_000.0, 44_100.0, 48_000.0] {
            var gate = SpeechGate()
            func feed(_ milliseconds: Int, _ level: Double) -> [SpeechGate.Edge] {
                var remaining = Int(rate * Double(milliseconds) / 1000)
                var events: [SpeechGate.Edge] = []
                while remaining > 0 {
                    let count = min(remaining, Int(rate / 50), 512)
                    remaining -= count
                    let edge = gate.consume(rms: level, seconds: Double(count) / rate)
                    if edge != .speaking && edge != .idle { events.append(edge) }
                }
                return events
            }
            precondition(feed(1000, 0.002).isEmpty)
            precondition(feed(60, 0.4).isEmpty)
            precondition(feed(200, 0.001).isEmpty)
            for _ in 0..<2 {
                precondition(feed(80, 0.04) == [.start])
                precondition(feed(180, 0.001) == [.pause])
                precondition(feed(320, 0.09).isEmpty)
                precondition(feed(400, 0.001) == [.pause])
                precondition(feed(20, 0.001) == [.end])
                precondition(feed(400, 0.001).isEmpty)
            }
            precondition(feed(20000, 0.08).first == .start)
            precondition(feed(30, 0.08).contains(.limit))
        }
        print("Speech gate passed at 16, 44.1 and 48 kHz")
    }
}
