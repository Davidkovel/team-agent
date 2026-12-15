import Cocoa
import Carbon
import ApplicationServices

// As mãos do Jarvis (15 Dez). O David mandou o vídeo de um assistente que mexe no PC ao vivo: «pausa o jogo», «abre o
// Chrome», «vai ao YouTube», «desce um bocado… mais… continua até eu dizer para parar», «abre este vídeo». E disse:
// «quando lhe digo para abrir alguma coisa ele diz que tem um erro… eu não quero nenhum delay… se eu te mandar fazer
// alguma tarefa eu quero vê-la tu a fazeres». Aqui está o que o Mac faz no ecrã, à vista: o rato vai até ao sítio, a
// página desce devagar, o vídeo abre. O Hub (backend/app/jarvis.py, «the hands») percebe estas ordens sem IA num
// milissegundo; este ficheiro só as faz. Nada aqui diz «erro»: o que não se encontra procura-se de outra maneira.
//
// Rato e teclado precisam da Acessibilidade (Definições › Privacidade e segurança › Acessibilidade › Agente AMG).

/// «Definições do Sistema» → «definicoesdosistema»: para comparar nomes ditos com nomes de apps e botões.
func jfold(_ s: String) -> String {
    s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "pt_PT"))
        .lowercased().filter { $0.isLetter || $0.isNumber }
}

final class JarvisHands {
    static let shared = JarvisHands()

    /// O que as mãos têm para contar na pílula («Não encontrei «Subscrever» no ecrã»).
    var say: (String) -> Void = { _ in }

    // MARK: abrir

    private var appList: [(key: String, url: URL)] = []
    private var appListAt = Date.distantPast

    /// As apps do Mac, pelo nome do ficheiro e pelo nome em português («Definições do Sistema»).
    func apps() -> [(key: String, url: URL)] {
        if Date().timeIntervalSince(appListAt) < 120, !appList.isEmpty { return appList }
        var out: [(key: String, url: URL)] = []
        let fm = FileManager.default
        func add(_ path: String) {
            let url = URL(fileURLWithPath: path)
            let file = jfold(url.deletingPathExtension().lastPathComponent)
            out.append((file, url))
            let shown = jfold((fm.displayName(atPath: path) as NSString).deletingPathExtension)
            if !shown.isEmpty && shown != file { out.append((shown, url)) }
        }
        let dirs = ["/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
                    NSHomeDirectory() + "/Applications", "/System/Library/CoreServices/Applications"]
        for d in dirs {
            for f in (try? fm.contentsOfDirectory(atPath: d)) ?? [] where !f.hasPrefix(".") {
                let p = d + "/" + f
                if f.hasSuffix(".app") { add(p); continue }
                var dir: ObjCBool = false
                if d == "/Applications", fm.fileExists(atPath: p, isDirectory: &dir), dir.boolValue {   // «Adobe Photoshop 2025/…»
                    for g in (try? fm.contentsOfDirectory(atPath: p)) ?? [] where g.hasSuffix(".app") { add(p + "/" + g) }
                }
            }
        }
        appList = out
        appListAt = Date()
        return out
    }

    /// A app com este nome, ou a mais parecida: «photoshop» → Adobe Photoshop 2025, «code» → Visual Studio Code.
    func findApp(_ name: String) -> URL? {
        let k = jfold(name)
        guard k.count >= 2 else { return nil }
        let all = apps()
        if let hit = all.first(where: { $0.key == k }) { return hit.url }
        if k.count >= 3, let hit = all.filter({ $0.key.hasPrefix(k) }).min(by: { $0.key.count < $1.key.count }) { return hit.url }
        if k.count >= 4, let hit = all.filter({ $0.key.contains(k) }).min(by: { $0.key.count < $1.key.count }) { return hit.url }
        if let hit = all.filter({ $0.key.count >= 4 && k.hasPrefix($0.key) }).max(by: { $0.key.count < $1.key.count }) { return hit.url }
        return nil
    }

    /// Uma app aberta com este nome (para a trazer à frente, fechar ou esconder).
    func running(_ name: String) -> NSRunningApplication? {
        let k = jfold(name)
        guard !k.isEmpty else { return nil }
        let all = NSWorkspace.shared.runningApplications.filter { $0.activationPolicy == .regular }
        return all.first { jfold($0.localizedName ?? "") == k }
            ?? all.first { k.count >= 3 && jfold($0.localizedName ?? "").hasPrefix(k) }
            ?? all.first { k.count >= 4 && jfold($0.localizedName ?? "").contains(k) }
    }

