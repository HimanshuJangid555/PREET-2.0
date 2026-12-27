import AppKit
import AVFoundation
import CoreAudio
import Foundation
import Speech
import WebKit

struct AudioDeviceEntry {
    let deviceID: AudioDeviceID
    let uid: String
    let name: String
    let isInput: Bool
    let isOutput: Bool
    let isBuiltIn: Bool
}

enum PreetAudioRouter {
    static func listDevices() -> [AudioDeviceEntry] {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDevices,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var dataSize: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &dataSize) == noErr else { return [] }
        let count = Int(dataSize) / MemoryLayout<AudioDeviceID>.size
        var ids = [AudioDeviceID](repeating: 0, count: count)
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &dataSize, &ids) == noErr else { return [] }

        var result: [AudioDeviceEntry] = []
        for id in ids {
            let uid = getStringProp(id: id, selector: kAudioDevicePropertyDeviceUID) ?? ""
            let name = getStringProp(id: id, selector: kAudioObjectPropertyName) ?? "Audio Device"
            let inCh = channelCount(id: id, scope: kAudioDevicePropertyScopeInput)
            let outCh = channelCount(id: id, scope: kAudioDevicePropertyScopeOutput)
            var tType: UInt32 = 0
            var tSize = UInt32(MemoryLayout<UInt32>.size)
            var tAddr = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyTransportType, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
            _ = AudioObjectGetPropertyData(id, &tAddr, 0, nil, &tSize, &tType)
            let builtIn = (tType == kAudioDeviceTransportTypeBuiltIn)
            if inCh > 0 || outCh > 0 {
                result.append(AudioDeviceEntry(deviceID: id, uid: uid, name: name, isInput: inCh > 0, isOutput: outCh > 0, isBuiltIn: builtIn))
            }
        }
        return result
    }

    static func defaultDeviceID(isInput: Bool) -> AudioDeviceID {
        var addr = AudioObjectPropertyAddress(
            mSelector: isInput ? kAudioHardwarePropertyDefaultInputDevice : kAudioHardwarePropertyDefaultOutputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var id: AudioDeviceID = 0
        var sz = UInt32(MemoryLayout<AudioDeviceID>.size)
        _ = AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &sz, &id)
        return id
    }

    static func setDefaultDevice(uid: String, isInput: Bool) -> Bool {
        guard let dev = listDevices().first(where: { $0.uid == uid && (isInput ? $0.isInput : $0.isOutput) }) else { return false }
        var id = dev.deviceID
        var addr = AudioObjectPropertyAddress(
            mSelector: isInput ? kAudioHardwarePropertyDefaultInputDevice : kAudioHardwarePropertyDefaultOutputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        let st = AudioObjectSetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, UInt32(MemoryLayout<AudioDeviceID>.size), &id)
        return st == noErr
    }

    static func applyPolicy(micPolicy: String, preferredMicUid: String, speakerPolicy: String, preferredSpeakerUid: String) {
        let devs = listDevices()
        if micPolicy == "preferred", !preferredMicUid.isEmpty {
            _ = setDefaultDevice(uid: preferredMicUid, isInput: true)
        } else if micPolicy == "system_only" {
            if let builtIn = devs.first(where: { $0.isInput && $0.isBuiltIn }) {
                if defaultDeviceID(isInput: true) != builtIn.deviceID {
                    _ = setDefaultDevice(uid: builtIn.uid, isInput: true)
                }
            }
        }
        if speakerPolicy == "preferred", !preferredSpeakerUid.isEmpty {
            _ = setDefaultDevice(uid: preferredSpeakerUid, isInput: false)
        }
    }

    static func devicesJSON() -> [String: Any] {
        let devs = listDevices()
        let defIn = defaultDeviceID(isInput: true)
        let defOut = defaultDeviceID(isInput: false)
        let ins = devs.filter { $0.isInput }.map { ["uid": $0.uid, "name": $0.name, "builtIn": $0.isBuiltIn, "active": $0.deviceID == defIn] as [String: Any] }
        let outs = devs.filter { $0.isOutput }.map { ["uid": $0.uid, "name": $0.name, "builtIn": $0.isBuiltIn, "active": $0.deviceID == defOut] as [String: Any] }
        return ["inputs": ins, "outputs": outs]
    }

    private static func getStringProp(id: AudioDeviceID, selector: AudioObjectPropertySelector) -> String? {
        var addr = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        var cfStr: Unmanaged<CFString>?
        var sz = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        guard AudioObjectGetPropertyData(id, &addr, 0, nil, &sz, &cfStr) == noErr, let str = cfStr?.takeRetainedValue() else { return nil }
        return str as String
    }

    private static func channelCount(id: AudioDeviceID, scope: AudioObjectPropertyScope) -> Int {
        var addr = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyStreamConfiguration, mScope: scope, mElement: kAudioObjectPropertyElementMain)
        var sz: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(id, &addr, 0, nil, &sz) == noErr, sz > 0 else { return 0 }
        let raw = UnsafeMutableRawPointer.allocate(byteCount: Int(sz), alignment: MemoryLayout<AudioBufferList>.alignment)
        defer { raw.deallocate() }
        guard AudioObjectGetPropertyData(id, &addr, 0, nil, &sz, raw) == noErr else { return 0 }
        let abl = raw.bindMemory(to: AudioBufferList.self, capacity: 1)
        let buffers = UnsafeMutableAudioBufferListPointer(abl)
        return buffers.reduce(0) { $0 + Int($1.mNumberChannels) }
    }
}

final class PreetVoiceBridge: NSObject, AVSpeechSynthesizerDelegate {
    private let synthesizer = AVSpeechSynthesizer()
    private let audioEngine = AVAudioEngine()
    private var speechRecognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US")) ?? SFSpeechRecognizer(locale: Locale(identifier: "en-IN"))
    private var recognitionRequest: SFSpeechAudioBufferRecognitionRequest?
    private var recognitionTask: SFSpeechRecognitionTask?
    private var silenceTimer: Timer?
    private var speechWatchdog: Timer?
    private var sessionGeneration: Int = 0
    private var latestTranscript = ""
    private var lastSpokenText = ""
    private var lastSpeechEndedAt = Date.distantPast
    private var isListening = false
    private var preferOnDeviceSpeech = true
    private var enrollTimer: Timer?
    private var featureSamples: [[Double]] = []
    weak var webView: WKWebView?
    weak var companionWebView: WKWebView?

    override init() {
        super.init()
        synthesizer.delegate = self
    }

    private func selectSweetFemaleVoice(lang: String) -> AVSpeechSynthesisVoice? {
        let voices = AVSpeechSynthesisVoice.speechVoices()
        if lang.hasPrefix("hi") {
            let hiNames = ["Kiyara", "Lekha"]
            for name in hiNames {
                if let v = voices.first(where: { $0.name.localizedCaseInsensitiveContains(name) && $0.language.hasPrefix("hi") && ($0.quality == .enhanced || $0.quality == .premium) }) {
                    return v
                }
                if let v = voices.first(where: { $0.name.localizedCaseInsensitiveContains(name) && $0.language.hasPrefix("hi") }) {
                    return v
                }
            }
            if let femaleHi = voices.first(where: { $0.language.hasPrefix("hi") && $0.gender == .female }) {
                return femaleHi
            }
            if let anyHi = AVSpeechSynthesisVoice(language: "hi-IN") { return anyHi }
        }
        let preferredNames = ["Isha", "Sangeeta", "Veena", "Kiyara", "Ava", "Zoe", "Samantha", "Allison", "Victoria", "Karen", "Tessa", "Moira"]
        for quality in [AVSpeechSynthesisVoiceQuality.premium, AVSpeechSynthesisVoiceQuality.enhanced] {
            for name in preferredNames {
                if let v = voices.first(where: { $0.name.localizedCaseInsensitiveContains(name) && $0.language.hasPrefix("en") && $0.quality == quality }) {
                    return v
                }
            }
        }
        if let anyNeuralEn = voices.first(where: { $0.language.hasPrefix("en") && $0.gender == .female && ($0.quality == .premium || $0.quality == .enhanced) }) {
            return anyNeuralEn
        }
        // Prefer smooth compact Samantha over super-compact / synthetic Eloquence voices
        if let sam = voices.first(where: { $0.name.localizedCaseInsensitiveContains("Samantha") && $0.language == "en-US" }) {
            return sam
        }
        for name in preferredNames {
            if let v = voices.first(where: { $0.name.localizedCaseInsensitiveContains(name) && $0.language.hasPrefix("en") && !$0.identifier.contains("eloquence") }) {
                return v
            }
        }
        if let femaleEn = voices.first(where: { $0.language.hasPrefix("en") && $0.gender == .female && !$0.identifier.contains("eloquence") }) {
            return femaleEn
        }
        return AVSpeechSynthesisVoice(language: "en-US") ?? AVSpeechSynthesisVoice(language: "en-IN")
    }

