// farol_panel.swift: o painel que desce do entalhe (19 dez, Marco, o reel do Kobi: «a mini dashboard que aparece quando
// clicas na parte de cima do Mac... funcional, com a cor do nosso widget»).
// Clicar no entalhe (ou no botão de grelha quando ele abre, ou agenteamg://painel) faz descer, colado ao topo do ecrã, a
// página frontend/hub/farol-painel.html do Hub: início, conversa, WhatsApp, memória, tarefas, lembretes, hábitos, timers,
// copiados, rotinas, o Mac e as definições. Fecha com Esc, com o ✕ ou ao clicar fora. A página fica carregada entre
// aberturas (abre logo) e não faz nada enquanto está escondida.
import Cocoa
import WebKit

final class FarolPanelWindow: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}

final class FarolDash: NSObject, WKScriptMessageHandler, NSWindowDelegate {
    static let shared = FarolDash()
    static let size = NSSize(width: 840, height: 560)

    private var win: FarolPanelWindow?
    private var web: WKWebView?
    private var loaded = false
    private var outside: Any?
    private var before: NSRunningApplication?   // a app que estava à frente: volta a ela ao fechar
    var isOpen: Bool { win?.isVisible == true && (win?.alphaValue ?? 0) > 0 }

    func toggle(_ page: String = "") { isOpen ? hide() : show(page) }

    private func screen() -> NSScreen {
        NSScreen.screens.first { $0.frame.origin == .zero } ?? NSScreen.main ?? NSScreen.screens[0]
    }

    func show(_ page: String = "") {
        let farol = Farol.shared
        if win == nil {
            let w = FarolPanelWindow(contentRect: NSRect(origin: .zero, size: Self.size),
                                     styleMask: [.borderless, .nonactivatingPanel, .fullSizeContentView], backing: .buffered, defer: false)
            w.level = NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue + 2)   // por cima do entalhe e da pílula
            w.backgroundColor = .clear
            w.isOpaque = false
            w.hasShadow = true
            w.isReleasedWhenClosed = false
            w.hidesOnDeactivate = false
            w.isMovable = false
            w.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
            w.delegate = self
            let conf = WKWebViewConfiguration()
            conf.userContentController.add(self, name: "amg")
            let v = WKWebView(frame: NSRect(origin: .zero, size: Self.size), configuration: conf)
            v.autoresizingMask = [.width, .height]
            v.setValue(false, forKey: "drawsBackground")
            w.contentView = v
            web = v
            win = w
        }
        guard let win, let web else { return }
        let f = screen().frame
        let target = NSRect(x: f.midX - Self.size.width / 2, y: f.maxY - Self.size.height, width: Self.size.width, height: Self.size.height)
        if !loaded || web.url == nil {
            loaded = true
            if let t = farol.token {   // entra logo, sem /api/auth/auto
                web.configuration.userContentController.removeAllUserScripts()
                web.configuration.userContentController.addUserScript(WKUserScript(
                    source: "window.AMG_TOKEN = \(String(reflecting: t)); sessionStorage.setItem('fp-page', \(String(reflecting: page.isEmpty ? "inicio" : page)));",
                    injectionTime: .atDocumentStart, forMainFrameOnly: true))
            }
            if let u = URL(string: farol.base() + "hub/farol-painel.html") {
                web.load(URLRequest(url: u, cachePolicy: .reloadIgnoringLocalCacheData))
            }
        } else {
            web.evaluateJavaScript("window.farolPanel && farolPanel.show(\(String(reflecting: page)))")
        }
        // desce do topo: começa encolhido contra o entalhe e abre para baixo
        win.setFrame(NSRect(x: target.minX + 40, y: f.maxY - 60, width: target.width - 80, height: 60), display: false)
        win.alphaValue = 0
        if let front = NSWorkspace.shared.frontmostApplication, front != NSRunningApplication.current { before = front }
        win.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        NSAnimationContext.runAnimationGroup { c in
            c.duration = 0.28
            c.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.8, 0.2, 1)
            win.animator().setFrame(target, display: true)
            win.animator().alphaValue = 1
        }
        if outside == nil {   // clicar fora fecha
            outside = NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self] _ in
                guard let self, self.isOpen, let w = self.win else { return }
                if !w.frame.contains(NSEvent.mouseLocation) { self.hide() }
            }
        }
        if Date().timeIntervalSince(farol.waSyncedAt) > 90 { farol.syncContacts() }   // o WhatsApp fresco (cópia, sem mexer nele)
        flog("painel: aberto \(page)")
    }

    func hide(back: Bool = true) {
        guard let win, win.isVisible else { return }
        if back, let b = before { b.activate(options: []) }
        before = nil
        if let o = outside { NSEvent.removeMonitor(o); outside = nil }
        let f = win.frame
        NSAnimationContext.runAnimationGroup({ c in
            c.duration = 0.18
            win.animator().alphaValue = 0
            win.animator().setFrame(NSRect(x: f.minX + 30, y: f.maxY - f.height + 24, width: f.width - 60, height: f.height - 24), display: true)
        }) { win.orderOut(nil) }
        flog("painel: fechado")
    }

    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        if let s = message.body as? String {
            switch s {
            case "close": hide()
            case "hud": hide(back: false); FarolHUD.shared.show()
            case "talk": hide(); if !Farol.shared.isOpen { Farol.shared.toggle() }
            default: break
            }
            return
        }
        guard let d = message.body as? [String: Any] else { return }
        if let t = d["copy"] as? String { FarolNotch.shared.copyBack(t) }
        if let p = d["hub"] as? String { hide(back: false); (NSApp.delegate as? AppDelegate)?.openHub(p) }
        if let p = d["reveal"] as? String { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: p)]) }
        if let u = d["url"] as? String, let url = URL(string: u), ["http", "https"].contains(url.scheme ?? "") {
            hide(back: false); NSWorkspace.shared.open(url)
        }
        if let t = d["tel"] as? String {   // «Ligar» num negócio: o Mac liga pelo iPhone (FaceTime), como o tel: de sempre
            var digits = t.filter { $0.isNumber || $0 == "+" }
            if digits.count == 9 { digits = "+351" + digits }
            if let url = URL(string: "tel:" + digits) { hide(back: false); NSWorkspace.shared.open(url) }
        }
    }
}