    /// «Abre o X»: a app (aberta ou instalada) vem para a frente; se não existe, o site dela (`web`) ou o primeiro
    /// resultado da pesquisa com esse nome. Nunca «não encontrei».
    func open(_ name: String, web: String = "") {
        let url = running(name)?.bundleURL ?? findApp(name)
        guard let url else { site(name, web); return }
        let c = NSWorkspace.OpenConfiguration()
        c.activates = true
        NSWorkspace.shared.openApplication(at: url, configuration: c) { _, err in
            guard let err else { return }
            jlog("abrir \(name): \(err.localizedDescription)")
            DispatchQueue.main.async { self.site(name, web) }
        }
    }

    private func site(_ name: String, _ web: String) {
        if web.hasPrefix("http") { openURL(web); return }
        // «\» no DuckDuckGo salta para o primeiro resultado: «abre o Figma» sem a app → figma.com
        openURL("https://duckduckgo.com/?q=%5C" + (name.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? name))
    }

    /// Um link no browser por omissão, ou no que ele disse («abre o Gmail no Safari»).
    func openURL(_ s: String, in browser: String = "") {
        guard let u = URL(string: s) else { return }
        if !browser.isEmpty, let app = findApp(browser) {
            let c = NSWorkspace.OpenConfiguration()
            c.activates = true
            NSWorkspace.shared.open([u], withApplicationAt: app, configuration: c)
        } else {
            NSWorkspace.shared.open(u)
        }
    }

    // MARK: fechar, esconder

    func quit(_ name: String) {
        guard let app = name.isEmpty ? NSWorkspace.shared.frontmostApplication : running(name),
              app.processIdentifier != NSRunningApplication.current.processIdentifier,
              app.bundleIdentifier != "com.apple.finder" else {
            if !name.isEmpty { say("\(name) não está aberto.") }
            return
        }
        app.terminate()
    }

    func hide(_ name: String) {
        guard let app = name.isEmpty ? NSWorkspace.shared.frontmostApplication : running(name),
              app.processIdentifier != NSRunningApplication.current.processIdentifier else { return }
        app.hide()
    }

    // MARK: o rato, à vista

    func cursor() -> CGPoint { CGEvent(source: nil)?.location ?? .zero }   // origem em cima à esquerda, como o AX