    func emitToWeb(event: String, payload: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: payload),
              let json = String(data: data, encoding: .utf8) else { return }
        let js = "window.__preetNativeEvent && window.__preetNativeEvent('\(event)', \(json));"
        DispatchQueue.main.async {
            self.webView?.evaluateJavaScript(js, completionHandler: nil)
            self.companionWebView?.evaluateJavaScript(js, completionHandler: nil)
        }
    }

    private var speechActiveFrames: Int = 0
    private var speechGateOpened = false
    private var lastConfidence: Float = 1.0
    private var hasSubmittedCurrent = false

    private func teardownListeningEngine(resetEngine: Bool = false) {
        silenceTimer?.invalidate()
        silenceTimer = nil
        if audioEngine.isRunning {
            audioEngine.stop()
        }
        audioEngine.inputNode.removeTap(onBus: 0)
        if resetEngine {
            audioEngine.reset()
        }
        recognitionRequest?.endAudio()
        recognitionTask?.cancel()
        recognitionRequest = nil
        recognitionTask = nil
        isListening = false
        speechActiveFrames = 0
        speechGateOpened = false
    }

    func speak(_ text: String, lang: String = "en-US") {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            emitToWeb(event: "speaking", payload: ["active": false])
            return
        }

        DispatchQueue.main.async {
            self.lastSpokenText = trimmed.lowercased()
            self.sessionGeneration += 1
            if self.isListening {
                self.emitToWeb(event: "listening", payload: ["active": false])
            }
            self.teardownListeningEngine()
            self.speechWatchdog?.invalidate()

            if self.synthesizer.isSpeaking {
                self.synthesizer.stopSpeaking(at: .immediate)
            }
            let utterance = AVSpeechUtterance(string: trimmed)
            utterance.voice = self.selectSweetFemaleVoice(lang: lang)
            utterance.rate = 0.50
            utterance.pitchMultiplier = 1.03
            utterance.volume = 1.0
            utterance.preUtteranceDelay = 0.02
            utterance.postUtteranceDelay = 0.03
            self.synthesizer.speak(utterance)

            let maxWait = max(4.0, Double(trimmed.count) * 0.08 + 2.5)
            self.speechWatchdog = Timer.scheduledTimer(withTimeInterval: maxWait, repeats: false) { [weak self] _ in
                guard let self = self else { return }
                if !self.synthesizer.isSpeaking {
                    self.emitToWeb(event: "speaking", payload: ["active": false])
                }
            }
        }
    }

    func stopSpeaking() {
        DispatchQueue.main.async {
            self.speechWatchdog?.invalidate()
            self.speechWatchdog = nil
            if self.synthesizer.isSpeaking {
                self.synthesizer.stopSpeaking(at: .immediate)
            }
        }
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didStart utterance: AVSpeechUtterance) {
        emitToWeb(event: "speaking", payload: ["active": true])
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        speechWatchdog?.invalidate()
        speechWatchdog = nil
        lastSpeechEndedAt = Date()
        emitToWeb(event: "speaking", payload: ["active": false])
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        speechWatchdog?.invalidate()
        speechWatchdog = nil
        lastSpeechEndedAt = Date()
        emitToWeb(event: "speaking", payload: ["active": false])
    }

    private func isEchoOrNoise(_ text: String) -> Bool {
        let clean = text.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
        if clean.isEmpty { return true }
        if synthesizer.isSpeaking { return true }
        let wordCount = clean.split(separator: " ").count
        if lastConfidence > 0.0 && lastConfidence < 0.25 && wordCount == 1 {
            NSLog("PREET-VOICE rejected low-confidence noise (conf=%.2f): %@", lastConfidence, clean)
            return true
        }
        let fillers: Set<String> = ["uh", "um", "ah", "oh", "hmm", "hm", "mm", "er"]
        if fillers.contains(clean) { return true }
        let sinceSpeech = Date().timeIntervalSince(lastSpeechEndedAt)
        if sinceSpeech < 1.8 && !lastSpokenText.isEmpty {
            if lastSpokenText.contains(clean) && clean.count >= 6 {
                NSLog("PREET-VOICE rejected speaker echo: %@", clean)
                return true
            }
            let spokenWords = Set(lastSpokenText.split(separator: " ").map { String($0) })
            let heardWords = clean.split(separator: " ").map { String($0) }
            if heardWords.count >= 3 {
                let overlap = heardWords.filter { spokenWords.contains($0) }.count
                if Double(overlap) / Double(heardWords.count) >= 0.78 {
                    NSLog("PREET-VOICE rejected word-overlap echo: %@", clean)
                    return true
                }
            }
        }
        return false
    }

    func startListening(lang: String = "en-US") {
        DispatchQueue.main.async {
            self.stopSpeaking()
            self.sessionGeneration += 1
            let gen = self.sessionGeneration
            self.teardownListeningEngine()

            let chosen = SFSpeechRecognizer(locale: Locale(identifier: lang == "hi-IN" ? "en-IN" : lang))
            if let rec = chosen, rec.isAvailable {
                self.speechRecognizer = rec
            } else if let us = SFSpeechRecognizer(locale: Locale(identifier: "en-US")), us.isAvailable {
                self.speechRecognizer = us
            }

            // Fast synchronous path if already authorized so continuous mic never stalls
            if SFSpeechRecognizer.authorizationStatus() == .authorized &&
               AVCaptureDevice.authorizationStatus(for: .audio) == .authorized {
                self.emitToWeb(event: "micAuthUpdated", payload: ["granted": true])
                self.beginAudioSession(generation: gen, retryOnFail: true)
                return
            }

            SFSpeechRecognizer.requestAuthorization { [weak self] authStatus in
                guard let self = self else { return }
                guard authStatus == .authorized else {
                    self.emitToWeb(event: "voiceError", payload: ["message": "Please allow Speech Recognition for HJ-PREET in System Settings -> Privacy & Security."])
                    DispatchQueue.main.async {
                        if let u = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_SpeechRecognition") {
                            NSWorkspace.shared.open(u)
                        }
                    }
                    return
                }
                AVCaptureDevice.requestAccess(for: .audio) { granted in
                    guard granted else {
                        self.emitToWeb(event: "voiceError", payload: ["message": "Please allow Microphone access for HJ-PREET in System Settings -> Privacy & Security."])
                        return
                    }
                    self.emitToWeb(event: "micAuthUpdated", payload: ["granted": true])
                    DispatchQueue.main.async {
                        if gen == self.sessionGeneration {
                            self.beginAudioSession(generation: gen, retryOnFail: true)
                        }
                    }
                }
            }
        }
    }

    func recordEnrollmentSample() {
        stopSpeaking()
        if isListening { stopListening(submit: false) }
        AVCaptureDevice.requestAccess(for: .audio) { [weak self] granted in
            guard let self = self else { return }
            guard granted else {
                self.emitToWeb(event: "voiceError", payload: ["message": "Microphone permission is required for Owner Voice enrollment."])
                return
            }
            self.emitToWeb(event: "micAuthUpdated", payload: ["granted": true])
            DispatchQueue.main.async {
                if self.audioEngine.isRunning { self.audioEngine.stop() }
                let inputNode = self.audioEngine.inputNode
                inputNode.removeTap(onBus: 0)
                self.audioEngine.reset()
                let format = inputNode.outputFormat(forBus: 0)
                guard format.sampleRate > 0 && format.channelCount > 0 else {
                    self.emitToWeb(event: "voiceError", payload: ["message": "No microphone audio input detected."])
                    return
                }
                self.featureSamples.removeAll()
                var lastEmit = Date.distantPast
                inputNode.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buf, _ in
                    guard let self = self, let ch = buf.floatChannelData?[0] else { return }
                    let cnt = Int(buf.frameLength)
                    let feat = self.extractFeatures(samples: ch, count: cnt)
                    if !feat.isEmpty && self.featureSamples.count < 120 {
                        self.featureSamples.append(feat)
                    }
                    if Date().timeIntervalSince(lastEmit) > 0.08 {
                        lastEmit = Date()
                        self.emitToWeb(event: "audioLevel", payload: ["level": min(1.0, (feat.first ?? 0.0) * 1.2)])
                    }
                }
                self.audioEngine.prepare()
                do {
                    try self.audioEngine.start()
                    self.isListening = true
                    self.emitToWeb(event: "listening", payload: ["active": true])
                    self.enrollTimer?.invalidate()
                    self.enrollTimer = Timer.scheduledTimer(withTimeInterval: 2.2, repeats: false) { _ in
                        self.audioEngine.stop()
                        self.audioEngine.inputNode.removeTap(onBus: 0)
                        self.isListening = false
                        self.emitToWeb(event: "listening", payload: ["active": false])
                        let vec = self.averagedFeatures()
                        self.emitToWeb(event: "enrollSampleCaptured", payload: ["features": vec])
                    }
                } catch {
                    self.emitToWeb(event: "voiceError", payload: ["message": "Mic enroll error: \(error.localizedDescription)"])
                }
            }
        }
    }

    private func extractFeatures(samples: UnsafePointer<Float>, count: Int) -> [Double] {
        guard count > 32 else { return [] }
        var sumSq: Double = 0
        var peak: Double = 0
        var zc = 0
        var diffSq: Double = 0
        var absSum: Double = 0
        var lowHalfSq: Double = 0
        var highHalfSq: Double = 0
        let mid = count / 2
        for i in 0..<count {
            let v = Double(samples[i])
            let sq = v * v
            sumSq += sq
            if i < mid { lowHalfSq += sq } else { highHalfSq += sq }
            absSum += abs(v)
            if abs(v) > peak { peak = abs(v) }
            if i > 0 {
                let prev = Double(samples[i - 1])
                if (v >= 0 && prev < 0) || (v < 0 && prev >= 0) { zc += 1 }
                let d = v - prev
                diffSq += d * d
            }
        }
        let rms = sqrt(sumSq / Double(count))
        guard rms > 0.005 else { return [] }
        let zcr = min(1.0, (Double(zc) / Double(count)) * 3.5)
        let crest = min(1.0, (peak / rms) / 8.0)
        let hfRatio = min(1.0, sqrt(diffSq / Double(count)) / (rms * 1.6))
        let meanAbs = min(1.0, (absSum / Double(count)) / rms)
        let balance = lowHalfSq + highHalfSq > 0 ? (lowHalfSq / (lowHalfSq + highHalfSq)) : 0.5
        return [zcr, crest, hfRatio, meanAbs, balance, 1.0 - zcr]
    }

    private func averagedFeatures() -> [Double] {
        guard !featureSamples.isEmpty else { return [] }
        let dim = featureSamples[0].count
        var avg = [Double](repeating: 0.0, count: dim)
        for vec in featureSamples where vec.count == dim {
            for i in 0..<dim { avg[i] += vec[i] }
        }
        let n = Double(featureSamples.count)
        return avg.map { ($0 / n * 10000).rounded() / 10000 }
    }

    private func beginAudioSession(generation: Int, retryOnFail: Bool = true) {
        guard generation == self.sessionGeneration else { return }
        guard let recognizer = speechRecognizer, recognizer.isAvailable else {
            if retryOnFail {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                    if generation == self.sessionGeneration {
                        self.beginAudioSession(generation: generation, retryOnFail: false)
                    }
                }
                return
            }
            emitToWeb(event: "voiceError", payload: ["message": "Sir, speech recognition is unavailable right now."])
            return
        }

        teardownListeningEngine()
        latestTranscript = ""
        hasSubmittedCurrent = false
        speechActiveFrames = 0
        speechGateOpened = false
        lastConfidence = 1.0
        featureSamples.removeAll()

        let request = SFSpeechAudioBufferRecognitionRequest()
        request.shouldReportPartialResults = true
        request.taskHint = .dictation
        if preferOnDeviceSpeech && recognizer.supportsOnDeviceRecognition {
            request.requiresOnDeviceRecognition = true
        } else {
            request.requiresOnDeviceRecognition = false
        }
        if #available(macOS 13.0, *) {
            request.addsPunctuation = false
        }
        self.recognitionRequest = request

        // Standard non-ducking input tap: NEVER calls setVoiceProcessingEnabled(true) so background music volume and Bluetooth stereo stay 100% untouched!
        let inputNode = audioEngine.inputNode
        let format = inputNode.outputFormat(forBus: 0)
        guard format.sampleRate > 0 && format.channelCount > 0 else {
            emitToWeb(event: "voiceTimeout", payload: ["reason": "no_audio_format"])
            return
        }
        // Always stream microphone audio directly into SFSpeechAudioBufferRecognitionRequest so soft/fast speech is never gated out!
        var lastLevelEmit = Date.distantPast
        var prevIn: Float = 0
        var prevOut: Float = 0

        inputNode.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
            guard let self = self else { return }
            request.append(buffer)
            guard let ch = buffer.floatChannelData?[0] else { return }
            let count = Int(buffer.frameLength)
            var sq: Double = 0
            let hpAlpha: Float = 0.96
            for idx in 0..<count {
                let x = ch[idx]
                let y = hpAlpha * (prevOut + x - prevIn)
                prevIn = x
                prevOut = y
                sq += Double(y * y)
            }
            let rawRms = count > 0 ? sqrt(sq / Double(count)) : 0.0
            if rawRms >= 0.0012 {
                DispatchQueue.main.async {
                    self.speechActiveFrames += 1
                    self.speechGateOpened = true
                }
            }
            let feat = self.extractFeatures(samples: ch, count: count)
            if !feat.isEmpty && self.featureSamples.count < 120 {
                self.featureSamples.append(feat)
            }
            if Date().timeIntervalSince(lastLevelEmit) > 0.08 {
                lastLevelEmit = Date()
                let visualLevel = min(1.0, rawRms * 10.0)
                self.emitToWeb(event: "audioLevel", payload: ["level": visualLevel])
            }
        }

        audioEngine.prepare()
        do {
            try audioEngine.start()
            isListening = true
            emitToWeb(event: "listening", payload: ["active": true])
        } catch {
            if retryOnFail {
                teardownListeningEngine(resetEngine: true)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
                    if generation == self.sessionGeneration {
                        self.beginAudioSession(generation: generation, retryOnFail: false)
                    }
                }
                return
            }
            emitToWeb(event: "voiceError", payload: ["message": "Microphone error: \(error.localizedDescription)"])
            return
        }

        recognitionTask = recognizer.recognitionTask(with: request) { [weak self] result, error in
            guard let self = self else { return }
            DispatchQueue.main.async {
                guard generation == self.sessionGeneration else { return }
                if let res = result {
                    let text = res.bestTranscription.formattedString
                    let segs = res.bestTranscription.segments.filter { $0.confidence > 0 }
                    if !segs.isEmpty {
                        self.lastConfidence = segs.map { $0.confidence }.reduce(0, +) / Float(segs.count)
                    }
                    if !text.trimmingCharacters(in: .whitespaces).isEmpty {
                        self.latestTranscript = text
                        self.emitToWeb(event: "transcript", payload: ["text": text, "final": res.isFinal])
                    }

                    self.silenceTimer?.invalidate()
                    if res.isFinal {
                        self.stopListening(submit: true)
                    } else if !text.trimmingCharacters(in: .whitespaces).isEmpty {
                        self.silenceTimer = Timer.scheduledTimer(withTimeInterval: 1.4, repeats: false) { [weak self] _ in
                            guard let self = self, generation == self.sessionGeneration else { return }
                            self.stopListening(submit: true)
                        }
                    }
                } else if let err = error {
                    let errDesc = err.localizedDescription
                    let lowErr = errDesc.lowercased()
                    if self.preferOnDeviceSpeech && (lowErr.contains("on-device") || lowErr.contains("asset") || lowErr.contains("unavailable") || lowErr.contains("siri")) {
                        self.preferOnDeviceSpeech = false
                        NSLog("PREET-VOICE falling back from strict on-device speech mode and restarting: %@", errDesc)
                        self.teardownListeningEngine(resetEngine: true)
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
                            let newGen = self.sessionGeneration
                            self.beginAudioSession(generation: newGen, retryOnFail: false)
                        }
                        return
                    } else if !errDesc.contains("Empty recognition") && !errDesc.contains("Retry") && !errDesc.contains("No speech") {
                        NSLog("PREET-VOICE recognitionTask ended: %@", errDesc)
                    }
                    if self.isListening {
                        let hadSpeech = !self.latestTranscript.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                        self.stopListening(submit: hadSpeech)
                        if !hadSpeech {
                            self.emitToWeb(event: "voiceTimeout", payload: ["reason": "idle_silence"])
                        }
                    }
                }
            }
        }
    }

    func stopListening(submit: Bool = true) {
        DispatchQueue.main.async {
            let captured = self.latestTranscript.trimmingCharacters(in: .whitespacesAndNewlines)
            let wasListening = self.isListening
            let alreadySubmitted = self.hasSubmittedCurrent
            self.sessionGeneration += 1
            self.teardownListeningEngine()
            if wasListening {
                self.emitToWeb(event: "listening", payload: ["active": false])
                if submit && !captured.isEmpty && !alreadySubmitted {
                    if self.isEchoOrNoise(captured) {
                        self.emitToWeb(event: "voiceTimeout", payload: ["reason": "echo_filtered"])
                    } else {
                        self.hasSubmittedCurrent = true
                        self.emitToWeb(event: "transcriptFinal", payload: ["text": captured])
                    }
                } else if submit && captured.isEmpty {
                    self.emitToWeb(event: "voiceTimeout", payload: ["reason": "empty"])
                }
            }
        }
    }
}

