// jarvis_sky.swift: o que o Skydive da OpenAI (dez 2026) faz, no nosso Jarvis (16 Dez, David: «quero fazer as
// funcionalidades todas iguais ou melhores»). Olhos (o ecrã e a câmara), prints, e-mails no Gmail com o print colado,
// o Calendário do Mac, o círculo que mostra onde carregar, o ritmo das mãos, truques de sons (estalar os dedos, palmas,
// assobiar, bater na mesa) e tarefas de vários passos a ver o ecrã. Pára com Esc, ou mexendo no rato.
import Cocoa
import AVFoundation
import EventKit
import SoundAnalysis

// MARK: o círculo no ecrã

/// Um anel que pulsa à volta de uma coisa no ecrã: o que as mãos vão carregar, ou o que ele perguntou onde está.
/// Não apanha cliques: o rato passa através dele.
final class JarvisRing {
    static let shared = JarvisRing()
    private var win: NSWindow?
    private var hideLater: DispatchWorkItem?

    /// `r` em coordenadas de cima à esquerda (as do AX e do rato).
    func show(_ r: CGRect, note: String = "", seconds: Double = 2.4) {
        guard let top = NSScreen.screens.first?.frame.height, r.width > 0, r.height > 0 else { return }
        var box = r.insetBy(dx: -8, dy: -8)
        if box.width < 44 { box = box.insetBy(dx: (box.width - 44) / 2, dy: 0) }
        if box.height < 44 { box = box.insetBy(dx: 0, dy: (box.height - 44) / 2) }
        let labelH: CGFloat = note.isEmpty ? 0 : 30
        let w = Swift.max(box.width, note.isEmpty ? 0 : 240) + 12
        let frame = NSRect(x: box.midX - w / 2, y: top - box.maxY - 6 - labelH, width: w, height: box.height + 12 + labelH)
        hideLater?.cancel()
        let win = self.win ?? make()
        self.win = win
        win.setFrame(frame, display: false)
        guard let root = win.contentView?.layer else { return }
        root.sublayers?.forEach { $0.removeFromSuperlayer() }
        let ring = CAShapeLayer()
        let rect = CGRect(x: (w - box.width) / 2, y: labelH + 6, width: box.width, height: box.height)
        let radius = Swift.min(16, Swift.min(box.width, box.height) / 2)
        ring.path = CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
        ring.fillColor = NSColor.systemCyan.withAlphaComponent(0.10).cgColor
        ring.strokeColor = NSColor.systemCyan.cgColor
        ring.lineWidth = 3
        ring.shadowColor = NSColor.systemCyan.cgColor
        ring.shadowRadius = 9
        ring.shadowOpacity = 0.9
        ring.shadowOffset = .zero
        let pulse = CABasicAnimation(keyPath: "opacity")
        pulse.fromValue = 1
        pulse.toValue = 0.35
        pulse.duration = 0.55
        pulse.autoreverses = true
        pulse.repeatCount = .infinity
        ring.add(pulse, forKey: "pulse")
        root.addSublayer(ring)
        if !note.isEmpty {
            let t = CATextLayer()
            t.string = note
            t.font = NSFont.systemFont(ofSize: 13, weight: .semibold)
            t.fontSize = 13
            t.foregroundColor = NSColor.white.cgColor
            t.backgroundColor = NSColor.black.withAlphaComponent(0.8).cgColor
            t.cornerRadius = 8
            t.alignmentMode = .center
            t.contentsScale = win.backingScaleFactor
            let tw = Swift.min(w, CGFloat(note.count) * 7.8 + 26)
            t.frame = CGRect(x: (w - tw) / 2, y: 2, width: tw, height: 22)
            root.addSublayer(t)
        }
        win.orderFrontRegardless()
        let h = DispatchWorkItem { [weak self] in self?.hide() }
        hideLater = h
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: h)
    }

    func hide() {
        hideLater?.cancel()
        win?.orderOut(nil)
    }

    private func make() -> NSWindow {
        let w = NSWindow(contentRect: .zero, styleMask: .borderless, backing: .buffered, defer: false)
        w.isOpaque = false
        w.backgroundColor = .clear
        w.hasShadow = false
        w.ignoresMouseEvents = true
        w.isReleasedWhenClosed = false
        w.level = .screenSaver
        w.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        let v = NSView()
        v.wantsLayer = true
        w.contentView = v
        return w
    }
}

