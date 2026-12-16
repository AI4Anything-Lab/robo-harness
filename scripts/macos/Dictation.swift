import AVFoundation
import Speech

// One explicitly started utterance at a time. Never fall back to remote recognition.
final class Dictation {
    private var ticket: String?
    private var engine: AVAudioEngine?
    private var recognizer: SFSpeechRecognizer?
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var recognition: SFSpeechRecognitionTask?
    var publish: ((String, String, String) -> Void)?

    func start(_ id: String, language: String) {
        cancel()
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
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else {
            finish(id, "unavailable")
            return
        }
        let stream = SFSpeechAudioBufferRecognitionRequest()
        stream.requiresOnDeviceRecognition = true
        stream.shouldReportPartialResults = true
        stream.taskHint = .confirmation
        stream.contextualStrings = ["一号", "二号", "悬停", "堆叠", "红块", "绿块", "stop", "hover", "stack"]
        engine = audio
        request = stream
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
            stream.append(buffer)
        }
        recognition = local.recognitionTask(with: stream) { [weak self] result, error in
            DispatchQueue.main.async {
                guard let self, self.ticket == id else { return }
                if let result {
                    let text = result.bestTranscription.formattedString
                    if result.isFinal { self.finish(id, "final", text) }
                    else { self.publish?(id, "partial", text) }
                } else if error != nil { self.finish(id, "unavailable") }
            }
        }
        do {
            audio.prepare()
            try audio.start()
            publish?(id, "listening", "")
            DispatchQueue.main.asyncAfter(deadline:.now()+15) { [weak self] in
                if self?.ticket == id { self?.finish(id, "timeout") }
            }
        } catch { finish(id, "unavailable") }
    }

    func end(_ id: String) {
        guard ticket == id else { return }
        guard engine != nil else { finish(id, "cancel"); return }
        stopAudio()
        publish?(id, "finishing", "")
        DispatchQueue.main.asyncAfter(deadline:.now()+3) { [weak self] in
            if self?.ticket == id { self?.finish(id, "timeout") }
        }
    }

    private func finish(_ id: String, _ state: String, _ text: String = "") {
        cancel()
        publish?(id, state, text)
    }
    private func stopAudio() {
        engine?.stop()
        engine?.inputNode.removeTap(onBus: 0)
        engine = nil
        request?.endAudio()
        request = nil
    }
    func cancel() {
        ticket = nil
        stopAudio()
        recognition?.cancel()
        recognition = nil
        recognizer = nil
    }
}