    /// O rato desliza até `p` (como uma pessoa), depois `then`.
    func moveCursor(to p: CGPoint, seconds: Double = 0.32, then: (() -> Void)? = nil) {
        let from = cursor()
        let frames = Swift.max(1, Int(seconds * 60))
        var i = 0
        let t = Timer(timeInterval: 1.0 / 60, repeats: true) { t in
            i += 1
            let k = Double(i) / Double(frames)
            let e = k < 0.5 ? 4 * k * k * k : 1 - pow(-2 * k + 2, 3) / 2
            let q = CGPoint(x: from.x + (p.x - from.x) * e, y: from.y + (p.y - from.y) * e)
            CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: q, mouseButton: .left)?.post(tap: .cghidEventTap)
            if i >= frames { t.invalidate(); then?() }
        }
        RunLoop.main.add(t, forMode: .common)
    }

    func click(at p: CGPoint) {
        let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left)
        down?.setIntegerValueField(.mouseEventClickState, value: 1)
        down?.post(tap: .cghidEventTap)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) {
            let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left)
            up?.setIntegerValueField(.mouseEventClickState, value: 1)
            up?.post(tap: .cghidEventTap)
        }
    }

    /// A janela da frente no ecrã (coordenadas de cima à esquerda). Não precisa de gravação do ecrã: só os limites.
    func frontWindow() -> CGRect? {
        guard let pid = NSWorkspace.shared.frontmostApplication?.processIdentifier,
              let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]]
        else { return nil }
        for w in list where (w[kCGWindowOwnerPID as String] as? Int32) == pid && (w[kCGWindowLayer as String] as? Int) == 0 {
            if let b = w[kCGWindowBounds as String] as? NSDictionary, let r = CGRect(dictionaryRepresentation: b),
               r.width > 200, r.height > 150 { return r }
        }
        return nil
    }

    // MARK: rolar

    private var scrollTimer: Timer?
    private var keepUntil = Date()
    private var keepMode = false
    private var speed = 3.2          // px por frame a 60 Hz quando desce sozinho (~190 px/s: dá para ir lendo)
    private var direction = -1.0     // -1 desce, 1 sobe (na roda do rato, positivo é para cima)
    private var residue = 0.0
    /// A descer sozinho, à espera de «para».
    var scrolling: Bool { scrollTimer != nil && keepMode }

    func scroll(_ a: [String: Any]) {
        let amount = a["amount"] as? String ?? "page"
        if amount == "stop" { stop(); return }
        if let s = (a["speed"] as? NSNumber)?.intValue {
            speed = s > 0 ? Swift.min(speed * 1.7, 26) : Swift.max(speed / 1.7, 0.8)
            keepUntil = Date().addingTimeInterval(60)
            return
        }
        stop()
        direction = (a["dir"] as? String) == "up" ? 1 : -1
        aim { [weak self] in
            guard let self else { return }
            if amount == "keep" {
                self.keepMode = true
                self.keepUntil = Date().addingTimeInterval(60)
                self.tick { self.wheel(self.direction * self.speed); return Date() < self.keepUntil }
                return
            }
            let h = Double(self.frontWindow()?.height ?? 900)
            let total = ["small": 260, "page": h * 0.72, "big": h * 1.8, "end": 60000, "top": 60000][amount] ?? h * 0.72
            let frames = Int((amount == "small" ? 0.35 : amount == "end" || amount == "top" ? 0.9 : 0.55) * 60)
            var i = 0, done = 0.0
            self.tick {
                i += 1
                let eased = 1 - pow(1 - Double(i) / Double(frames), 3)   // arranca depressa e pousa devagar
                self.wheel(total * self.direction * eased - done)
                done = total * self.direction * eased
                return i < frames
            }
        }
    }

    func stop() {
        scrollTimer?.invalidate()
        scrollTimer = nil
        keepMode = false
        residue = 0
    }

    private func tick(_ step: @escaping () -> Bool) {
        let t = Timer(timeInterval: 1.0 / 60, repeats: true) { [weak self] _ in
            if !step() { self?.stop() }
        }
        scrollTimer = t
        RunLoop.main.add(t, forMode: .common)
    }

    private func wheel(_ dy: Double) {
        residue += dy
        let n = Int32(residue.rounded(.towardZero))
        guard n != 0 else { return }
        residue -= Double(n)
        CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: n, wheel2: 0, wheel3: 0)?.post(tap: .cghidEventTap)
    }

    /// A roda mexe o que está debaixo do rato: se ele está fora da janela da frente, o rato vai lá primeiro (à vista).
    private func aim(_ then: @escaping () -> Void) {
        guard let w = frontWindow(), !w.insetBy(dx: 12, dy: 80).contains(cursor()) else { then(); return }
        moveCursor(to: CGPoint(x: w.midX, y: w.minY + w.height * 0.6), seconds: 0.28, then: then)
    }

    static let stopWords: Set<String> = ["para", "pára", "pare", "parar", "chega", "stop", "basta", "pronto", "ok", "ja", "já", "esta", "está", "bom"]

    /// «para», «chega», «pronto, já está»: só palavras de parar, sem «para baixo».
    static func isStop(_ text: String) -> Bool {
        let w = text.lowercased().split { !$0.isLetter }.map(String.init)
        guard !w.isEmpty, w.count <= 4, !w.contains(where: { ["baixo", "cima", "mais", "rapido", "rápido", "devagar"].contains($0) }) else { return false }
        return w.allSatisfy { stopWords.contains($0) || ["o", "a", "isso", "isto", "ai", "aí", "jarvis", "de", "com", "descer", "subir", "scroll", "rolar"].contains($0) }
            && w.contains { ["para", "pára", "pare", "parar", "chega", "stop", "basta", "pronto"].contains($0) }
    }

    // MARK: teclado

    static let codes: [String: Int] = [
        "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14,
        "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29,
        "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
        "return": 36, "tab": 48, "space": 49, "delete": 51, "esc": 53, "left": 123, "right": 124, "down": 125, "up": 126,
        "pgdn": 121, "pgup": 116, "home": 115, "end": 119]

    /// «cmd+t», «ctrl+shift+tab», «esc». As letras e as setas não mudam com o teclado português; os símbolos sim, por
    /// isso voltar atrás é cmd+← e não cmd+[.
    func keys(_ combo: String) {
        var flags: CGEventFlags = []
        var key = ""
        for part in combo.lowercased().split(separator: "+") {
            switch part {
            case "cmd": flags.insert(.maskCommand)
            case "ctrl": flags.insert(.maskControl)
            case "shift": flags.insert(.maskShift)
            case "alt", "opt": flags.insert(.maskAlternate)
            default: key = String(part)
            }
        }
        guard let code = Self.codes[key] else { return }
        let src = CGEventSource(stateID: .hidSystemState)
        for down in [true, false] {
            let e = CGEvent(keyboardEventSource: src, virtualKey: CGKeyCode(code), keyDown: down)
            e?.flags = flags
            e?.post(tap: .cghidEventTap)
        }
    }

    /// Escreve onde está o cursor, letra a letra, à vista (até ~2 s, mesmo num texto comprido).
    func type(_ text: String) {
        let chars = Array(text)
        guard !chars.isEmpty else { return }
        let src = CGEventSource(stateID: .hidSystemState)
        let step = Swift.max(1, chars.count / 110)
        var i = 0
        let t = Timer(timeInterval: 0.018, repeats: true) { t in
            guard i < chars.count else { t.invalidate(); return }
            let piece = Array(String(chars[i..<Swift.min(i + step, chars.count)]).utf16)
            i += step
            for down in [true, false] {
                let e = CGEvent(keyboardEventSource: src, virtualKey: 0, keyDown: down)
                e?.keyboardSetUnicodeString(stringLength: piece.count, unicodeString: piece)
                e?.post(tap: .cghidEventTap)
            }
        }
        RunLoop.main.add(t, forMode: .common)
    }

    /// Pausa ou continua o vídeo: no YouTube é a tecla K; noutro sítio, a tecla ⏯ do Mac.
    func media() {
        if frontTitle().contains("YouTube") { keys("k"); return }
        for down in [true, false] {
            let data1 = (16 << 16) | ((down ? 0xa : 0xb) << 8)   // NX_KEYTYPE_PLAY
            NSEvent.otherEvent(with: .systemDefined, location: .zero, modifierFlags: NSEvent.ModifierFlags(rawValue: down ? 0xa00 : 0xb00),
                               timestamp: 0, windowNumber: 0, context: nil, subtype: 8, data1: data1, data2: -1)?
                .cgEvent?.post(tap: .cghidEventTap)
        }
    }

    func fullscreen() {
        if frontTitle().contains("YouTube") { keys("f") } else { keys("ctrl+cmd+f") }
    }

    // MARK: ver o ecrã pela acessibilidade (o que o leitor de ecrã vê)

    /// O título da janela da frente («(3) MrBeast - YouTube»): diz ao Hub onde ele está.
    func frontTitle() -> String {
        guard let app = NSWorkspace.shared.frontmostApplication,
              app.processIdentifier != NSRunningApplication.current.processIdentifier else { return "" }
        let el = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(el, 0.25)
        guard let w = ax(el, kAXFocusedWindowAttribute) else { return "" }
        return ax(w as! AXUIElement, kAXTitleAttribute) as? String ?? ""
    }

    private func ax(_ e: AXUIElement, _ attr: String) -> AnyObject? {
        var v: AnyObject?
        return AXUIElementCopyAttributeValue(e, attr as CFString, &v) == .success ? v : nil
    }

    private struct Node {
        let el: AXUIElement
        let role: String
        let frame: CGRect
        let url: String
        let text: String
    }

    /// Percorre a janela da frente (com limite de tempo); `keep` diz quais guardar. Ramos fora do ecrã ficam de fora.
    private func walk(budget: Double = 1.8, keep: (Node) -> Bool) -> (nodes: [Node], window: CGRect)? {
        guard let app = NSWorkspace.shared.frontmostApplication else { return nil }
        let root = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(root, 0.5)
        // o Chrome (e as apps Electron) só mostram o conteúdo das páginas a quem pede
        AXUIElementSetAttributeValue(root, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        AXUIElementSetAttributeValue(root, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
        guard let w = ax(root, kAXFocusedWindowAttribute) ?? (ax(root, kAXWindowsAttribute) as? [AXUIElement])?.first else { return nil }
        let win = w as! AXUIElement
        let view = frontWindow() ?? .infinite
        let attrs = [kAXRoleAttribute, kAXChildrenAttribute, kAXPositionAttribute, kAXSizeAttribute, "AXURL",
                     kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute] as CFArray
        var queue = [win], i = 0
        var out: [Node] = []
        let end = Date().addingTimeInterval(budget)
        while i < queue.count && i < 12000 && Date() < end {
            let el = queue[i]
            i += 1
            var raw: CFArray?
            guard AXUIElementCopyMultipleAttributeValues(el, attrs, AXCopyMultipleAttributeOptions(rawValue: 0), &raw) == .success,
                  let v = raw as? [AnyObject], v.count == 8 else { continue }
            let role = v[0] as? String ?? ""
            var frame = CGRect.null
            if let p = point(v[2]), let s = size(v[3]) { frame = CGRect(origin: p, size: s) }
            if !frame.isNull && frame.width > 0 && !frame.intersects(view) { continue }   // fora do ecrã: o ramo todo
            let url = (v[4] as? URL)?.absoluteString ?? (v[4] as? String) ?? ""
            let text = [v[5], v[6], v[7]].compactMap { $0 as? String }.first { !$0.isEmpty } ?? ""
            let node = Node(el: el, role: role, frame: frame, url: url, text: text)
            if keep(node) { out.append(node) }
            if role == "AXLink" && !url.isEmpty && (url.contains("watch?v=") || url.contains("/shorts/")) { continue }
            if let kids = v[1] as? [AXUIElement] { queue.append(contentsOf: kids) }
        }
        return (out, view)
    }

    private func point(_ v: AnyObject) -> CGPoint? {
        guard CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
        var p = CGPoint.zero
        return AXValueGetValue(v as! AXValue, .cgPoint, &p) ? p : nil
    }

    private func size(_ v: AnyObject) -> CGSize? {
        guard CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
        var s = CGSize.zero
        return AXValueGetValue(v as! AXValue, .cgSize, &s) ? s : nil
    }

    // MARK: clicar

    /// «Abre o segundo vídeo»: os vídeos à vista, de cima para baixo e da esquerda para a direita; o rato vai lá e
    /// clica. Se não há YouTube à frente, abre-o primeiro (`web`).
    func clickVideo(_ nth: Int, web: String, tries: Int = 4) {
        if !web.isEmpty && !frontTitle().contains("YouTube") {
            openURL(web)
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.2) { self.clickVideo(nth, web: "", tries: tries) }
            return
        }
        background {
            let found = self.walk { $0.role == "AXLink" && ($0.url.contains("watch?v=") || $0.url.contains("/shorts/")) }
            var seen = Set<String>()
            let view = found?.window ?? .infinite
            let videos = (found?.nodes ?? [])
                .filter { !$0.frame.isNull && $0.frame.width > 60 && $0.frame.height > 24 && view.contains(CGPoint(x: $0.frame.midX, y: $0.frame.midY)) }
                .sorted { a, b in abs(a.frame.minY - b.frame.minY) > 40 ? a.frame.minY < b.frame.minY : a.frame.minX < b.frame.minX }
                .filter { seen.insert(String($0.url.split(separator: "&").first ?? "")).inserted }
            DispatchQueue.main.async {
                guard !videos.isEmpty else {
                    // a página ainda está a carregar: tenta outra vez
                    if tries > 1 { DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { self.clickVideo(nth, web: "", tries: tries - 1) } }
                    else { self.say("Não vejo vídeos no ecrã.") }
                    return
                }
                let v = videos[nth < 0 ? videos.count - 1 : Swift.min(nth, videos.count - 1)]
                let target = CGPoint(x: v.frame.midX, y: v.frame.midY)
                self.moveCursor(to: target) { self.click(at: target) }
            }
        }
    }

    static let clickable: Set<String> = ["AXButton", "AXLink", "AXMenuItem", "AXMenuBarItem", "AXCheckBox", "AXRadioButton",
                                         "AXPopUpButton", "AXMenuButton", "AXTab", "AXCell", "AXTextField", "AXSearchField",
                                         "AXComboBox", "AXImage", "AXStaticText", "AXDisclosureTriangle"]

    /// «Clica em Subscrever»: o botão ou link com esse texto à vista; o rato vai lá e clica.
    func clickText(_ want: String) {
        let k = jfold(want)
        guard !k.isEmpty else { return }
        background {
            let found = self.walk { n in Self.clickable.contains(n.role) && !n.text.isEmpty && jfold(n.text).contains(k) }
            let view = found?.window ?? .infinite
            func score(_ n: Node) -> Int {
                let t = jfold(n.text)
                let match = t == k ? 30 : t.hasPrefix(k) ? 20 : 10
                return match + (["AXButton", "AXLink", "AXMenuItem"].contains(n.role) ? 5 : n.role == "AXStaticText" ? 0 : 3)
            }
            let best = (found?.nodes ?? [])
                .filter { !$0.frame.isNull && $0.frame.width > 2 && view.contains(CGPoint(x: $0.frame.midX, y: $0.frame.midY)) }
                .max { a, b in score(a) != score(b) ? score(a) < score(b) : a.frame.minY > b.frame.minY }
            DispatchQueue.main.async {
                guard let best else { self.say("Não encontrei «\(want)» no ecrã."); return }
                let target = CGPoint(x: best.frame.midX, y: best.frame.midY)
                self.moveCursor(to: target) { self.click(at: target) }
            }
        }
    }
}