// MARK: uma tarefa de vários passos

/// O cérebro disse "goal": o Jarvis faz as ações, espera que o ecrã assente, volta a lê-lo e pergunta o passo seguinte,
/// até ao fim (no máximo 12, o Hub conta). Enquanto dura: Esc pára tudo, e mexer no rato também (o rato é dele).
final class JarvisJob {
    static let shared = JarvisJob()
    private(set) var goal = ""
    private(set) var step = 0
    private(set) var run = 0
    private var monitor: Any?
    var active: Bool { !goal.isEmpty }

    func next(_ g: String) -> Int {
        if goal.isEmpty { begin() }
        goal = g
        step += 1
        return step
    }

    private func begin() {
        step = 0
        run += 1
        let hands = JarvisHands.shared
        hands.lastPos = hands.cursor()
        monitor = NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved, .leftMouseDown, .rightMouseDown]) { e in
            if e.cgEvent?.getIntegerValueField(.eventSourceUserData) == JarvisHands.mark { return }   // o rato das mãos
            let p = e.cgEvent?.location ?? hands.lastPos
            if e.type == .mouseMoved && hypot(p.x - hands.lastPos.x, p.y - hands.lastPos.y) < 36 { return }
            DispatchQueue.main.async { Jarvis.shared.takeover() }
        }
    }

    func end() {
        guard active else { return }
        goal = ""
        step = 0
        run += 1
        if let monitor { NSEvent.removeMonitor(monitor) }
        monitor = nil
    }
}

// MARK: a câmara

/// Uma foto pela câmara do Mac (uma folha, um caderno, uma coisa na mão dele), para o cérebro ver.
final class JarvisEye: NSObject, AVCapturePhotoCaptureDelegate {
    static let shared = JarvisEye()
    private var session: AVCaptureSession?
    private var done: ((Data?) -> Void)?

    func photo(_ done: @escaping (Data?) -> Void) {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized: break
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { ok in DispatchQueue.main.async { ok ? self.photo(done) : done(nil) } }
            return
        default:
            done(nil)
            return
        }
        guard session == nil, let cam = AVCaptureDevice.default(for: .video), let input = try? AVCaptureDeviceInput(device: cam)
        else { done(nil); return }
        let s = AVCaptureSession()
        s.sessionPreset = .photo
        let out = AVCapturePhotoOutput()
        guard s.canAddInput(input), s.canAddOutput(out) else { done(nil); return }
        s.addInput(input)
        s.addOutput(out)
        session = s
        self.done = done
        background {
            s.startRunning()
            Thread.sleep(forTimeInterval: 1.4)   // a luz acerta-se primeiro (a primeira imagem sai escura)
            DispatchQueue.main.async {
                let jpeg = out.availablePhotoCodecTypes.contains(.jpeg)
                out.capturePhoto(with: jpeg ? AVCapturePhotoSettings(format: [AVVideoCodecKey: AVVideoCodecType.jpeg]) : AVCapturePhotoSettings(),
                                 delegate: self)
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self] in   // a câmara não respondeu
            guard let self, self.session === s else { return }
            self.finish(nil)
        }
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        let data = photo.fileDataRepresentation()
        DispatchQueue.main.async { self.finish(data) }
    }

    private func finish(_ data: Data?) {
        let d = done
        let s = session
        done = nil
        session = nil
        background { s?.stopRunning() }
        d?(data)
    }
}

