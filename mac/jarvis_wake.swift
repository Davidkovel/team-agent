import AVFoundation
import Cocoa
import Speech

// MARK: - «Jarvis»: a palavra que o acorda (14 dez, David: «para ativá-lo... ou dizer a palavra Jarvis»)
//
// O microfone fica sempre aberto enquanto o Jarvis está fechado (por isso o ponto laranja do macOS fica aceso).
// Para gastar pouco, o reconhecimento de fala só corre quando há voz: o tap mede o volume e, acima do ruído de fundo,
// abre um pedido ao SFSpeechRecognizer **no próprio Mac** (nunca no servidor da Apple), com o meio segundo de antes.
// Ao ouvir «Jarvis» abre a pílula a ouvir. Com a pílula aberta (o Jarvis a ouvir ou a falar) isto está parado,
// para ele não se ouvir a si próprio: o `Jarvis.show()` chama `pause()` e o `close()` chama `resume()`.
// Ligar/desligar: menu da estrela, «Acordar com a palavra Jarvis» (UserDefaults `jarvisWake`, ligado por omissão).

final class JarvisWake {
    static let shared = JarvisWake()

    let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "pt-PT"))
    private var engine = AVAudioEngine()
    private let q = DispatchQueue(label: "pt.amg.jarvis.wake")
    private var tapped = false
    private var listening = false          // o motor está a correr

    // só na fila `q`
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var ring: [AVAudioPCMBuffer] = []
    private var floor: Float = 0.004       // ruído de fundo
    private var lastVoice = Date()
    private var began = Date()
    private var fired = false

    private var lastFire = Date.distantPast
    private var restartLater: DispatchWorkItem?

    var enabled: Bool {
        get { UserDefaults.standard.object(forKey: "jarvisWake") as? Bool ?? true }
        set { UserDefaults.standard.set(newValue, forKey: "jarvisWake"); newValue ? resume() : pause() }
    }

    init() {
        NotificationCenter.default.addObserver(forName: .AVAudioEngineConfigurationChange, object: nil, queue: .main) { [weak self] n in
            // mudou o microfone (AirPods, outro ecrã): volta a abrir com o formato novo
            guard let self, (n.object as? AVAudioEngine) === self.engine, self.listening else { return }
            jlog("wake: o microfone mudou, recomeço")
            self.pause()
            self.later(1.0)
        }
    }

    /// Começa a vigiar (com a app, e sempre que a pílula fecha).
    func resume() {
        dispatchPrecondition(condition: .onQueue(.main))
        restartLater?.cancel()
        guard enabled, !listening, !Jarvis.shared.isOpen else { jlog("wake: não começo (ligado=\(enabled) já=\(listening) aberto=\(Jarvis.shared.isOpen))"); return }
        guard SFSpeechRecognizer.authorizationStatus() == .authorized,
              AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else {
            // ainda sem autorização: pede-a uma vez (o mesmo pedido do ⌥J) e volta a tentar
            Jarvis.shared.allowed { [weak self] ok, _ in if ok { self?.resume() } else { jlog("wake: sem autorização") } }
            return
        }
        guard let r = recognizer, r.supportsOnDeviceRecognition else {
            jlog("wake: o reconhecimento pt-PT no Mac não está disponível; a palavra fica desligada")
            return
        }
        engine = AVAudioEngine()
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else { later(5); return }
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buf, _ in
            guard let self, let copy = buf.jCopy() else { return }
            let rms = buf.jRMS()
            self.q.async { self.hear(copy, rms) }
        }
        tapped = true
        engine.prepare()
        do {
            try engine.start()
            listening = true
            jlog("wake: à escuta de «Jarvis» (\(Int(format.sampleRate)) Hz)")
        } catch {
            jlog("wake: microfone \(error.localizedDescription)")
            stopEngine()
            later(10)
        }
    }

    /// Pára (a pílula abriu, ou desligado no menu). Larga o microfone por inteiro.
    func pause() {
        dispatchPrecondition(condition: .onQueue(.main))
        restartLater?.cancel()
        guard listening || tapped else { return }
        stopEngine()
        q.async { self.endTask(); self.ring.removeAll() }
    }

    private func stopEngine() {
        if engine.isRunning { engine.stop() }
        if tapped { engine.inputNode.removeTap(onBus: 0); tapped = false }
        listening = false
    }

    private func later(_ s: Double) {
        restartLater?.cancel()
        let w = DispatchWorkItem { [weak self] in self?.resume() }
        restartLater = w
        DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: w)
    }

    // MARK: na fila q

    private func hear(_ buf: AVAudioPCMBuffer, _ rms: Float) {
        let voice = rms > Swift.max(0.009, floor * 3.2)
        if let request {
            request.append(buf)
            if voice { lastVoice = Date() }
            let now = Date()
            if now.timeIntervalSince(lastVoice) > 1.1 || now.timeIntervalSince(began) > 8 { endTask() }
            return
        }
        if !voice { floor = floor * 0.99 + rms * 0.01 }
        ring.append(buf)
        if ring.count > 24 { ring.removeFirst(ring.count - 24) }   // ~0,5 s antes da voz
        if voice { beginTask() }
    }

    private func beginTask() {
        guard let recognizer else { return }
        let r = SFSpeechAudioBufferRecognitionRequest()
        r.shouldReportPartialResults = true
        r.requiresOnDeviceRecognition = true
        r.contextualStrings = ["Jarvis"]
        r.taskHint = .search
        ring.forEach { r.append($0) }
        ring.removeAll()
        request = r
        began = Date()
        lastVoice = Date()
        fired = false
        task = recognizer.recognitionTask(with: r) { [weak self] res, _ in
            guard let self, let res else { return }
            let text = res.bestTranscription.formattedString
            self.q.async {
                guard self.request === r, !self.fired, JarvisWake.heardName(text) else { return }
                self.fired = true
                self.endTask()
                DispatchQueue.main.async { self.fire(text) }
            }
        }
    }

    private func endTask() {
        request?.endAudio()
        task?.cancel()
        request = nil
        task = nil
    }

    // MARK: acordou

    private func fire(_ text: String) {
        guard enabled, !Jarvis.shared.isOpen, Date().timeIntervalSince(lastFire) > 2 else { return }
        lastFire = Date()
        jlog("wake: ouvi «\(text.prefix(40))»")
        NSSound(named: "Tink")?.play()
        // «Jarvis, que tempo faz?» dito de uma vez: pergunta logo; só «Jarvis»: abre a ouvir
        let rest = JarvisWake.afterName(text)
        // «Jarvis, para» enquanto a página desce sozinha: pára já, sem ir ao Hub
        if JarvisHands.shared.scrolling && JarvisHands.isStop(rest) { Jarvis.shared.stopScroll(); return }
        // «Jarvis, abre o YouTube»: pergunta logo (a partir de 2 palavras); só «Jarvis»: abre a ouvir
        if rest.split(separator: " ").count >= 2 { Jarvis.shared.ask(rest) } else { Jarvis.shared.listen(fresh: true) }
    }

    /// O reconhecimento em português escreve o nome de várias maneiras: Jarvis, Jarves, Jarbas, Djarvis, Charvis…
    static let name = try! NSRegularExpression(pattern: "(^|[^a-z])(d?j|ch|g|y)[aeo]r[vb][aeiy]s([^a-z]|$)")

    static func fold(_ s: String) -> String {
        s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "pt_PT")).lowercased()
    }

    static func heardName(_ text: String) -> Bool {
        let t = fold(text)
        return name.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)) != nil
    }

    static func afterName(_ text: String) -> String {
        let t = fold(text)
        guard let m = name.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)),
              let r = Range(m.range, in: t) else { return "" }
        // a mesma posição no texto original (fold mantém o comprimento em português)
        let cut = t.distance(from: t.startIndex, to: r.upperBound)
        guard cut <= text.count else { return "" }
        return String(text.dropFirst(cut)).trimmingCharacters(in: CharacterSet(charactersIn: " ,.!?;:"))
    }
}

