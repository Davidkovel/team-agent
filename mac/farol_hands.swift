import Cocoa
import Carbon
import ApplicationServices

// As mãos do Farol (15 Dez). O David mandou o vídeo de um assistente que mexe no PC ao vivo: «pausa o jogo», «abre o
// Chrome», «vai ao YouTube», «desce um bocado… mais… continua até eu dizer para parar», «abre este vídeo». E disse:
// «quando lhe digo para abrir alguma coisa ele diz que tem um erro… eu não quero nenhum delay… se eu te mandar fazer
// alguma tarefa eu quero vê-la tu a fazeres». Aqui está o que o Mac faz no ecrã, à vista: o rato vai até ao sítio, a
// página desce devagar, o vídeo abre. O Hub (backend/app/farol.py, «the hands») percebe estas ordens sem IA num
// milissegundo; este ficheiro só as faz. Nada aqui diz «erro»: o que não se encontra procura-se de outra maneira.
//
// Rato e teclado precisam da Acessibilidade (Definições › Privacidade e segurança › Acessibilidade › Agente AMG).

/// «Definições do Sistema» → «definicoesdosistema»: para comparar nomes ditos com nomes de apps e botões.
func jfold(_ s: String) -> String {
    s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "pt_PT"))
        .lowercased().filter { $0.isLetter || $0.isNumber }
}

final class FarolHands {
    static let shared = FarolHands()

    /// O que as mãos têm para contar na pílula («Não encontrei «Subscrever» no ecrã»).
    var say: (String) -> Void = { _ in }
    /// O que um clique conseguiu mesmo, visto no ecrã depois (16 Dez, David: «há muitas tarefas que ele diz que fez mas
    /// não faz»): ok → «✓» na pílula; falhou → o Farol di-lo em voz alta. Os dois ficam na conversa do Hub.
    var report: (Bool, String) -> Void = { _, _ in }