// MARK: - Native Floating Desktop Blast Button & Red Number Badge Overlay

final class PreetFloatingDockButtonView: NSView {
    var desktopAppsVisible: Bool = false {
        didSet { needsDisplay = true }
    }
    var isDragging: Bool = false {
        didSet { needsDisplay = true }
    }
    var onTap: (() -> Void)?
    var onDragMove: ((NSPoint) -> Void)?
    var onDragDrop: ((NSPoint) -> Void)?

    private var dragStartScreen: NSPoint = .zero
    private var winStartOrigin: NSPoint = .zero
    private var moved = false

    override func draw(_ dirtyRect: NSRect) {
        let box = bounds.insetBy(dx: 4, dy: 4)
        let circle = NSBezierPath(ovalIn: box)
        NSColor(red: 0.02, green: 0.055, blue: 0.145, alpha: isDragging ? 0.96 : 0.90).setFill()
        circle.fill()

        let strokeCol: NSColor = desktopAppsVisible
            ? NSColor(red: 0.22, green: 0.89, blue: 1.0, alpha: 0.95)
            : NSColor(red: 0.65, green: 0.55, blue: 0.98, alpha: 0.95)
        strokeCol.setStroke()
        circle.lineWidth = isDragging ? 2.6 : 1.8
        circle.stroke()

        // Inner dashed orbital reticle ring
        let inner = box.insetBy(dx: 5, dy: 5)
        let dashPath = NSBezierPath(ovalIn: inner)
        dashPath.setLineDash([4.0, 3.0], count: 2, phase: 0)
        strokeCol.withAlphaComponent(0.45).setStroke()
        dashPath.lineWidth = 1.0
        dashPath.stroke()

        // Cybernetic Almond Eye Geometry
        let cx = bounds.midX, cy = bounds.midY
        let eyeW: CGFloat = 15.5, eyeH: CGFloat = 9.5
        let eye = NSBezierPath()
        eye.move(to: NSPoint(x: cx - eyeW, y: cy))
        eye.curve(to: NSPoint(x: cx + eyeW, y: cy),
                  controlPoint1: NSPoint(x: cx - eyeW * 0.45, y: cy + eyeH),
                  controlPoint2: NSPoint(x: cx + eyeW * 0.45, y: cy + eyeH))
        eye.curve(to: NSPoint(x: cx - eyeW, y: cy),
                  controlPoint1: NSPoint(x: cx + eyeW * 0.45, y: cy - eyeH),
                  controlPoint2: NSPoint(x: cx - eyeW * 0.45, y: cy - eyeH))
        eye.close()
        strokeCol.setStroke()
        eye.lineWidth = 1.9
        eye.stroke()

        // Iris + Core Pupil
        let irisR: CGFloat = 5.2
        let iris = NSBezierPath(ovalIn: NSRect(x: cx - irisR, y: cy - irisR, width: irisR * 2, height: irisR * 2))
        iris.lineWidth = 1.5
        iris.stroke()

        let pupilR: CGFloat = 2.3
        strokeCol.setFill()
        NSBezierPath(ovalIn: NSRect(x: cx - pupilR, y: cy - pupilR, width: pupilR * 2, height: pupilR * 2)).fill()

        if !desktopAppsVisible {
            let slash = NSBezierPath()
            slash.move(to: NSPoint(x: cx - 12, y: cy - 12))
            slash.line(to: NSPoint(x: cx + 12, y: cy + 12))
            NSColor(red: 0.96, green: 0.45, blue: 0.72, alpha: 0.95).setStroke()
            slash.lineWidth = 2.2
            slash.lineCapStyle = .round
            slash.stroke()
        }
    }

