import AVFoundation
import Speech

// Elapsed audio time, independent of device rate and the actual tap buffer size.
struct SpeechGate {
    enum Edge { case idle, start, speaking, pause, end, limit }
    private var noise = 0.0015
    private var onset = 0.0
    private var age = 0.0
    private var silence = 0.0

    mutating func consume(rms: Double, seconds: Double) -> Edge {
        let threshold = max(0.006, noise * 3)
        if age == 0 {
            if rms < threshold {
                noise += (min(rms, 0.01) - noise) * min(1, seconds * 3)
                onset = 0
                return .idle
            }
            onset += seconds
            guard onset >= 0.079 else { return .idle }
            age = onset
            onset = 0
            return .start
        }
        age += seconds
        if age >= 20 { return .limit }
        let previous = silence
        silence = rms < threshold * 0.65 ? silence + seconds : 0
        if silence >= 0.419 {
            age = 0
            silence = 0
            return .end
        }
        if previous < 0.119 && silence >= 0.119 { return .pause }
        return .speaking
    }
}

// Keep the microphone session separate from the cancellable, on-device recognition tasks.
// All state transitions run on the main queue. No audio is written to disk.
final class Dictation {
    private var ticket: String?
    private var engine: AVAudioEngine?
    private var recognizer: SFSpeechRecognizer?
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var recognition: SFSpeechRecognitionTask?
    private var continuous = false
    private var turn = 0
    private var gate = SpeechGate()
    private var lead: [AVAudioPCMBuffer] = []
    private var leadSeconds = 0.0
    private var finishing = false
    private var earlyFinal: String?
    private var configurationObserver: NSObjectProtocol?
    var publish: ((String, String, String, Int) -> Void)?

    func start(_ id: String, language: String, continuous: Bool = false) {
        cancel()
        self.continuous = continuous
        ticket = id
        guard let local = SFSpeechRecognizer(locale: Locale(identifier: language)),
              local.supportsOnDeviceRecognition else {
            finish(id, "unavailable")
            return
        }
        recognizer = local
        SFSpeechRecognizer.requestAuthorization { [weak self] access in
            DispatchQueue.main.async {
                guard let self, self.ticket == id else { return }
                guard access == .authorized else { self.finish(id, "denied"); return }
                AVCaptureDevice.requestAccess(for: .audio) { [weak self] allowed in
                    DispatchQueue.main.async {
                        guard let self, self.ticket == id else { return }
                        guard allowed else { self.finish(id, "denied"); return }
                        self.listen(id, local)
                    }
                }
            }
        }
    }

