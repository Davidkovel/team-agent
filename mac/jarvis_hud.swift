// jarvis_hud.swift: o Modo Jarvis (18 Dez, Marco: «o Kobi e o OpenJarvis têm o orbe em ecrã inteiro... faz muito melhor,
// empresarial»). Uma janela do tamanho do ecrã com a página frontend/hub/jarvis-hud.html do Hub: o orbe que reage à voz,
// a empresa ao vivo (agentes, tarefas, aprovações), a agenda, os mercados, as notícias e este Mac.
// Abre com «Jarvis, modo Jarvis», «bom dia» (o briefing), o menu da barra ou agenteamg://hud. Fecha com Esc ou «fecha o
// modo Jarvis». A pílula continua por cima (nível statusBar + 1), por isso a conversa não muda.
import Cocoa
import Combine
import WebKit

final class JarvisHUDWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

final class JarvisHUD: NSObject, WKScriptMessageHandler {
    static let shared = JarvisHUD()

    private var win: JarvisHUDWindow?
    private var web: WKWebView?
    private var feed: Timer?
    private var keys: Any?
    private var lastState = ""
    private var lastHeard = ""
    private var lastSay = ""
    var isOpen: Bool { win?.isVisible == true }

    func toggle() { isOpen ? hide() : show() }

    func show() {
        guard let screen = NSScreen.main ?? NSScreen.screens.first else { return }
        let jarvis = Jarvis.shared
        if win == nil {
            let w = JarvisHUDWindow(contentRect: screen.frame, styleMask: [.borderless], backing: .buffered, defer: false)
            w.level = .statusBar   // a pílula do Jarvis fica por cima (statusBar + 1)
            w.backgroundColor = .black
            w.isOpaque = true
            w.hasShadow = false
            w.isReleasedWhenClosed = false
            w.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
            let conf = WKWebViewConfiguration()
            conf.userContentController.add(self, name: "amg")
            if let t = jarvis.token {
                let js = "window.AMG_TOKEN = \(String(reflecting: t));"
                conf.userContentController.addUserScript(WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: true))
            }
            conf.mediaTypesRequiringUserActionForPlayback = []
            let v = WKWebView(frame: NSRect(origin: .zero, size: screen.frame.size), configuration: conf)
            v.autoresizingMask = [.width, .height]
            v.setValue(false, forKey: "drawsBackground")
            w.contentView = v
            web = v
            win = w
        }
        guard let win, let web else { return }
        win.setFrame(screen.frame, display: false)
        if let u = URL(string: jarvis.base() + "hub/jarvis-hud.html") {
            if web.url == nil { web.load(URLRequest(url: u)) } else { web.evaluateJavaScript("jarvis.refresh()") }
        }
        win.alphaValue = 0
        win.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        NSAnimationContext.runAnimationGroup { $0.duration = 0.35; win.animator().alphaValue = 1 }
        lastState = ""; lastHeard = ""; lastSay = ""
        feed?.invalidate()
        feed = Timer.scheduledTimer(withTimeInterval: 1.0 / 30, repeats: true) { [weak self] _ in self?.push() }
        if keys == nil {
            keys = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] e in
                if e.keyCode == 53, self?.isOpen == true { self?.hide(); return nil }   // Esc
                return e
            }
        }
        jlog("hud: aberto")
    }

    func hide() {
        feed?.invalidate(); feed = nil
        guard let win, win.isVisible else { return }
        NSAnimationContext.runAnimationGroup({ $0.duration = 0.25; win.animator().alphaValue = 0 }) { win.orderOut(nil) }
        jlog("hud: fechado")
    }

    /// O que o Jarvis está a fazer, 30 vezes por segundo: o nível da voz sempre, o resto só quando muda.
    private func push() {
        guard let web, isOpen else { return }
        let m = Jarvis.shared.m
        let open = m.light.visible
        let state: String
        if !open { state = "idle" }
        else if m.light.speaking { state = "speaking" }
        else {
            switch m.phase {
            case .listening: state = "listening"
            case .thinking: state = "thinking"
            case .answer: state = "speaking"
            }
        }
        var js = open ? "jarvis.level(\(String(format: "%.3f", Double(m.light.energy))));" : ""
        if state != lastState { lastState = state; js += "jarvis.state(\(String(reflecting: state)));" }
        let heard = open ? m.heard : ""
        if heard != lastHeard { lastHeard = heard; js += "jarvis.heard(\(String(reflecting: heard)));" }
        let say = open ? m.say : ""
        if say != lastSay { lastSay = say; js += "jarvis.say(\(String(reflecting: say)));" }
        if !js.isEmpty { web.evaluateJavaScript(js) }
    }

    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        if (message.body as? String) == "close" { hide() }
    }
}