    override func mouseDown(with event: NSEvent) {
        guard let win = window else { return }
        dragStartScreen = NSEvent.mouseLocation
        winStartOrigin = win.frame.origin
        moved = false
        isDragging = true
    }

    override func mouseDragged(with event: NSEvent) {
        guard let win = window else { return }
        let cur = NSEvent.mouseLocation
        let dx = cur.x - dragStartScreen.x
        let dy = cur.y - dragStartScreen.y
        if hypot(dx, dy) > 5 { moved = true }
        let sf = NSScreen.screens.first?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let nx = max(8, min(sf.width - win.frame.width - 8, winStartOrigin.x + dx))
        let ny = max(8, min(sf.height - win.frame.height - 8, winStartOrigin.y + dy))
        win.setFrameOrigin(NSPoint(x: nx, y: ny))
        if moved {
            onDragMove?(NSPoint(x: nx + win.frame.width * 0.5, y: sf.height - (ny + win.frame.height * 0.5)))
        }
    }

    override func mouseUp(with event: NSEvent) {
        isDragging = false
        guard let win = window else { return }
        let sf = NSScreen.screens.first?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        if moved {
            let cx = win.frame.origin.x + win.frame.width * 0.5
            let webY = sf.height - (win.frame.origin.y + win.frame.height * 0.5)
            onDragDrop?(NSPoint(x: cx, y: webY))
        } else {
            onTap?()
        }
    }
}

final class PreetRedBadgeOverlayView: NSView {
    var badges: [[String: Any]] = [] {
        didSet { needsDisplay = true }
    }

    override func draw(_ dirtyRect: NSRect) {
        NSColor.clear.setFill()
        dirtyRect.fill()
        for b in badges {
            let idx = (b["index"] as? Int) ?? 1
            let x = CGFloat((b["x"] as? Double) ?? 40.0)
            let y = CGFloat((b["y"] as? Double) ?? 40.0)
            let showLabel = (b["show_label"] as? Bool) ?? false
            let title = (b["title"] as? String) ?? ""

            if showLabel && !title.isEmpty {
                let pillRect = NSRect(x: x, y: y, width: 320, height: 34)
                let pillPath = NSBezierPath(roundedRect: pillRect, xRadius: 17, yRadius: 17)
                NSColor(red: 0.14, green: 0.02, blue: 0.05, alpha: 0.92).setFill()
                pillPath.fill()
                NSColor(red: 1.0, green: 0.15, blue: 0.28, alpha: 0.95).setStroke()
                pillPath.lineWidth = 1.8
                pillPath.stroke()

                let cRect = NSRect(x: x + 4, y: y + 4, width: 26, height: 26)
                NSColor(red: 0.96, green: 0.09, blue: 0.22, alpha: 1.0).setFill()
                NSBezierPath(ovalIn: cRect).fill()
                let nAttrs: [NSAttributedString.Key: Any] = [
                    .font: NSFont.systemFont(ofSize: 13.5, weight: .black),
                    .foregroundColor: NSColor.white
                ]
                let ns = NSString(string: "\(idx)")
                let nsz = ns.size(withAttributes: nAttrs)
                ns.draw(at: NSPoint(x: cRect.midX - nsz.width * 0.5, y: cRect.midY - nsz.height * 0.5), withAttributes: nAttrs)

                let tAttrs: [NSAttributedString.Key: Any] = [
                    .font: NSFont.systemFont(ofSize: 12, weight: .semibold),
                    .foregroundColor: NSColor(red: 1.0, green: 0.92, blue: 0.94, alpha: 1.0)
                ]
                let cutTitle = title.count > 36 ? String(title.prefix(35)) + "…" : title
                let ts = NSString(string: cutTitle)
                ts.draw(at: NSPoint(x: x + 38, y: y + 9), withAttributes: tAttrs)
                continue
            }

            let rect = NSRect(x: x, y: y, width: 32, height: 32)
            let glowRect = rect.insetBy(dx: -4, dy: -4)
            NSColor(red: 1.0, green: 0.09, blue: 0.27, alpha: 0.44).setFill()
            NSBezierPath(ovalIn: glowRect).fill()

            let circle = NSBezierPath(ovalIn: rect)
            NSColor(red: 0.95, green: 0.08, blue: 0.20, alpha: 0.98).setFill()
            circle.fill()
            NSColor.white.setStroke()
            circle.lineWidth = 2.2
            circle.stroke()

            let attrs: [NSAttributedString.Key: Any] = [
                .font: NSFont.systemFont(ofSize: 15, weight: .black),
                .foregroundColor: NSColor.white
            ]
            let s = NSString(string: "\(idx)")
            let sz = s.size(withAttributes: attrs)
            s.draw(at: NSPoint(x: rect.midX - sz.width * 0.5, y: rect.midY - sz.height * 0.5), withAttributes: attrs)
        }
    }
}