    private func listen(_ id: String, _ local: SFSpeechRecognizer) {
        let audio = AVAudioEngine()
        let input = audio.inputNode
        if continuous {
            do { try input.setVoiceProcessingEnabled(true) }
            catch { finish(id, "audio"); return }
        }
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0,
              format.commonFormat == .pcmFormatFloat32, !format.isInterleaved else {
            finish(id, "audio")
            return
        }
        engine = audio
        if !continuous { beginRecognition(id, local) }
        // A tap can deliver several windows at once. Copy channel zero before the tap returns.
        let mono = AVAudioFormat(standardFormatWithSampleRate: format.sampleRate, channels: 1)!
        let window = max(1, Int(format.sampleRate / 50))
        input.installTap(onBus: 0, bufferSize: AVAudioFrameCount(window), format: format) {
            [weak self, weak audio] buffer, _ in
            guard let samples = buffer.floatChannelData?[0] else { return }
            let count = Int(buffer.frameLength)
            for offset in stride(from: 0, to: count, by: window) {
                let size = min(window, count - offset)
                guard let chunk = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: AVAudioFrameCount(size)),
                      let dest = chunk.floatChannelData?[0] else { return }
                chunk.frameLength = AVAudioFrameCount(size)
                dest.update(from: samples.advanced(by: offset), count: size)
                DispatchQueue.main.async { [weak self, weak audio] in
                    guard let self, let audio, self.engine === audio else { return }
                    self.receive(id, local, chunk)
                }
            }
        }
        do {
            audio.prepare()
            try audio.start()
            configurationObserver = NotificationCenter.default.addObserver(
                forName: .AVAudioEngineConfigurationChange, object: audio, queue: .main
            ) { [weak self, weak audio] _ in
                guard let self, let audio, self.engine === audio else { return }
                self.finish(id, "audio")
            }
            publish?(id, "listening", "", turn)
            if continuous { armIdleTimeout(id) }
            else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 15) { [weak self] in
                    if self?.ticket == id { self?.finish(id, "timeout") }
                }
            }
        } catch { finish(id, "audio") }
    }

    private func armIdleTimeout(_ id: String) {
        let sequence = turn
        DispatchQueue.main.asyncAfter(deadline: .now() + 120) { [weak self] in
            guard let self, self.ticket == id, self.turn == sequence else { return }
            self.finish(id, "idle")
        }
    }

    private func receive(_ id: String, _ local: SFSpeechRecognizer, _ chunk: AVAudioPCMBuffer) {
        guard continuous else { request?.append(chunk); return }
        let count = Int(chunk.frameLength)
        let seconds = Double(count) / chunk.format.sampleRate
        let samples = chunk.floatChannelData![0]
        var sum: Float = 0
        for index in 0..<count { sum += samples[index] * samples[index] }
        let edge = gate.consume(rms: sqrt(Double(sum) / Double(count)), seconds: seconds)
        switch edge {
        case .idle:
            lead.append(chunk)
            leadSeconds += seconds
            while leadSeconds > 0.28, lead.count > 1 {
                leadSeconds -= Double(lead.removeFirst().frameLength) / chunk.format.sampleRate
            }
        case .start:
            // Invalidate an earlier utterance even if its final transcript hasn't arrived.
            resetRecognition()
            turn += 1
            publish?(id, "speech", "", turn)
            beginRecognition(id, local)
            for buffer in lead { request?.append(buffer) }
            lead.removeAll(keepingCapacity: true)
            leadSeconds = 0
            request?.append(chunk)
        case .pause, .speaking:
            request?.append(chunk)
            if edge == .pause { publish?(id, "pause", "", turn) }
        case .end:
            request?.append(chunk)
            finishInput(id)
        case .limit:
            finish(id, "timeout")
        }
    }

    private func beginRecognition(_ id: String, _ local: SFSpeechRecognizer) {
        let stream = SFSpeechAudioBufferRecognitionRequest()
        stream.requiresOnDeviceRecognition = true
        stream.shouldReportPartialResults = true
        stream.taskHint = continuous ? .dictation : .confirmation
        stream.contextualStrings = ["一号", "二号", "悬停", "堆叠", "红块", "绿块",
            "牛奶", "面包", "麦片", "罐头", "stop", "hover", "stack"]
        request = stream
        let sequence = turn
        recognition = local.recognitionTask(with: stream) { [weak self] result, error in
            DispatchQueue.main.async {
                guard let self, self.ticket == id, self.turn == sequence, self.recognition != nil else { return }
                if let result {
                    let text = result.bestTranscription.formattedString
                    if !result.isFinal { self.publish?(id, "partial", text, sequence) }
                    else if self.continuous && !self.finishing {
                        self.earlyFinal = text
                        self.publish?(id, "partial", text, sequence)
                    } else { self.complete(id, text) }
                } else if let error {
                    if self.continuous && (error as NSError).code == 1110 {
                        self.complete(id, "")
                    } else { self.finish(id, "unavailable") }
                }
            }
        }
    }

    func end(_ id: String) {
        guard ticket == id, !finishing else { return }
        guard engine != nil, !continuous else { finish(id, "cancel"); return }
        stopAudio()
        finishInput(id)
    }

    private func finishInput(_ id: String) {
        finishing = true
        let sequence = turn
        publish?(id, "finishing", "", sequence)
        request?.endAudio()
        if let earlyFinal { complete(id, earlyFinal); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in
            guard let self, self.ticket == id, self.turn == sequence, self.finishing else { return }
            if self.continuous { self.complete(id, "") }
            else { self.finish(id, "timeout") }
        }
    }

    private func complete(_ id: String, _ text: String) {
        guard continuous else { finish(id, "final", text); return }
        if !finishing { gate = SpeechGate() }
        resetRecognition()
        publish?(id, "final", text, turn)
        armIdleTimeout(id)
    }

    private func finish(_ id: String, _ state: String, _ text: String = "") {
        let sequence = turn
        cancel()
        publish?(id, state, text, sequence)
    }

    private func stopAudio() {
        if let configurationObserver { NotificationCenter.default.removeObserver(configurationObserver) }
        configurationObserver = nil
        engine?.stop()
        engine?.inputNode.removeTap(onBus: 0)
        engine = nil
    }

    private func resetRecognition() {
        finishing = false
        earlyFinal = nil
        recognition?.cancel()
        recognition = nil
        request = nil
    }

    func cancel() {
        ticket = nil
        stopAudio()
        resetRecognition()
        recognizer = nil
        gate = SpeechGate()
        turn = 0
        lead.removeAll()
        leadSeconds = 0
    }
}