    /// Marca nos eventos do rato que são das mãos: a tarefa de vários passos só pára quando o rato mexe sem ela (ele).
    static let mark: Int64 = 0x4A4152
    /// O ritmo das mãos («mais devagar», «mais rápido»; Skydive tem o mesmo): multiplica o tempo do rato e as esperas.
    static var pace: Double {
        switch UserDefaults.standard.string(forKey: "farolPace") ?? "" {
        case "slow": return 2.6
        case "fast": return 0.4
        default: return 1
        }
    }
    /// Onde as mãos deixaram o rato (para saber se foi ele que mexeu).
    var lastPos = CGPoint.zero
    /// Sobe com `stop()`: um rato a meio do caminho pára e não carrega.
    private var moveRun = 0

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
            flog("abrir \(name): \(err.localizedDescription)")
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
        let frames = Swift.max(1, Int(seconds * Self.pace * 60))
        var i = 0
        let run = moveRun
        let t = Timer(timeInterval: 1.0 / 60, repeats: true) { [weak self] t in
            guard let self, run == self.moveRun else { t.invalidate(); return }   // Esc ou ele mexeu no rato
            i += 1
            let k = Double(i) / Double(frames)
            let e = k < 0.5 ? 4 * k * k * k : 1 - pow(-2 * k + 2, 3) / 2
            let q = CGPoint(x: from.x + (p.x - from.x) * e, y: from.y + (p.y - from.y) * e)
            self.lastPos = q
            let ev = CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: q, mouseButton: .left)
            ev?.setIntegerValueField(.eventSourceUserData, value: Self.mark)
            ev?.post(tap: .cghidEventTap)
            if i >= frames { t.invalidate(); then?() }
        }
        RunLoop.main.add(t, forMode: .common)
    }

    func click(at p: CGPoint) {
        lastPos = p
        let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left)
        down?.setIntegerValueField(.mouseEventClickState, value: 1)
        down?.setIntegerValueField(.eventSourceUserData, value: Self.mark)
        down?.post(tap: .cghidEventTap)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) {
            let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left)
            up?.setIntegerValueField(.mouseEventClickState, value: 1)
            up?.setIntegerValueField(.eventSourceUserData, value: Self.mark)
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
        endScroll()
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

    /// Pára tudo das mãos: o scroll e um rato a meio do caminho.
    func stop() {
        moveRun += 1
        endScroll()
    }

    private func endScroll() {
        scrollTimer?.invalidate()
        scrollTimer = nil
        keepMode = false
        residue = 0
    }

    private func tick(_ step: @escaping () -> Bool) {
        let t = Timer(timeInterval: 1.0 / 60, repeats: true) { [weak self] _ in
            if !step() { self?.endScroll() }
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
        return w.allSatisfy { stopWords.contains($0) || ["o", "a", "isso", "isto", "ai", "aí", "farol", "de", "com", "descer", "subir", "scroll", "rolar"].contains($0) }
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
            e?.setIntegerValueField(.eventSourceUserData, value: Self.mark)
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
                e?.setIntegerValueField(.eventSourceUserData, value: FarolHands.mark)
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


    // MARK: o ecrã para o cérebro (16 Dez)
    // David: «estava a dizer para ele entrar na chamada no Discord e ele disse que já tinha feito mas não entrou… tive
    // literalmente de dizer a frase "clica no botão, entrar na chamada"». Antes de cada pedido o Mac diz ao Hub o que se
    // pode clicar na janela da frente («[3] botão: Entrar na chamada de voz»); o cérebro escolhe pelo sentido e o clique
    // vai a esse elemento. Depois vê-se se o ecrã mudou, e o Farol conta a verdade.

    struct Seen {
        let el: AXUIElement
        let role: String
        var kind: String
        let frame: CGRect
        var text: String
    }

    /// A última leitura do ecrã, pela ordem em que foi mandada ao Hub (o [N] do cérebro é o índice aqui).
    private(set) var seen: [Seen] = []
    private var seenAt = Date.distantPast
    private var seenKey = ""
    private var waiting: [([[String: Any]]) -> Void]?

    static let kinds: [String: String] = [
        "AXButton": "botão", "AXMenuButton": "botão", "AXLink": "link", "AXMenuItem": "menu", "AXCheckBox": "caixa",
        "AXRadioButton": "opção", "AXPopUpButton": "lista", "AXComboBox": "campo", "AXTextField": "campo",
        "AXTextArea": "campo", "AXDisclosureTriangle": "seta", "AXRow": "linha", "AXHeading": "título", "AXTab": "separador"]

    /// O que se pode clicar agora, para o Hub: [{"i": 0, "r": "botão", "t": "Entrar na chamada"}, …]. Uma leitura da mesma
    /// janela com menos de 8 s serve (começa quando ele começa a falar); senão lê de novo (até ~1 s). Sem a
    /// Acessibilidade, nada (o cérebro sabe que não vê o ecrã).
    func screen(fresh: Double = 8, _ done: @escaping ([[String: Any]]) -> Void) {
        guard AXIsProcessTrusted() else { done([]); return }
        let key = frontKey()
        if key == seenKey && Date().timeIntervalSince(seenAt) < fresh { done(list()); return }
        if waiting != nil { waiting?.append(done); return }
        waiting = [done]
        background {
            let found = self.scan()
            DispatchQueue.main.async {
                self.seen = found
                self.seenAt = Date()
                self.seenKey = key
                let out = self.list(), all = self.waiting ?? []
                self.waiting = nil
                flog("ecrã: \(found.count) elementos")
                all.forEach { $0(out) }
            }
        }
    }

    private func frontKey() -> String {
        "\(NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0)|\(frontTitle())"
    }

    private func list() -> [[String: Any]] {
        seen.enumerated().map { ["i": $0.offset, "r": $0.element.kind, "t": $0.element.text] }
    }

    /// Lê a janela da frente como um leitor de ecrã: botões, links, campos, vídeos… só os que se veem, de cima para baixo
    /// e da esquerda para a direita. Um botão sem nome (só um ícone) fica com o texto que tem dentro.
    private func scan(budget: Double = 1.1, max: Int = 160) -> [Seen] {
        guard let app = NSWorkspace.shared.frontmostApplication,
              app.processIdentifier != NSRunningApplication.current.processIdentifier else { return [] }
        let root = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(root, 0.4)
        AXUIElementSetAttributeValue(root, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        AXUIElementSetAttributeValue(root, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
        guard let w = ax(root, kAXFocusedWindowAttribute) ?? (ax(root, kAXWindowsAttribute) as? [AXUIElement])?.first else { return [] }
        let view = frontWindow() ?? .infinite
        let attrs = [kAXRoleAttribute, kAXChildrenAttribute, kAXPositionAttribute, kAXSizeAttribute, "AXURL",
                     kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute, kAXHelpAttribute] as CFArray
        var queue: [(el: AXUIElement, owner: Int)] = [(w as! AXUIElement, -1)]
        var i = 0
        var out: [Seen] = []
        let end = Date().addingTimeInterval(budget)
        while i < queue.count && i < 15000 && Date() < end {
            let (el, owner) = queue[i]
            i += 1
            var raw: CFArray?
            guard AXUIElementCopyMultipleAttributeValues(el, attrs, AXCopyMultipleAttributeOptions(rawValue: 0), &raw) == .success,
                  let v = raw as? [AnyObject], v.count == 9 else { continue }
            let role = v[0] as? String ?? ""
            var frame = CGRect.null
            if let p = point(v[2]), let z = size(v[3]) { frame = CGRect(origin: p, size: z) }
            if !frame.isNull && frame.width > 0 && !frame.intersects(view) { continue }   // fora do ecrã: o ramo todo
            let url = (v[4] as? URL)?.absoluteString ?? (v[4] as? String) ?? ""
            let text = [v[5], v[6], v[7], v[8]].compactMap { $0 as? String }
                .map { $0.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ") }.first { !$0.isEmpty } ?? ""
            var mine = owner
            if var kind = Self.kinds[role], !frame.isNull, frame.width > 2, frame.height > 2,
               view.contains(CGPoint(x: frame.midX, y: frame.midY)) {
                if role == "AXLink" && (url.contains("watch?v=") || url.contains("/shorts/")) { kind = "vídeo" }
                if role == "AXCheckBox", let on = v[7] as? NSNumber { kind = on.intValue == 1 ? "caixa (sim)" : "caixa (não)" }
                if role == "AXRadioButton", let on = v[7] as? NSNumber, on.intValue == 1 { kind = "opção (escolhida)" }
                out.append(Seen(el: el, role: role, kind: kind, frame: frame, text: String(text.prefix(80))))
                mine = text.isEmpty ? out.count - 1 : -1
            } else if owner >= 0, out[owner].text.isEmpty, !text.isEmpty, ["AXStaticText", "AXImage", "AXHeading"].contains(role) {
                out[owner].text = String(text.prefix(80))
            }
            if let kids = v[1] as? [AXUIElement] { queue.append(contentsOf: kids.map { ($0, mine) }) }
        }
        // de cima para baixo (linhas de 14 px), da esquerda para a direita; sem repetidos (o link e o botão por cima dele)
        var keep: [Seen] = []
        for s in out.filter({ !$0.text.isEmpty }).sorted(by: { a, b in
            let ra = Int(a.frame.minY / 14), rb = Int(b.frame.minY / 14)
            return ra != rb ? ra < rb : a.frame.minX < b.frame.minX
        }) {
            let k = jfold(s.text)
            if keep.contains(where: { jfold($0.text) == k && abs($0.frame.midX - s.frame.midX) < 30 && abs($0.frame.midY - s.frame.midY) < 30 }) { continue }
            keep.append(s)
            if keep.count >= max { break }
        }
        return keep
    }

    /// Clica no elemento [i] que o cérebro escolheu. Se a lista mudou entretanto, procura-o pelo texto nela; se a página
    /// mexeu e ele já não está à vista, procura pelo texto no ecrã.
    func clickElement(_ i: Int, text: String) {
        let k = jfold(text)
        let n = i >= 0 && i < seen.count && (k.isEmpty || jfold(seen[i].text) == k) ? i : seen.firstIndex { jfold($0.text) == k }
        guard let n else { clickText(text); return }
        let s = seen[n]
        background {
            let view = self.frontWindow() ?? .infinite
            guard let f = self.frameOf(s.el), f.width > 1, view.contains(CGPoint(x: f.midX, y: f.midY)) else {
                DispatchQueue.main.async { self.clickText(text) }
                return
            }
            let before = self.state(s.el)
            DispatchQueue.main.async { self.press(s.el, role: s.role, at: CGPoint(x: f.midX, y: f.midY), label: s.text, before: before) }
        }
    }

    private func frameOf(_ el: AXUIElement) -> CGRect? {
        guard let p = ax(el, kAXPositionAttribute).flatMap({ point($0) }), let z = ax(el, kAXSizeAttribute).flatMap({ size($0) }) else { return nil }
        return CGRect(origin: p, size: z)
    }

    /// O que se vê do elemento e da janela: se mudou depois do clique, o clique fez alguma coisa.
    private func state(_ el: AXUIElement) -> String {
        let me = [kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute, kAXFocusedAttribute, kAXSelectedAttribute]
            .map { ax(el, $0).map { "\($0)" } ?? "-" }.joined(separator: "|")
        let around = scan(budget: 0.9, max: 400).map { $0.kind + ":" + $0.text }.joined(separator: "|")
        return frontTitle() + "#" + (frameOf(el).map { "\($0)" } ?? "gone") + "#" + me + "#" + around
    }

    /// O rato vai lá à vista e carrega. Botões e caixas pela acessibilidade (AXPress: certeiro mesmo com a pílula por
    /// cima); links e o resto com um clique do rato. Se o AXPress não mudou nada, ainda tenta o clique do rato.
    private func press(_ el: AXUIElement, role: String, at p: CGPoint, label: String, before: String) {
        if let f = frameOf(el) { FarolRing.shared.show(f, note: label.count > 40 ? String(label.prefix(38)) + "…" : label, seconds: 1.6 * Self.pace) }
        moveCursor(to: p) {
            let semantic = ["AXButton", "AXMenuButton", "AXCheckBox", "AXRadioButton", "AXMenuItem", "AXPopUpButton", "AXDisclosureTriangle"].contains(role)
            let pressed = semantic && AXUIElementPerformAction(el, kAXPressAction as CFString) == .success
            if !pressed { self.click(at: p) }
            self.seenAt = .distantPast
            self.check(label: label, video: false, retry: pressed ? { self.click(at: p) } : nil) { self.state(el) != before }
        }
    }

    /// 1,2 s depois: mudou alguma coisa? Conta a verdade. `changed` corre fora do fio principal (lê o ecrã).
    private func check(label: String, video: Bool, retry: (() -> Void)? = nil, changed: @escaping () -> Bool) {
        DispatchQueue.main.asyncAfter(deadline: .now() + (video ? 1.6 : 1.2)) {
            background {
                let ok = changed()
                DispatchQueue.main.async {
                    if ok {
                        self.report(true, video ? "▶ \(label)" : "Cliquei em «\(label)».")
                    } else if let retry {
                        retry()
                        self.check(label: label, video: video, changed: changed)
                    } else {
                        self.report(false, video ? "Cliquei no vídeo, mas a página não mudou." : "Cliquei em «\(label)», mas não vi nada mudar no ecrã.")
                    }
                }
            }
        }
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
            let before = self.frontTitle()
            DispatchQueue.main.async {
                guard !videos.isEmpty else {
                    // a página ainda está a carregar: tenta outra vez
                    if tries > 1 { DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { self.clickVideo(nth, web: "", tries: tries - 1) } }
                    else { self.report(false, "Não vejo vídeos no ecrã.") }
                    return
                }
                let k = nth < 0 ? videos.count - 1 : Swift.min(nth, videos.count - 1)
                let v = videos[k]
                let name = videos.first { $0.url == v.url && !$0.text.isEmpty }?.text ?? v.text
                let target = CGPoint(x: v.frame.midX, y: v.frame.midY)
                self.moveCursor(to: target) {
                    self.click(at: target)
                    self.seenAt = .distantPast
                    // o vídeo abriu se a janela mudou de título («MrBeast… - YouTube»)
                    self.check(label: name.isEmpty ? "o \(k + 1).º vídeo" : String(name.prefix(60)), video: true) { self.frontTitle() != before }
                }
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
            guard let best else { DispatchQueue.main.async { self.report(false, "Não encontrei «\(want)» no ecrã.") }; return }
            let before = self.state(best.el)
            DispatchQueue.main.async {
                self.press(best.el, role: best.role, at: CGPoint(x: best.frame.midX, y: best.frame.midY), label: best.text, before: before)
            }
        }
    }

    // MARK: chamadas e anúncios (15 Dez)
    // David: «liga ao Marco pelo FaceTime». O macOS pergunta «Ligar?» num aviso antes de cada chamada FaceTime ou pelo
    // iPhone, e o WhatsApp tem o botão da chamada no topo da conversa. O aviso é do Centro de Notificações (não da janela
    // da frente), por isso aqui procura-se nas janelas das apps indicadas, também nas ações dos avisos («Name:Ligar»).

    /// O primeiro destes nomes que aparece (a ordem é a preferência): um botão, ou uma ação de um aviso.
    private func findPress(apps: [String], labels: [String], budget: Double) -> (el: AXUIElement, action: String, label: String, rank: Int)? {
        let want = labels.map(jfold)
        func rank(_ text: String) -> Int? {
            let t = jfold(text)
            guard !t.isEmpty else { return nil }
            if let i = want.firstIndex(of: t) { return i * 2 }
            // nomes compridos também dentro de outro («Iniciar chamada de voz»); os curtos («ligar») só iguais
            if let i = want.firstIndex(where: { $0.count >= 8 && t.contains($0) && t.count <= $0.count + 14 }) { return i * 2 + 1 }
            return nil
        }
        var best: (el: AXUIElement, action: String, label: String, rank: Int)?
        let end = Date().addingTimeInterval(budget)
        for id in apps {
            for app in NSRunningApplication.runningApplications(withBundleIdentifier: id) {
                let root = AXUIElementCreateApplication(app.processIdentifier)
                AXUIElementSetMessagingTimeout(root, 0.4)
                var queue = (ax(root, kAXWindowsAttribute) as? [AXUIElement]) ?? []
                var i = 0
                while i < queue.count && i < 5000 && Date() < end {
                    let el = queue[i]
                    i += 1
                    var names: CFArray?
                    if AXUIElementCopyActionNames(el, &names) == .success, let list = names as? [String] {
                        for n in list where n.hasPrefix("Name:") {
                            let shown = String(n.dropFirst(5).split(separator: "\n").first ?? "")
                            if let r = rank(shown), r < (best?.rank ?? .max) { best = (el, n, shown, r) }
                        }
                    }
                    let role = ax(el, kAXRoleAttribute) as? String ?? ""
                    if ["AXButton", "AXMenuItem", "AXMenuButton", "AXPopUpButton", "AXRadioButton"].contains(role) {
                        for attr in [kAXTitleAttribute, kAXDescriptionAttribute, kAXHelpAttribute] {
                            if let text = ax(el, attr) as? String, let r = rank(text), r < (best?.rank ?? .max) {
                                best = (el, kAXPressAction, text, r)
                            }
                        }
                    }
                    if let kids = ax(el, kAXChildrenAttribute) as? [AXUIElement] { queue.append(contentsOf: kids) }
                }
            }
        }
        return best
    }

    /// Espera (até `timeout` s) por um destes botões nas janelas destas apps e carrega nele. `done`: nomes que querem
    /// dizer que já está feito (a chamada já começou: «Terminar»), sem carregar em nada. Responde no fio principal com
    /// (conseguiu, o nome do botão, já estava feito).
    func pressWhenSeen(apps: [String], labels: [String], done: [String] = [], timeout: Double, after: Double = 0.6,
                       _ then: @escaping (Bool, String, Bool) -> Void) {
        guard AXIsProcessTrusted() else { then(false, "", false); return }
        let end = Date().addingTimeInterval(after + timeout)
        func look() {
            background {
                if let f = self.findPress(apps: apps, labels: done + labels, budget: 0.9) {
                    if f.rank / 2 < done.count { DispatchQueue.main.async { then(true, f.label, true) }; return }
                    var ok = AXUIElementPerformAction(f.el, f.action as CFString) == .success
                    let frame = self.frameOf(f.el)
                    DispatchQueue.main.async {
                        if !ok, let r = frame, r.width > 0 { self.click(at: CGPoint(x: r.midX, y: r.midY)); ok = true }
                        then(ok, f.label, false)
                    }
                    return
                }
                DispatchQueue.main.async {
                    if Date() < end { DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { look() } } else { then(false, "", false) }
                }
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + after) { look() }
    }

    /// «Salta o anúncio»: espera até ~10 s pelo «Ignorar» do YouTube (aparece 5 s depois de o anúncio começar), carrega
    /// nele e confirma que desapareceu.
    func skipAd(tries: Int = 20) {
        let names: Set<String> = ["ignorar", "ignoraranuncio", "ignoraranuncios", "skip", "skipad", "skipads", "saltar",
                                  "saltaranuncio", "pular", "pularanuncio", "pularanuncios", "omitir", "omitiranuncio"]
        func find() -> Node? {
            let found = walk(budget: 1.0) { n in Self.clickable.contains(n.role) && names.contains(jfold(n.text)) }
            let view = found?.window ?? .infinite
            return (found?.nodes ?? []).first { !$0.frame.isNull && $0.frame.width > 2 && view.contains(CGPoint(x: $0.frame.midX, y: $0.frame.midY)) }
        }
        guard AXIsProcessTrusted() else {
            report(false, "Para eu saltar anúncios, liga o Agente AMG em Acessibilidade."); return
        }
        background {
            let hit = find()
            DispatchQueue.main.async {
                guard let hit else {
                    if tries > 1 { DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.skipAd(tries: tries - 1) } }
                    else { self.report(false, "Não apareceu o botão «Ignorar». Ou não há anúncio, ou este não deixa saltar.") }
                    return
                }
                let p = CGPoint(x: hit.frame.midX, y: hit.frame.midY)
                self.moveCursor(to: p) {
                    if !(hit.role == "AXButton" && AXUIElementPerformAction(hit.el, kAXPressAction as CFString) == .success) { self.click(at: p) }
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
                        background {
                            let still = find() != nil
                            DispatchQueue.main.async {
                                if still { self.click(at: p) }
                                self.report(true, "⏭ Anúncio saltado.")
                            }
                        }
                    }
                }
            }
        }
    }
}