final class PreetAppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var companionWindow: NSWindow!
    private var companionWebView: WKWebView!
    private var dockButtonWindow: NSWindow!
    private var dockButtonView: PreetFloatingDockButtonView!
    private var redOverlayWindow: NSWindow!
    private var redOverlayView: PreetRedBadgeOverlayView!
    private var hiddenBundleIDs: Set<String> = []
    private var desktopAppsVisible = false
    private var redOverlayClearWorkItem: DispatchWorkItem?

    private var statusItem: NSStatusItem?
    private var lockFd: Int32 = -1
    private var coreProcess: Process?
    private var forceQuit = false
    private var customizeMode = false
    private var companionVisible = true
    private var sessionLocked = false
    private var isLoginStartup = CommandLine.arguments.contains("--login-startup")
    private var customizeMenuItem: NSMenuItem?
    private var bgActivity: NSObjectProtocol?

    private let voiceBridge = PreetVoiceBridge()
    private let coreURL = URL(string: "http://127.0.0.1:8765/")!
    private let companionIntroURL = URL(string: "http://127.0.0.1:8765/companion?intro=1")!
    private let healthURL = URL(string: "http://127.0.0.1:8765/api/v1/health")!
    private let expectedBuildId = "2.0.1-preetx-sonam"

    private func acquireSingleInstanceLock() -> Bool {
        let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
            .appendingPathComponent("HJ-PREET", isDirectory: true)
        try? FileManager.default.createDirectory(at: appSupport, withIntermediateDirectories: true)
        let lockPath = appSupport.appendingPathComponent("preet.instance.lock").path
        let fd = Darwin.open(lockPath, O_CREAT | O_RDWR, 0o600)
        guard fd >= 0 else { return true }
        var fl = Darwin.flock()
        fl.l_type = Int16(F_WRLCK)
        fl.l_whence = Int16(SEEK_SET)
        fl.l_start = 0
        fl.l_len = 0
        if Darwin.fcntl(fd, F_SETLK, &fl) != 0 {
            Darwin.close(fd)
            return false
        }
        self.lockFd = fd
        return true
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        if !acquireSingleInstanceLock() {
            DistributedNotificationCenter.default().post(name: NSNotification.Name("com.hj.preet.showMainWindow"), object: nil)
            let myPid = ProcessInfo.processInfo.processIdentifier
            let bundleId = Bundle.main.bundleIdentifier ?? "com.hj.preet"
            if let existing = NSRunningApplication.runningApplications(withBundleIdentifier: bundleId).first(where: { $0.processIdentifier != myPid }) {
                existing.activate(options: [])
            }
            NSApp.terminate(nil)
            return
        }
        DistributedNotificationCenter.default().addObserver(forName: NSNotification.Name("com.hj.preet.showMainWindow"), object: nil, queue: .main) { [weak self] _ in
            self?.showMainWindow()
        }

        ensureCoreRunning()
        ensureLoginStartupRegistered()
        startAxSocketServer()
        setupMenuBar()
        setupLockScreenObservers()
        self.bgActivity = ProcessInfo.processInfo.beginActivity(
            options: [.userInitiatedAllowingIdleSystemSleep, .latencyCritical],
            reason: "PREET Background Voice, Companion HUD & SONAM Link"
        )

        // 1. Main Control App Window (Clean Character + Voice Console)
        let rect = NSRect(x: 0, y: 0, width: 1220, height: 780)
        window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "PREET v2.0.0 — HJ"
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.center()
        window.backgroundColor = NSColor(red: 0.01, green: 0.03, blue: 0.07, alpha: 1.0)

        let appCtrl = WKUserContentController()
        for name in ["preetSpeak", "preetStopSpeaking", "preetListenStart", "preetListenStop", "preetEnrollSampleStart", "preetSetCustomizeMode", "preetSetDesktopAppsVisible", "preetRequestPermission", "preetVerifyPermissions", "preetInstallLoginStartup", "preetShutDownNow", "preetStartAssistantNow", "preetQuitCompletely", "preetGetAudioDevices", "preetSetAudioDevice", "preetRetryCore"] {
            appCtrl.add(self, name: name)
        }
        setupAudioHotplugObserver()
        NotificationCenter.default.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main) { [weak self] _ in
            self?.detectAndSyncMacPermissions()
        }
        let appCfg = WKWebViewConfiguration()
        appCfg.userContentController = appCtrl
        webView = WKWebView(frame: rect, configuration: appCfg)
        webView.setValue(false, forKey: "drawsBackground")
        webView.navigationDelegate = self
        webView.uiDelegate = self
        voiceBridge.webView = webView
        window.contentView = webView

        // 2. Permanent Desktop Companion Window (+1 hides only wallpaper desktop icons cleanly; Dock and open apps stay 100% intact!)
        let screenRect = NSScreen.screens.first?.frame ?? NSScreen.main?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        companionWindow = NSWindow(
            contentRect: screenRect,
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        companionWindow.isReleasedWhenClosed = false
        companionWindow.backgroundColor = NSColor(red: 0.01, green: 0.03, blue: 0.07, alpha: 1.0)
        companionWindow.level = desktopCompanionLevel()
        companionWindow.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle]

        let compCtrl = WKUserContentController()
        compCtrl.add(self, name: "preetSetCustomizeMode")
        compCtrl.add(self, name: "preetSetDesktopAppsVisible")
        let compCfg = WKWebViewConfiguration()
        compCfg.userContentController = compCtrl
        companionWebView = WKWebView(frame: screenRect, configuration: compCfg)
        companionWebView.setValue(false, forKey: "drawsBackground")
        companionWebView.navigationDelegate = self
        voiceBridge.companionWebView = companionWebView
        companionWindow.contentView = companionWebView
        companionWindow.orderFront(nil)

        // 3. Direct-Desktop Movable Cybernetic Eye HUD Lens (Sits cleanly on desktop above icons, below apps & Dock!)
        let btnRect = NSRect(x: screenRect.width - 84, y: 92, width: 58, height: 58)
        dockButtonWindow = NSWindow(
            contentRect: btnRect,
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        dockButtonWindow.isReleasedWhenClosed = false
        dockButtonWindow.isOpaque = false
        dockButtonWindow.backgroundColor = .clear
        dockButtonWindow.hasShadow = true
        dockButtonWindow.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopIconWindow)) + 2)
        dockButtonWindow.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle]
        dockButtonView = PreetFloatingDockButtonView(frame: NSRect(x: 0, y: 0, width: 58, height: 58))
        dockButtonView.onTap = { [weak self] in
            self?.toggleDesktopAppsVisibility()
        }
        dockButtonView.onDragMove = { [weak self] webPt in
            self?.voiceBridge.emitToWeb(event: "dragSpark", payload: ["x": webPt.x, "y": webPt.y])
        }
        dockButtonView.onDragDrop = { [weak self] _ in
            guard let self = self else { return }
            let leftX = Int(self.dockButtonWindow.frame.origin.x)
            let sf = NSScreen.screens.first?.frame ?? screenRect
            let topY = Int(sf.height - (self.dockButtonWindow.frame.origin.y + self.dockButtonWindow.frame.height))
            self.saveDockButtonPosition(x: leftX, y: topY)
        }
        dockButtonWindow.contentView = dockButtonView
        dockButtonWindow.orderFront(nil)

        // 4. Native Click-Through RED Number Badge Overlay (Displays 1..9 directly on target Chrome/Safari/App windows)
        redOverlayWindow = NSWindow(
            contentRect: screenRect,
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        redOverlayWindow.isReleasedWhenClosed = false
        redOverlayWindow.isOpaque = false
        redOverlayWindow.backgroundColor = .clear
        redOverlayWindow.ignoresMouseEvents = true
        redOverlayWindow.level = .floating
        redOverlayWindow.collectionBehavior = [.canJoinAllSpaces, .ignoresCycle]
        redOverlayView = PreetRedBadgeOverlayView(frame: NSRect(origin: .zero, size: screenRect.size))
        redOverlayWindow.contentView = redOverlayView

        PreetRedBadgeRegistry.shared.onShowOverlay = { [weak self] items in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.redOverlayClearWorkItem?.cancel()
                self.redOverlayView.badges = items
                let sf = NSScreen.screens.first?.frame ?? screenRect
                self.redOverlayWindow.setFrame(sf, display: false)
                self.redOverlayView.frame = NSRect(origin: .zero, size: sf.size)
                self.redOverlayWindow.orderFront(nil)
                let work = DispatchWorkItem { [weak self] in
                    self?.redOverlayView.badges = []
                    self?.redOverlayWindow.orderOut(nil)
                }
                self.redOverlayClearWorkItem = work
                DispatchQueue.main.asyncAfter(deadline: .now() + 90.0, execute: work)
            }
        }
        PreetRedBadgeRegistry.shared.onHideOverlay = { [weak self] in
            DispatchQueue.main.async {
                self?.redOverlayClearWorkItem?.cancel()
                self?.redOverlayView.badges = []
                self?.redOverlayWindow.orderOut(nil)
            }
        }

        if !isLoginStartup {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        }

        loadWhenReady(attempts: 48)
    }

    private func setupLockScreenObservers() {
        let dnc = DistributedNotificationCenter.default()
        dnc.addObserver(forName: NSNotification.Name("com.apple.screenIsLocked"), object: nil, queue: .main) { [weak self] _ in
            guard let self = self else { return }
            self.sessionLocked = true
            self.voiceBridge.stopListening(submit: false)
            self.voiceBridge.stopSpeaking()
            self.voiceBridge.emitToWeb(event: "sessionLocked", payload: ["locked": true])
            self.companionWindow.orderOut(nil)
            if self.window.isVisible { self.window.orderOut(nil) }
            self.postCompanionEvent(["session_locked": true])
        }
        dnc.addObserver(forName: NSNotification.Name("com.apple.screenIsUnlocked"), object: nil, queue: .main) { [weak self] _ in
            guard let self = self else { return }
            self.sessionLocked = false
            self.postCompanionEvent(["session_locked": false])
            // Unlock resumes Desktop Companion cleanly WITHOUT replaying full-screen startup dots!
            self.voiceBridge.emitToWeb(event: "sessionUnlocked", payload: ["replayIntro": false])
            if self.companionVisible {
                self.companionWindow.level = self.desktopCompanionLevel()
                self.companionWindow.orderFront(nil)
                self.dockButtonWindow.orderFront(nil)
            }
        }
    }

    private func postCompanionEvent(_ payload: [String: Any]) {
        guard let url = URL(string: "http://127.0.0.1:8765/api/v1/companion/event"),
              let body = try? JSONSerialization.data(withJSONObject: payload) else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = body
        URLSession.shared.dataTask(with: req).resume()
    }

    private func setupMenuBar() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.title = "HJ·PREET"
        let menu = NSMenu()
        menu.addItem(NSMenuItem(title: "Open PREET Console", action: #selector(showMainWindow), keyEquivalent: "o"))
        menu.addItem(NSMenuItem(title: "Toggle Desktop Eye (Show/Hide Apps)", action: #selector(toggleEyeFromMenu), keyEquivalent: "e"))
        let custItem = NSMenuItem(title: "Customize Desktop Widgets & PREET", action: #selector(toggleCustomizeAction), keyEquivalent: "d")
        menu.addItem(custItem)
        self.customizeMenuItem = custItem
        menu.addItem(NSMenuItem(title: "Toggle Desktop Companion", action: #selector(toggleCompanionVisible), keyEquivalent: "h"))
        menu.addItem(NSMenuItem(title: "Grant Screen & Accessibility Permissions", action: #selector(requestMacPermissions), keyEquivalent: "p"))
        menu.addItem(NSMenuItem.separator())
        let statusLine = NSMenuItem(title: "Desktop Companion: Active (Lock Privacy On)", action: nil, keyEquivalent: "")
        statusLine.isEnabled = false
        menu.addItem(statusLine)
        menu.addItem(NSMenuItem.separator())
        menu.addItem(NSMenuItem(title: "Quit PREET Completely", action: #selector(quitCompletely), keyEquivalent: "q"))
        item.menu = menu
        self.statusItem = item
    }

    @objc private func toggleEyeFromMenu() {
        toggleDesktopAppsVisibility()
    }

    @objc private func toggleCustomizeAction() {
        setCustomizeMode(!customizeMode)
        postCompanionEvent(["customize_mode": customizeMode])
    }

    @objc private func toggleCompanionVisible() {
        companionVisible = !companionVisible
        if companionVisible && !sessionLocked {
            companionWindow.orderFront(nil)
        } else {
            companionWindow.orderOut(nil)
        }
    }

    private func setCustomizeMode(_ enabled: Bool) {
        customizeMode = enabled
        DispatchQueue.main.async {
            if enabled && !self.sessionLocked {
                self.companionWindow.level = .floating
                self.companionWindow.makeKeyAndOrderFront(nil)
                NSApp.activate(ignoringOtherApps: true)
                self.customizeMenuItem?.title = "Lock Customized Layout to Desktop"
            } else {
                self.companionWindow.level = self.desktopCompanionLevel()
                if self.companionVisible && !self.sessionLocked {
                    self.companionWindow.orderFront(nil)
                    self.dockButtonWindow.orderFront(nil)
                }
                self.customizeMenuItem?.title = "Customize Desktop Widgets & PREET"
            }
            self.voiceBridge.emitToWeb(event: "customizeMode", payload: ["active": enabled])
        }
    }

    @objc private func requestMacPermissions() {
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(opts)
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
            NSWorkspace.shared.open(url)
        }
        NSWorkspace.shared.activateFileViewerSelecting([Bundle.main.bundleURL])
    }

    @objc private func showMainWindow() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func quitCompletely() {
        forceQuit = true
        NSApp.terminate(nil)
    }

    func windowWillEnterFullScreen(_ notification: Notification) {
        voiceBridge.emitToWeb(event: "fullscreenChanged", payload: ["active": true])
    }

    func windowDidEnterFullScreen(_ notification: Notification) {
        voiceBridge.emitToWeb(event: "fullscreenChanged", payload: ["active": true])
    }

    func windowDidExitFullScreen(_ notification: Notification) {
        voiceBridge.emitToWeb(event: "fullscreenChanged", payload: ["active": false])
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        // Closing Main App keeps Desktop Companion & Core alive cleanly in background!
        window.orderOut(nil)
        return false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showMainWindow()
        return true
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        switch message.name {
        case "preetSpeak":
            if let dict = message.body as? [String: Any], let text = dict["text"] as? String {
                let lang = (dict["lang"] as? String) ?? "en-IN"
                voiceBridge.speak(text, lang: lang)
            } else if let text = message.body as? String {
                voiceBridge.speak(text)
            }
        case "preetStopSpeaking":
            voiceBridge.stopSpeaking()
        case "preetListenStart":
            let lang = (message.body as? [String: Any])?["lang"] as? String ?? "en-IN"
            voiceBridge.startListening(lang: lang)
        case "preetListenStop":
            voiceBridge.stopListening(submit: true)
        case "preetEnrollSampleStart":
            voiceBridge.recordEnrollmentSample()
        case "preetSetCustomizeMode":
            let on = (message.body as? Bool) ?? false
            setCustomizeMode(on)
        case "preetSetDesktopAppsVisible":
            let show = (message.body as? Bool) ?? true
            setDesktopAppsVisible(show, saveToCore: false)
        case "preetRequestPermission":
            let pane = (message.body as? String) ?? "screen_recording"
            triggerPermissionPrompt(pane: pane)
        case "preetVerifyPermissions":
            detectAndSyncMacPermissions()
        case "preetInstallLoginStartup":
            installLoginStartupAgent()
        case "preetShutDownNow":
            companionVisible = false
            companionWindow.orderOut(nil)
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.4) {
                self.forceQuit = true
                NSApp.terminate(nil)
            }
        case "preetStartAssistantNow":
            companionVisible = true
            if !sessionLocked {
                companionWindow.orderFront(nil)
            }
        case "preetQuitCompletely":
            quitCompletely()
        case "preetRetryCore":
            ensureCoreRunning()
            loadWhenReady(attempts: 48)
        case "preetGetAudioDevices":
            voiceBridge.emitToWeb(event: "audioDevicesUpdated", payload: PreetAudioRouter.devicesJSON())
        case "preetSetAudioDevice":
            if let d = message.body as? [String: Any] {
                let kind = (d["kind"] as? String) ?? "mic"
                let uid = (d["uid"] as? String) ?? ""
                let policy = (d["policy"] as? String) ?? (uid.isEmpty ? (kind == "mic" ? "system_only" : "system_follow") : "preferred")
                if kind == "mic" {
                    PreetAudioRouter.applyPolicy(micPolicy: policy, preferredMicUid: uid, speakerPolicy: "system_follow", preferredSpeakerUid: "")
                } else {
                    PreetAudioRouter.applyPolicy(micPolicy: "skip", preferredMicUid: "", speakerPolicy: policy, preferredSpeakerUid: uid)
                }
                voiceBridge.emitToWeb(event: "audioDevicesUpdated", payload: PreetAudioRouter.devicesJSON())
            }
        default:
            break
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = "HJ · PREET"
        alert.informativeText = message
        alert.addButton(withTitle: "OK")
        alert.runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = "HJ · PREET"
        alert.informativeText = message
        alert.addButton(withTitle: "Yes")
        alert.addButton(withTitle: "Cancel")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        let alert = NSAlert()
        alert.messageText = "HJ · PREET"
        alert.informativeText = prompt
        let input = NSTextField(frame: NSRect(x: 0, y: 0, width: 240, height: 24))
        input.stringValue = defaultText ?? ""
        alert.accessoryView = input
        alert.addButton(withTitle: "OK")
        alert.addButton(withTitle: "Cancel")
        completionHandler(alert.runModal() == .alertFirstButtonReturn ? input.stringValue : nil)
    }

    private func triggerPermissionPrompt(pane: String) {
        if pane == "microphone" {
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
            SFSpeechRecognizer.requestAuthorization { _ in }
            if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone") {
                NSWorkspace.shared.open(url)
            }
        } else if pane == "accessibility" {
            let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
            _ = AXIsProcessTrustedWithOptions(opts)
            if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
                NSWorkspace.shared.open(url)
            }
            let bundleURL = Bundle.main.bundleURL
            NSWorkspace.shared.activateFileViewerSelecting([bundleURL])
        } else if pane == "voices" {
            if let url = URL(string: "x-apple.systempreferences:com.apple.SpokenContent-Settings.extension") {
                NSWorkspace.shared.open(url)
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
            self.detectAndSyncMacPermissions()
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if webView === self.webView {
            detectAndSyncMacPermissions()
        }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        NSLog("HJ-PREET WKWebView WebContent terminated — auto-recovering without white screen.")
        let targetURL = (webView === self.companionWebView) ? self.companionIntroURL : self.coreURL
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
            webView.load(URLRequest(url: targetURL, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 10))
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        recoverFailedWebView(webView)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        recoverFailedWebView(webView)
    }

    private func recoverFailedWebView(_ wv: WKWebView) {
        let darkReload = """
        <html><body style="margin:0;background:radial-gradient(circle at 50% 34%,#103274 0%,#061538 55%,#020818 100%);color:#ebf6ff;font-family:-apple-system,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;">
        <div style="text-align:center"><h2 style="color:#38e2ff;letter-spacing:3px">HJ · PREET</h2><p>Reconnecting interface cleanly...</p></div>
        </body></html>
        """
        wv.loadHTMLString(darkReload, baseURL: nil)
        let targetURL = (wv === self.companionWebView) ? self.companionIntroURL : self.coreURL
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
            wv.load(URLRequest(url: targetURL, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 10))
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let url = navigationAction.request.url, let host = url.host, host != "127.0.0.1" && host != "localhost",
           url.scheme == "https" || url.scheme == "http" {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url, url.scheme == "https" || url.scheme == "http" {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    private func syncAndApplyAudioRouting() {
        guard let url = URL(string: "http://127.0.0.1:8765/api/v1/audio-routing") else { return }
        URLSession.shared.dataTask(with: url) { [weak self] data, _, _ in
            guard let data = data, let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
            let mp = (obj["mic_policy"] as? String) ?? "system_only"
            let mUid = (obj["preferred_mic_uid"] as? String) ?? ""
            let sp = (obj["speaker_policy"] as? String) ?? "system_follow"
            let sUid = (obj["preferred_speaker_uid"] as? String) ?? ""
            PreetAudioRouter.applyPolicy(micPolicy: mp, preferredMicUid: mUid, speakerPolicy: sp, preferredSpeakerUid: sUid)
            self?.voiceBridge.emitToWeb(event: "audioDevicesUpdated", payload: PreetAudioRouter.devicesJSON())
        }.resume()
    }

    private func setupAudioHotplugObserver() {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDevices,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        let ptr = UnsafeMutableRawPointer(Unmanaged.passUnretained(self).toOpaque())
        AudioObjectAddPropertyListener(AudioObjectID(kAudioObjectSystemObject), &addr, { _, _, _, clientData in
            guard let clientData = clientData else { return noErr }
            let me = Unmanaged<PreetAppDelegate>.fromOpaque(clientData).takeUnretainedValue()
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                me.syncAndApplyAudioRouting()
            }
            return noErr
        }, ptr)
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.8) {
            self.syncAndApplyAudioRouting()
        }
    }

    private func detectAndSyncMacPermissions() {
        let micStatus = AVCaptureDevice.authorizationStatus(for: .audio)
        let speechStatus = SFSpeechRecognizer.authorizationStatus()
        if micStatus == .notDetermined {
            AVCaptureDevice.requestAccess(for: .audio) { [weak self] _ in
                DispatchQueue.main.async { self?.detectAndSyncMacPermissions() }
            }
        }
        if speechStatus == .notDetermined {
            SFSpeechRecognizer.requestAuthorization { [weak self] _ in
                DispatchQueue.main.async { self?.detectAndSyncMacPermissions() }
            }
        }
        let micOk = micStatus == .authorized
        let speechOk = speechStatus == .authorized
        let micDenied = (micStatus == .denied || micStatus == .restricted || speechStatus == .denied || speechStatus == .restricted)
        let axOk = AXIsProcessTrusted()
        let statusPayload: [String: Any] = [
            "microphone": (micOk && speechOk),
            "microphone_denied": micDenied,
            "mic_raw": micOk,
            "speech_raw": speechOk,
            "accessibility": axOk,
            "system_control": true
        ]
        voiceBridge.emitToWeb(event: "osPermissionsDetected", payload: statusPayload)
        guard let url = URL(string: "http://127.0.0.1:8765/api/v1/permissions/verify"),
              let body = try? JSONSerialization.data(withJSONObject: statusPayload) else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = body
        URLSession.shared.dataTask(with: req).resume()
    }

    private func ensureLoginStartupRegistered() {
        let appExec = Bundle.main.executablePath ?? "/Applications/HJ-PREET.app/Contents/MacOS/HJ-PREET"
        let plistPath = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents/com.hj.preet.companion.plist")
        if let existing = try? String(contentsOf: plistPath, encoding: .utf8),
           existing.contains(appExec),
           existing.contains("<key>RunAtLoad</key>") {
            return
        }
        installLoginStartupAgent()
    }

    private func installLoginStartupAgent() {
        let appExec = Bundle.main.executablePath ?? "/Applications/HJ-PREET.app/Contents/MacOS/HJ-PREET"
        let agentsDir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents", isDirectory: true)
        let logsDir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs", isDirectory: true)
        try? FileManager.default.createDirectory(at: agentsDir, withIntermediateDirectories: true)
        try? FileManager.default.createDirectory(at: logsDir, withIntermediateDirectories: true)
        let plistPath = agentsDir.appendingPathComponent("com.hj.preet.companion.plist")
        let xml = """
        <?xml version="1.0" encoding="UTF-8"?>
        <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
        <plist version="1.0">
        <dict>
            <key>Label</key><string>com.hj.preet.companion</string>
            <key>ProgramArguments</key><array><string>\(appExec)</string><string>--login-startup</string></array>
            <key>RunAtLoad</key><true/>
            <key>KeepAlive</key><false/>
            <key>StandardOutPath</key><string>\(logsDir.path)/HJ-PREET-Login.log</string>
            <key>StandardErrorPath</key><string>\(logsDir.path)/HJ-PREET-Login.err.log</string>
        </dict>
        </plist>
        """
        try? xml.write(to: plistPath, atomically: true, encoding: .utf8)
        let uid = getuid()
        let bootout = Process()
        bootout.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        bootout.arguments = ["bootout", "gui/\(uid)/com.hj.preet.companion"]
        try? bootout.run()
        bootout.waitUntilExit()
        let bootstrap = Process()
        bootstrap.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        bootstrap.arguments = ["bootstrap", "gui/\(uid)", plistPath.path]
        try? bootstrap.run()
    }

    func applicationWillTerminate(_ notification: Notification) {
        voiceBridge.stopListening(submit: false)
        voiceBridge.stopSpeaking()
        if forceQuit, let proc = coreProcess, proc.isRunning {
            proc.terminate()
        }
    }

    private func findBundleRoot() -> URL? {
        if let res = Bundle.main.resourceURL?.appendingPathComponent("preet-bundle"),
           FileManager.default.fileExists(atPath: res.appendingPathComponent("core-backend/server.py").path) {
            return res
        }
        let desktop2 = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Desktop/PREET-2.0")
        if FileManager.default.fileExists(atPath: desktop2.appendingPathComponent("core-backend/server.py").path) {
            return desktop2
        }
        let desktop = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Desktop/PREET")
        if FileManager.default.fileExists(atPath: desktop.appendingPathComponent("core-backend/server.py").path) {
            return desktop
        }
        return nil
    }

    private func getCoreBuildId() -> String? {
        let sem = DispatchSemaphore(value: 0)
        var buildId: String?
        var req = URLRequest(url: healthURL, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 0.7)
        req.timeoutInterval = 0.7
        URLSession.shared.dataTask(with: req) { data, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200,
               let data = data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                buildId = (obj["build_id"] as? String) ?? "legacy"
            }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 0.9)
        return buildId
    }

    private func isCoreAlive() -> Bool {
        return getCoreBuildId() == expectedBuildId
    }

    private func stopLegacyCoreIfRunning() {
        guard let runningBuild = getCoreBuildId(), runningBuild != expectedBuildId else { return }
        if let url = URL(string: "http://127.0.0.1:8765/api/v1/system/shutdown-for-upgrade") {
            var req = URLRequest(url: url)
            req.httpMethod = "POST"
            req.timeoutInterval = 0.5
            let sem = DispatchSemaphore(value: 0)
            URLSession.shared.dataTask(with: req) { _, _, _ in sem.signal() }.resume()
            _ = sem.wait(timeout: .now() + 0.6)
        }
        let pkill = Process()
        pkill.executableURL = URL(fileURLWithPath: "/usr/bin/pkill")
        pkill.arguments = ["-f", "core-backend/server.py"]
        try? pkill.run()
        pkill.waitUntilExit()
        Thread.sleep(forTimeInterval: 0.35)
    }

    private func startAxSocketServer() {
        let sockPath = "/tmp/hj_preet_ax_\(getuid()).sock"
        DispatchQueue.global(qos: .userInitiated).async {
            unlink(sockPath)
            let fd = socket(AF_UNIX, SOCK_STREAM, 0)
            guard fd >= 0 else { return }
            var addr = sockaddr_un()
            addr.sun_family = sa_family_t(AF_UNIX)
            sockPath.withCString { cstr in
                withUnsafeMutablePointer(to: &addr.sun_path.0) { dst in
                    _ = strcpy(dst, cstr)
                }
            }
            let size = socklen_t(MemoryLayout<sockaddr_un>.size)
            let bindRes = withUnsafePointer(to: &addr) {
                $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                    Darwin.bind(fd, $0, size)
                }
            }
            guard bindRes == 0 else { Darwin.close(fd); return }
            chmod(sockPath, 0o600)
            guard listen(fd, 16) == 0 else { Darwin.close(fd); return }
            let enc = JSONEncoder()
            enc.outputFormatting = [.sortedKeys]
            while true {
                let cfd = accept(fd, nil, nil)
                if cfd < 0 { continue }
                DispatchQueue.global(qos: .userInitiated).async {
                    defer { Darwin.close(cfd) }
                    var reqData = Data()
                    var buf = [UInt8](repeating: 0, count: 4096)
                    while true {
                        let n = Darwin.read(cfd, &buf, buf.count)
                        if n <= 0 { break }
                        reqData.append(buf, count: n)
                        if buf[0..<n].contains(0x0A) { break }
                    }
                    let trimmed = String(data: reqData, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                    guard let actionData = trimmed.data(using: .utf8),
                          let action = try? JSONDecoder().decode(AgentAction.self, from: actionData) else {
                        let err = AgentResponse(task_id: "unknown", status: "failed", verified: false, message: "Malformed action JSON.", data: [:], error_code: "MALFORMED_SCHEMA")
                        if var d = try? enc.encode(err) {
                            d.append(0x0A)
                            _ = d.withUnsafeBytes { Darwin.write(cfd, $0.baseAddress!, d.count) }
                        }
                        return
                    }
                    let resp = executeAction(action)
                    if var d = try? enc.encode(resp) {
                        d.append(0x0A)
                        _ = d.withUnsafeBytes { Darwin.write(cfd, $0.baseAddress!, d.count) }
                    }
                }
            }
        }
    }

    private func findPython3Executable() -> String? {
        let fm = FileManager.default
        let candidates = [
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
            "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3",
            "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3",
            "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3",
            "/Library/Frameworks/Python.framework/Versions/3.10/bin/python3",
            "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/Resources/Python.app/Contents/MacOS/Python",
            "/Library/Developer/CommandLineTools/usr/bin/python3",
            "/usr/bin/python3"
        ]
        for path in candidates where fm.isExecutableFile(atPath: path) {
            // Avoid macOS /usr/bin/python3 shim when Command Line Tools aren't installed
            if path == "/usr/bin/python3" && !fm.isExecutableFile(atPath: "/Library/Developer/CommandLineTools/usr/bin/python3") && !fm.fileExists(atPath: "/Applications/Xcode.app") {
                continue
            }
            return path
        }
        return fm.isExecutableFile(atPath: "/usr/bin/python3") ? "/usr/bin/python3" : nil
    }

    private func ensureCoreRunning() {
        stopLegacyCoreIfRunning()
        if isCoreAlive() { return }
        guard let root = findBundleRoot() else { return }

        let serverPy = root.appendingPathComponent("core-backend/server.py").path
        let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
            .appendingPathComponent("HJ-PREET", isDirectory: true)
        try? FileManager.default.createDirectory(at: appSupport, withIntermediateDirectories: true)

        let logsDir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs", isDirectory: true)
        try? FileManager.default.createDirectory(at: logsDir, withIntermediateDirectories: true)
        let logFile = logsDir.appendingPathComponent("HJ-PREET-Launcher.log")
        FileManager.default.createFile(atPath: logFile.path, contents: nil)
        let fh = try? FileHandle(forWritingTo: logFile)

        guard let pyExec = findPython3Executable() else {
            NSLog("HJ-PREET Error: No Python 3 runtime found on this Mac.")
            return
        }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pyExec)
        proc.arguments = [serverPy]
        proc.standardOutput = fh
        proc.standardError = fh
        var env = ProcessInfo.processInfo.environment
        env["PREET_DB_PATH"] = appSupport.appendingPathComponent("preet.db").path
        env["PREET_BIND"] = "0.0.0.0"
        proc.environment = env
        try? proc.run()
        self.coreProcess = proc
    }

    private func isManualShutdown() -> Bool {
        guard let url = URL(string: "http://127.0.0.1:8765/api/v1/startup") else { return false }
        let sem = DispatchSemaphore(value: 0)
        var manualDown = false
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 0.7)
        req.timeoutInterval = 0.7
        URLSession.shared.dataTask(with: req) { data, _, _ in
            if let data = data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let m = obj["manual_shutdown"] as? Bool {
                manualDown = m
            }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 0.9)
        return manualDown
    }

    private func desktopCompanionLevel() -> NSWindow.Level {
        if customizeMode { return .floating }
        let iconLvl = Int(CGWindowLevelForKey(.desktopIconWindow))
        // Hide ONLY Desktop surface files/folders (+1 above desktop icons) without affecting Dock or open apps!
        return NSWindow.Level(rawValue: desktopAppsVisible ? (iconLvl - 1) : (iconLvl + 1))
    }

    private func setDesktopAppsVisible(_ visible: Bool, saveToCore: Bool = true) {
        self.desktopAppsVisible = visible
        DispatchQueue.main.async {
            self.dockButtonView?.desktopAppsVisible = visible
            self.companionWindow.level = self.desktopCompanionLevel()
            if self.companionVisible && !self.sessionLocked {
                self.companionWindow.orderFront(nil)
                self.dockButtonWindow.orderFront(nil)
                NSAnimationContext.runAnimationGroup { ctx in
                    ctx.duration = 0.42
                    ctx.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
                    self.companionWindow.animator().alphaValue = visible ? 0.96 : 1.0
                }
            }
            self.voiceBridge.emitToWeb(event: "desktopItemsChanged", payload: ["visible": visible])
        }
        if saveToCore {
            saveConfigPatch(["desktop_items_visible": visible])
        }
    }

    private func toggleDesktopAppsVisibility() {
        setDesktopAppsVisible(!desktopAppsVisible, saveToCore: true)
    }

    private func saveDockButtonPosition(x: Int, y: Int) {
        saveConfigPatch(["dock_btn": ["x": x, "y": y]])
    }

    private func saveConfigPatch(_ patch: [String: Any]) {
        guard let url = URL(string: "http://127.0.0.1:8765/api/v1/companion/config"),
              let body = try? JSONSerialization.data(withJSONObject: patch) else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "PUT"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = body
        URLSession.shared.dataTask(with: req).resume()
    }

    private func fetchCompanionConfigAtStartup() {
        guard let url = URL(string: "http://127.0.0.1:8765/api/v1/companion/config") else { return }
        URLSession.shared.dataTask(with: url) { [weak self] data, _, _ in
            guard let self = self,
                  let data = data,
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
            let showApps = (obj["desktop_items_visible"] as? Bool) ?? false
            DispatchQueue.main.async {
                let sf = NSScreen.screens.first?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
                if let dock = obj["dock_btn"] as? [String: Any],
                   let dx = dock["x"] as? Double, let dy = dock["y"] as? Double, dx >= 0, dy >= 0 {
                    let bx = max(12, min(sf.width - self.dockButtonWindow.frame.width - 12, CGFloat(dx)))
                    let by = max(88, min(sf.height - self.dockButtonWindow.frame.height - 16, sf.height - CGFloat(dy) - self.dockButtonWindow.frame.height))
                    self.dockButtonWindow.setFrameOrigin(NSPoint(x: bx, y: by))
                }
                // Right after PREET startup, hide ONLY Desktop wallpaper icons when desktop_items_visible is false!
                if !showApps {
                    self.setDesktopAppsVisible(false, saveToCore: false)
                } else {
                    self.desktopAppsVisible = true
                    self.dockButtonView?.desktopAppsVisible = true
                    self.companionWindow.level = self.desktopCompanionLevel()
                }
            }
        }.resume()
    }

    private func loadWhenReady(attempts: Int) {
        if isCoreAlive() {
            let down = isManualShutdown()
            DispatchQueue.main.async {
                if down {
                    self.companionVisible = false
                    self.companionWindow.orderOut(nil)
                    self.dockButtonWindow.orderOut(nil)
                } else {
                    self.fetchCompanionConfigAtStartup()
                }
                self.webView.load(URLRequest(url: self.coreURL, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 10))
                self.companionWebView.load(URLRequest(url: self.companionIntroURL, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 10))
            }
            return
        }
        if attempts <= 0 {
            DispatchQueue.main.async {
                let fallback = """
                <html><body style='background:#030712;color:#e6f4ff;font-family:-apple-system;padding:48px;line-height:1.6'>
                <h2 style='color:#38e2ff'>HJ · PREET Core Setup Needed</h2>
                <p>PREET needs <b>Python 3.10+</b> to start its offline engine on <code>127.0.0.1:8765</code>.</p>
                <p>Install Python from <a style='color:#38e2ff' href='https://www.python.org/downloads/macos/'>python.org</a> (or Homebrew <code>brew install python</code>), then click Retry below.</p>
                <button onclick="window.webkit.messageHandlers.preetRetryCore.postMessage(true)" style='margin-top:12px;padding:10px 22px;border-radius:999px;border:none;background:#38e2ff;color:#020818;font-weight:700;cursor:pointer'>🔄 Retry Starting PREET</button>
                </body></html>
                """
                self.webView.loadHTMLString(fallback, baseURL: nil)
            }
            return
        }
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.25) {
            self.loadWhenReady(attempts: attempts - 1)
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = PreetAppDelegate()
app.delegate = delegate
app.run()