extension AVAudioPCMBuffer {
    /// Cópia do bloco (o tap reutiliza o buffer depois de devolver).
    func jCopy() -> AVAudioPCMBuffer? {
        guard let c = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frameLength) else { return nil }
        c.frameLength = frameLength
        let n = Int(frameLength)
        if let s = floatChannelData, let d = c.floatChannelData {
            for ch in 0..<Int(format.channelCount) { d[ch].update(from: s[ch], count: n) }
        } else if let s = int16ChannelData, let d = c.int16ChannelData {
            for ch in 0..<Int(format.channelCount) { d[ch].update(from: s[ch], count: n) }
        } else { return nil }
        return c
    }

    /// Volume médio (RMS) do 1.º canal, de 4 em 4 amostras.
    func jRMS() -> Float {
        guard let ch = floatChannelData?[0] else { return 0 }
        let n = Int(frameLength)
        var sum: Float = 0
        var i = 0
        while i < n { sum += ch[i] * ch[i]; i += 4 }
        return (sum / Float(Swift.max(1, n / 4))).squareRoot()
    }

    /// O tom da voz em Hz (autocorrelação normalizada, 75–400 Hz), ou nil se não for voz clara.
    func jPitch() -> Float? {
        guard let ch = floatChannelData?[0] else { return nil }
        let n = Int(frameLength)
        let sr = Float(format.sampleRate)
        guard n >= 512, sr > 0 else { return nil }
        // reduz para ~12 kHz: chega para a voz e gasta 4x menos
        let step = Swift.max(1, Int(sr / 12000))
        let m = n / step
        var x = [Float](repeating: 0, count: m)
        var mean: Float = 0
        for i in 0..<m { x[i] = ch[i * step]; mean += x[i] }
        mean /= Float(m)
        for i in 0..<m { x[i] -= mean }
        let rate = sr / Float(step)
        let minLag = Int(rate / 400), maxLag = Swift.min(m / 2, Int(rate / 75))
        guard maxLag > minLag else { return nil }
        var best: Float = 0, bestLag = 0
        for lag in minLag...maxLag {
            var s: Float = 0, e1: Float = 0, e2: Float = 0
            var i = 0
            let len = m - lag
            while i < len { let a = x[i], b = x[i + lag]; s += a * b; e1 += a * a; e2 += b * b; i += 1 }
            let r = s / (e1 * e2).squareRoot().nonZero
            if r > best { best = r; bestLag = lag }
        }
        guard best > 0.55, bestLag > 0 else { return nil }
        return rate / Float(bestLag)
    }
}

private extension Float {
    var nonZero: Float { self == 0 ? 1 : self }
}