// MARK: os sons dos truques

/// Estalar os dedos, bater palmas, assobiar, bater na mesa: o classificador de sons do próprio Mac (SoundAnalysis),
/// só para os sons que têm um truque. Ouve com o microfone que estiver aberto (o da palavra «Jarvis» ou o da pílula).
final class JarvisSounds: NSObject, SNResultsObserving {
    static let shared = JarvisSounds()
    static let labels: [(String, String)] = [("finger_snapping", "snap"), ("clapping", "clap"), ("whistling", "whistle"), ("knock", "knock")]
    var wanted: Set<String> = []
    private let q = DispatchQueue(label: "pt.amg.jarvis.sons")
    private var lastFire = Date.distantPast

    /// O que dar a cada pedaço de som de um microfone com este formato; nil sem truques de som.
    func feeder(_ format: AVAudioFormat) -> ((AVAudioPCMBuffer) -> Void)? {
        guard !wanted.isEmpty, let r = try? SNClassifySoundRequest(classifierIdentifier: .version1) else { return nil }
        let a = SNAudioStreamAnalyzer(format: format)
        r.overlapFactor = 0.5
        guard (try? a.add(r, withObserver: self)) != nil else { return nil }
        var pos: AVAudioFramePosition = 0
        let q = self.q
        return { buf in
            q.async {
                a.analyze(buf, atAudioFramePosition: pos)
                pos += AVAudioFramePosition(buf.frameLength)
            }
        }
    }

    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let r = result as? SNClassificationResult else { return }
        for (label, key) in Self.labels where wanted.contains(key) {
            if let c = r.classification(forIdentifier: label), c.confidence > (key == "snap" ? 0.6 : 0.75) {
                jlog("som: \(label) \(String(format: "%.2f", c.confidence))")
                DispatchQueue.main.async { self.fire(key) }
                return
            }
        }
    }

    private func fire(_ key: String) {
        guard Date().timeIntervalSince(lastFire) > 3, !Jarvis.shared.voice.isSpeaking, Jarvis.shared.mouth?.isPlaying != true else { return }
        lastFire = Date()
        Jarvis.shared.trick(key)
    }
}

// MARK: o Calendário do Mac

/// O Calendário (EventKit): os próximos 21 dias vão para o Hub (que responde «o que tenho amanhã?» sozinho, também no
/// telemóvel); marcar, mudar e apagar fazem-se aqui.
final class JarvisCalendar {
    static let shared = JarvisCalendar()
    let store = EKEventStore()
    private var later: DispatchWorkItem?
    private var started = false
    let stamp: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm"
        return f
    }()
    let said: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "pt_PT")
        f.dateFormat = "EEE d/M 'às' HH:mm"
        return f
    }()

    var allowed: Bool { EKEventStore.authorizationStatus(for: .event) == .fullAccess }

    func access(_ done: @escaping (Bool) -> Void) {
        if allowed { done(true); return }
        guard EKEventStore.authorizationStatus(for: .event) == .notDetermined else { done(false); return }
        store.requestFullAccessToEvents { ok, _ in DispatchQueue.main.async { done(ok) } }
    }

    func start() {
        access { [weak self] ok in
            guard let self, ok, !self.started else { if !ok { jlog("agenda: sem acesso ao Calendário") }; return }
            self.started = true
            self.sync()
            NotificationCenter.default.addObserver(forName: .EKEventStoreChanged, object: self.store, queue: .main) { [weak self] _ in self?.soon() }
            Timer.scheduledTimer(withTimeInterval: 900, repeats: true) { [weak self] _ in self?.sync() }
        }
    }

    func soon() {
        later?.cancel()
        let w = DispatchWorkItem { [weak self] in self?.sync() }
        later = w
        DispatchQueue.main.asyncAfter(deadline: .now() + 2, execute: w)
    }

    func sync() {
        guard allowed else { return }
        let from = Calendar.current.startOfDay(for: Date())
        let to = from.addingTimeInterval(21 * 86400)
        let rows: [[String: Any]] = store.events(matching: store.predicateForEvents(withStart: from, end: to, calendars: nil))
            .prefix(400).map { e in
                ["id": e.eventIdentifier ?? "", "title": e.title ?? "", "start": stamp.string(from: e.startDate),
                 "end": stamp.string(from: e.endDate), "all_day": e.isAllDay, "cal": e.calendar?.title ?? "", "place": e.location ?? ""]
            }
        Jarvis.shared.call("api/jarvis/calendar", ["events": rows], timeout: 15) { res in
            jlog("agenda: \(rows.count) eventos para o Hub \(res == nil ? "(falhou)" : "")")
        }
    }

    /// O evento certo: num que se repete, o do dia `was` (o mesmo id serve a todos os dias).
    private func find(_ id: String, was: String) -> EKEvent? {
        if let day = stamp.date(from: was) {
            let near = store.events(matching: store.predicateForEvents(withStart: day.addingTimeInterval(-60), end: day.addingTimeInterval(86400), calendars: nil))
            if let e = near.first(where: { $0.eventIdentifier == id && abs($0.startDate.timeIntervalSince(day)) < 60 }) { return e }
        }
        return store.event(withIdentifier: id)
    }

    func run(_ a: [String: Any], _ report: @escaping (Bool, String) -> Void) {
        access { [weak self] ok in
            guard let self else { return }
            guard ok else {
                report(false, "Para mexer na agenda, liga o Agente AMG em Definições, Privacidade e segurança, Calendários.")
                return
            }
            let type = a["type"] as? String ?? ""
            let minutes = (a["minutes"] as? NSNumber)?.doubleValue
            do {
                switch type {
                case "event":
                    guard let start = self.stamp.date(from: a["start"] as? String ?? "") else { report(false, "Não percebi a hora do evento."); return }
                    let e = EKEvent(eventStore: self.store)
                    e.title = (a["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "Evento"
                    e.startDate = start
                    e.endDate = start.addingTimeInterval((minutes ?? 60) * 60)
                    if let place = a["place"] as? String, !place.isEmpty { e.location = place }
                    e.calendar = self.store.defaultCalendarForNewEvents
                    try self.store.save(e, span: .thisEvent)
                    report(true, "📅 Marquei «\(e.title ?? "")», \(self.said.string(from: start)).")
                case "move_event":
                    guard let e = self.find(a["id"] as? String ?? "", was: a["was"] as? String ?? ""),
                          let start = self.stamp.date(from: a["start"] as? String ?? "") else { report(false, "Não encontrei esse evento na agenda."); return }
                    let long = minutes.map { $0 * 60 } ?? e.endDate.timeIntervalSince(e.startDate)
                    e.startDate = start
                    e.endDate = start.addingTimeInterval(long)
                    try self.store.save(e, span: .thisEvent)
                    report(true, "📅 «\(e.title ?? "")» passou para \(self.said.string(from: start)).")
                case "delete_event":
                    guard let e = self.find(a["id"] as? String ?? "", was: a["was"] as? String ?? "") else { report(false, "Não encontrei esse evento na agenda."); return }
                    let title = e.title ?? ""
                    try self.store.remove(e, span: .thisEvent)
                    report(true, "🗑 Apaguei «\(title)».")
                default:
                    return
                }
                self.soon()
            } catch {
                report(false, "O Calendário não deixou: \(error.localizedDescription)")
            }
        }
    }
}

// MARK: o Jarvis: olhos, prints, e-mail, apontar, ritmo, truques

extension Jarvis {
    var eyesDir: String { home + "/brain/olhos" }

    /// Uma imagem nova em olhos/ (o Hub só deixa o cérebro abrir imagens daqui); ficam as últimas 40.
    func eyesFile(_ kind: String, ext: String = "jpg") -> String {
        let fm = FileManager.default
        try? fm.createDirectory(atPath: eyesDir, withIntermediateDirectories: true)
        let f = DateFormatter()
        f.dateFormat = "yyyyMMdd-HHmmss"
        if let old = try? fm.contentsOfDirectory(atPath: eyesDir), old.count > 40 {
            for n in old.sorted().prefix(old.count - 40) { try? fm.removeItem(atPath: eyesDir + "/" + n) }
        }
        return "\(eyesDir)/\(f.string(from: Date()))-\(kind).\(ext)"
    }

    /// A janela da frente, pelo número dela (o print dela sai sem o que está por cima, a pílula incluída).
    func frontWindowID() -> Int? {
        guard let pid = NSWorkspace.shared.frontmostApplication?.processIdentifier,
              let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]]
        else { return nil }
        for w in list where (w[kCGWindowOwnerPID as String] as? Int32) == pid && (w[kCGWindowLayer as String] as? Int) == 0 {
            if let b = w[kCGWindowBounds as String] as? NSDictionary, let r = CGRect(dictionaryRepresentation: b), r.width > 200, r.height > 150 {
                return w[kCGWindowNumber as String] as? Int
            }
        }
        return nil
    }

    /// Gravação do ecrã: sem ela, um print só mostra o fundo. Pede-a uma vez e diz onde se liga.
    func canSeeScreen() -> Bool {
        if CGPreflightScreenCaptureAccess() { return true }
        CGRequestScreenCaptureAccess()
        handsReport(false, "Para eu ver o ecrã, liga o Agente AMG em Definições, Privacidade e segurança, Gravação do ecrã e áudio do sistema.")
        return false
    }

    /// "look": tira a imagem (a janela da frente, ou pela câmara) e volta a perguntar ao cérebro com ela.
    func look(_ a: [String: Any]) {
        let camera = (a["src"] as? String) == "camera"
        let asked = (a["ask"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? m.heard
        let question = asked.isEmpty ? "O que vês?" : asked
        let wait = (a["wait"] as? NSNumber)?.doubleValue ?? 0.3
        let mine = turn
        m.phase = .thinking
        m.status = camera ? "📷 A olhar pela câmara" : "👀 A olhar para o ecrã"
        show()
        if camera {
            JarvisEye.shared.photo { [weak self] data in
                guard let self, mine == self.turn else { return }
                guard let data else {
                    self.answer(["say": "Não consegui usar a câmara. Liga o Agente AMG em Definições, Privacidade e segurança, Câmara."])
                    return
                }
                let path = self.eyesFile("cam")
                background {
                    try? data.write(to: URL(fileURLWithPath: path))
                    shell("/usr/bin/sips", ["-Z", "1800", path])
                    DispatchQueue.main.async { if mine == self.turn { self.ask(question, images: [path], goal: JarvisJob.shared.goal, step: JarvisJob.shared.step) } }
                }
            }
            return
        }
        guard canSeeScreen() else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + wait) { [weak self] in
            guard let self, mine == self.turn else { return }
            let path = self.eyesFile("ecra")
            let win = self.frontWindowID()
            JarvisRing.shared.hide()
            background {
                shell("/usr/sbin/screencapture", ["-x", "-t", "jpg"] + (win.map { ["-o", "-l", "\($0)"] } ?? ["-m"]) + [path])
                shell("/usr/bin/sips", ["-Z", "1800", path])
                DispatchQueue.main.async {
                    guard mine == self.turn else { return }
                    guard FileManager.default.fileExists(atPath: path) else { self.answer(["say": "Não consegui tirar a imagem do ecrã."]); return }
                    self.ask(question, images: [path], goal: JarvisJob.shared.goal, step: JarvisJob.shared.step)
                }
            }
        }
    }

    /// "shot": um print (da janela da frente, do ecrã todo, ou só do elemento [N]) fica copiado, pronto a colar.
    func shot(_ a: [String: Any]) {
        guard canSeeScreen() else { return }
        var rect: CGRect?
        var win: Int?
        if let el = (a["el"] as? NSNumber)?.intValue, el >= 0, el < hands.seen.count {
            rect = hands.seen[el].frame
        } else if (a["what"] as? String) != "screen" {
            win = frontWindowID()
            rect = hands.frontWindow()
        }
        let path = eyesFile("print", ext: "png")
        var args = ["-x", "-t", "png"]
        if let win { args += ["-o", "-l", "\(win)"] } else if let r = rect {
            args += ["-R", "\(Int(r.minX)),\(Int(r.minY)),\(Int(r.width)),\(Int(r.height))"]
        } else { args += ["-m"] }
        JarvisRing.shared.hide()
        background {
            shell("/usr/sbin/screencapture", args + [path])
            let img = NSImage(contentsOfFile: path)
            DispatchQueue.main.async {
                guard let img else { self.handsReport(false, "Não consegui tirar o print."); return }
                NSPasteboard.general.clearContents()
                NSPasteboard.general.writeObjects([img])
                if let r = rect ?? NSScreen.screens.first.map({ CGRect(origin: .zero, size: $0.frame.size) }) {
                    JarvisRing.shared.show(r, note: "📸 copiado", seconds: 1.2)
                }
                self.handsReport(true, "📸 Print copiado (⌘V para colar)")
            }
        }
    }

    /// "mail": o e-mail escrito no Gmail, aberto à frente para ele ler. Um nome sem @ procura-se nos Contactos do Mac.
    /// "paste": cola no corpo o print acabado de tirar. Enviar só depois do «sim» (mail_send).
    func mail(_ a: [String: Any]) {
        let to = a["to"] as? String ?? ""
        let subject = a["subject"] as? String ?? ""
        let body = a["body"] as? String ?? ""
        let paste = a["paste"] as? Bool ?? false
        background {
            let addr = to.isEmpty || to.contains("@") ? to : self.emailOf(to)
            var c = URLComponents(string: "https://mail.google.com/mail/")!
            c.queryItems = [URLQueryItem(name: "view", value: "cm"), URLQueryItem(name: "fs", value: "1"),
                            URLQueryItem(name: "to", value: addr), URLQueryItem(name: "su", value: subject),
                            URLQueryItem(name: "body", value: body)]
            c.percentEncodedQuery = c.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
            DispatchQueue.main.async {
                guard let u = c.url else { return }
                self.hands.openURL(u.absoluteString)
                if !to.isEmpty && addr.isEmpty { self.handsReport(false, "Não encontrei o e-mail de \(to) nos Contactos. Escreve-o no «Para».") }
                if paste { DispatchQueue.main.asyncAfter(deadline: .now() + 5) { self.pasteInMail(0) } }
            }
        }
    }

    func emailOf(_ name: String) -> String {
        let src = """
        on run argv
          tell application "Contacts"
            set ps to (every person whose name contains (item 1 of argv))
            if ps is {} then return ""
            repeat with p in ps
              if (count of emails of p) > 0 then return value of first email of p
            end repeat
          end tell
          return ""
        end run
        """
        return osa(src, [name]).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// O corpo do e-mail no Gmail (pela acessibilidade), o cursor no fim, ⌘V. Tenta 3 vezes enquanto a página abre.
    func pasteInMail(_ tries: Int) {
        guard trusted() else { return }
        hands.screen(fresh: 0) { [weak self] _ in
            guard let self else { return }
            let areas = self.hands.seen.filter { $0.role == "AXTextArea" }
            let body = areas.first { a in let t = jfold(a.text); return ["corpo", "body", "mensagem", "message"].contains { t.contains($0) } } ?? areas.last
            guard let body else {
                if tries < 3 { DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { self.pasteInMail(tries + 1) } }
                else { self.handsReport(false, "Não consegui colar o print: carrega no texto do e-mail e faz ⌘V.") }
                return
            }
            AXUIElementSetAttributeValue(body.el, kAXFocusedAttribute as CFString, kCFBooleanTrue)
            self.freeKeys()
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                self.hands.keys("cmd+down")
                self.hands.keys("return")
                self.hands.keys("cmd+v")
                self.handsReport(true, "📎 Print colado no e-mail")
            }
        }
    }

    /// Depois do «sim»: ⌘↩ (enviar, no Gmail). Vê depois se o e-mail fechou mesmo.
    func mailSend() {
        guard trusted() else { handsReport(false, handsOff ?? ""); return }
        freeKeys()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
            self.hands.keys("cmd+return")
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) {
                self.hands.screen(fresh: 0) { _ in
                    let open = self.hands.seen.contains { $0.role == "AXButton" && ["enviar", "send"].contains(jfold($0.text)) }
                    self.handsReport(!open, open ? "Carreguei em ⌘↩, mas o e-mail ainda está aberto. Carrega tu em Enviar." : "📨 E-mail enviado.")
                }
            }
        }
    }

    /// "point": o círculo à volta do elemento [N], sem clicar («onde está o botão de…»).
    func point(_ a: [String: Any]) {
        let note = (a["note"] as? String) ?? (a["text"] as? String) ?? ""
        let el = (a["el"] as? NSNumber)?.intValue ?? -1
        let k = jfold(a["text"] as? String ?? "")
        let i = el >= 0 && el < hands.seen.count ? el : hands.seen.firstIndex { !k.isEmpty && jfold($0.text) == k }
        guard let i else { hands.say("Não encontrei isso no ecrã."); return }
        JarvisRing.shared.show(hands.seen[i].frame, note: note.isEmpty ? "aqui" : "👉 " + note, seconds: 4)
    }

    /// "tricks": os sons com truque mudaram; o microfone da palavra «Jarvis» passa a ouvi-los (ou deixa).
    func setSounds(_ sounds: [String]) {
        JarvisSounds.shared.wanted = Set(sounds)
        jlog("truques: sons \(sounds)")
        if !isOpen { JarvisWake.shared.pause(); JarvisWake.shared.resume() }
    }

    func loadTricks() {
        call("api/jarvis/truques", nil, timeout: 10) { [weak self] res in
            guard let res else { return }
            self?.setSounds(res["sounds"] as? [String] ?? [])
        }
    }

    /// Um som com truque (estalaram-se os dedos…): o Hub diz o que ele ensinou para esse som, e faz-se.
    func trick(_ key: String) {
        guard m.phase != .thinking else { return }
        jlog("truque: \(key)")
        ask("", sound: key)
    }

    /// Ele mexeu no rato a meio de uma tarefa: o rato é dele, o Jarvis pára.
    func takeover() {
        guard JarvisJob.shared.active else { return }
        jlog("tarefa: ele mexeu no rato, parei")
        JarvisJob.shared.end()
        hands.stop()
        JarvisRing.shared.hide()
        turn += 1   // a resposta que vinha a caminho já não conta
        m.card = nil
        m.status = ""
        m.say = "Parei: mexeste no rato. É teu."
        m.phase = .answer
        show()
        hide(after: 3)
    }

    /// O passo seguinte de uma tarefa: espera que o ecrã assente e volta a perguntar, com o ecrã novo.
    func nextStep(_ goal: String, after wait: Double) {
        let job = JarvisJob.shared
        let n = job.next(goal)
        let run = job.run
        m.phase = .thinking
        m.status = "Passo \(n) · Esc ou mexe no rato para parar"
        show()
        DispatchQueue.main.asyncAfter(deadline: .now() + wait) { [weak self] in
            guard let self, job.run == run, job.active else { return }
            self.ask("", goal: goal, step: n)
        }
    }
}
