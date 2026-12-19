import Cocoa
import SwiftUI

// O entalho do Farol (18 dez, Marco: «baseia-te bastante no Kobi... estupidamente funcional»).
// Uma pílula preta sempre no topo do ecrã, ao centro: o orbe pequeno e o que está a tocar. Passa-se o rato e abre:
// as horas, a música com capa e botões, e o microfone que abre a chamada. Some quando a cápsula da chamada está aberta
// e quando uma app está em ecrã inteiro (jogos, vídeos). Leve: a música lê-se de 3 em 3 s, só com o Spotify/Música abertos.

final class FNotchModel: ObservableObject {
    @Published var open = false
    @Published var title = ""
    @Published var artist = ""
    @Published var art: NSImage?
    @Published var playing = false
    @Published var app = ""
    @Published var hit = CGRect.zero
    var notchWidth: CGFloat = 0   // a largura do entalhe do MacBook (0 sem entalhe)
    var notchHeight: CGFloat = 30
}

struct FNotchButton: View {
    var symbol: String
    var size: CGFloat = 13
    var action: () -> Void
    var body: some View {
        Button(action: action) {
            Image(systemName: symbol).font(.system(size: size, weight: .semibold))
                .foregroundColor(.white.opacity(0.88))
                .frame(width: 30, height: 30)
                .contentShape(Circle())
        }
        .buttonStyle(FPress())
    }
}

struct FNotchView: View {
    @ObservedObject var n: FNotchModel
    @ObservedObject var light: FLight

    var closedWidth: CGFloat { n.notchWidth > 0 ? n.notchWidth + 96 : (n.playing ? 250 : 150) }

    var body: some View {
        VStack(spacing: 0) {
            Group { if n.open { opened } else { closed } }
                .background(
                    NotchShape(radius: n.open ? 22 : 12)
                        .fill(Color.black)
                        .overlay(NotchShape(radius: n.open ? 22 : 12).stroke(Color.white.opacity(n.open ? 0.12 : 0.06), lineWidth: 0.8))
                )
                .background(GeometryReader { g in Color.clear.preference(key: FHitKey.self, value: g.frame(in: .global)) })
                .shadow(color: .black.opacity(n.open ? 0.45 : 0), radius: 16, y: 8)
            Spacer(minLength: 0)
        }
        .frame(width: FarolNotch.size.width, height: FarolNotch.size.height, alignment: .top)
        .animation(.spring(response: 0.32, dampingFraction: 0.84), value: n.open)
        .animation(.easeOut(duration: 0.2), value: n.playing)
        .onPreferenceChange(FHitKey.self) { n.hit = $0 }
    }

    // fechado: o orbe à esquerda e a música à direita (com entalhe, o meio fica atrás dele)
    var closed: some View {
        HStack(spacing: 8) {
            FOrbMini(light: light, phase: .listening, muted: false).scaleEffect(0.42).frame(width: 22, height: 22)
            if n.notchWidth > 0 {
                Spacer(minLength: 0)
            } else if n.playing {
                Text(n.title).font(.system(size: 11.5, weight: .semibold)).foregroundColor(.white.opacity(0.88)).lineLimit(1)
                Spacer(minLength: 0)
            } else {
                Spacer(minLength: 0)
                TimelineView(.periodic(from: .now, by: 15)) { c in
                    Text(c.date, format: .dateTime.hour().minute()).font(.system(size: 11.5, weight: .semibold)).monospacedDigit()
                        .foregroundStyle(FC.chrome)
                }
            }
            if n.playing { FNotchBars().frame(width: 16, height: 12) }
        }
        .padding(.horizontal, 12)
        .frame(width: closedWidth, height: n.notchHeight)
    }

    var opened: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                TimelineView(.periodic(from: .now, by: 5)) { c in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(c.date, format: .dateTime.hour().minute()).font(.system(size: 30, weight: .light)).monospacedDigit()
                            .foregroundStyle(FC.chrome)
                        Text(Self.day(c.date)).font(.system(size: 10.5, weight: .semibold)).kerning(1.6)
                            .foregroundColor(.white.opacity(0.5))
                    }
                }
                Spacer()
                Button { FarolNotch.shared.talk() } label: {
                    HStack(spacing: 7) {
                        Image(systemName: "mic.fill").font(.system(size: 12, weight: .bold))
                        Text("Falar").font(.system(size: 12.5, weight: .semibold))
                    }
                    .foregroundColor(.black)
                    .padding(.horizontal, 14).padding(.vertical, 8)
                    .background(Capsule().fill(LinearGradient(colors: [.white, Color(white: 0.7)], startPoint: .top, endPoint: .bottom)))
                }
                .buttonStyle(.plain)
            }
            if !n.title.isEmpty {
                HStack(spacing: 11) {
                    Group {
                        if let a = n.art { Image(nsImage: a).resizable().scaledToFill() }
                        else { ZStack { Color.white.opacity(0.08); Image(systemName: "music.note").foregroundColor(.white.opacity(0.5)) } }
                    }
                    .frame(width: 44, height: 44).clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
                    VStack(alignment: .leading, spacing: 2) {
                        Text(n.title).font(.system(size: 13.5, weight: .bold)).foregroundColor(.white.opacity(0.94)).lineLimit(1)
                        Text(n.artist).font(.system(size: 11.5, weight: .medium)).foregroundColor(.white.opacity(0.5)).lineLimit(1)
                    }
                    Spacer(minLength: 4)
                    HStack(spacing: 2) {
                        FNotchButton(symbol: "backward.fill", size: 12) { FarolNotch.shared.music("previous track") }
                        FNotchButton(symbol: n.playing ? "pause.fill" : "play.fill", size: 15) { FarolNotch.shared.music("playpause") }
                        FNotchButton(symbol: "forward.fill", size: 12) { FarolNotch.shared.music("next track") }
                    }
                }
            } else {
                Text("Diz «\(AgentName.value)» ou ⌥J").font(.system(size: 12, weight: .medium)).foregroundColor(.white.opacity(0.45))
            }
        }
        .padding(.horizontal, 18).padding(.top, 12).padding(.bottom, 14)
        .frame(width: 400)
    }

    static func day(_ d: Date) -> String {
        let f = DateFormatter(); f.locale = Locale(identifier: "pt_PT"); f.dateFormat = "EEEE · d MMM"
        return f.string(from: d).uppercased().replacingOccurrences(of: ".", with: "")
    }
}

/// O entalhe: direito em cima (cola ao topo do ecrã), redondo em baixo.
struct NotchShape: Shape {
    var radius: CGFloat
    var animatableData: CGFloat { get { radius } set { radius = newValue } }
    func path(in r: CGRect) -> Path {
        var p = Path()
        p.move(to: CGPoint(x: r.minX, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY - radius))
        p.addQuadCurve(to: CGPoint(x: r.maxX - radius, y: r.maxY), control: CGPoint(x: r.maxX, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX + radius, y: r.maxY))
        p.addQuadCurve(to: CGPoint(x: r.minX, y: r.maxY - radius), control: CGPoint(x: r.minX, y: r.maxY))
        p.closeSubpath()
        return p
    }
}

/// As barrinhas da música a tocar (desenhadas a 20 fps: chega e poupa).
struct FNotchBars: View {
    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 20)) { t in
            let s = t.date.timeIntervalSinceReferenceDate
            HStack(alignment: .center, spacing: 2) {
                ForEach(0..<4, id: \.self) { i in
                    Capsule().fill(Color(red: 0.435, green: 0.659, blue: 1.0))
                        .frame(width: 2.2, height: 3 + 9 * abs(sin(s * 3.3 + Double(i) * 1.2)))
                }
            }
        }
    }
}

final class FarolNotch {
    static let shared = FarolNotch()
    static let size = NSSize(width: 440, height: 160)
    let n = FNotchModel()
    var panel: NSPanel?
    var lastTrack = ""
    var leftAt: Date?

    func start() {
        guard panel == nil else { return }
        let p = FarolPanel(contentRect: NSRect(origin: .zero, size: Self.size),
                           styleMask: [.nonactivatingPanel, .borderless, .fullSizeContentView], backing: .buffered, defer: false)
        p.isFloatingPanel = true
        p.level = NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue + 1)
        p.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle]   // sem fullScreenAuxiliary: some em ecrã inteiro
        p.backgroundColor = .clear
        p.isOpaque = false
        p.hasShadow = false
        p.hidesOnDeactivate = false
        p.isMovable = false
        p.ignoresMouseEvents = true
        let host = NSHostingView(rootView: FNotchView(n: n, light: Farol.shared.m.light))
        host.frame = NSRect(origin: .zero, size: Self.size)
        p.contentView = host
        panel = p
        place()
        p.orderFrontRegardless()
        NotificationCenter.default.addObserver(forName: NSApplication.didChangeScreenParametersNotification, object: nil, queue: .main) { [weak self] _ in self?.place() }
        Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in self?.tick() }
        Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.readMusic() }
        readMusic()
    }

    func place() {
        guard let p = panel else { return }
        let s = NSScreen.screens.first { $0.frame.origin == .zero } ?? NSScreen.main ?? NSScreen.screens[0]
        let f = s.frame
        if s.safeAreaInsets.top > 0, let l = s.auxiliaryTopLeftArea, let r = s.auxiliaryTopRightArea {
            n.notchWidth = r.minX - l.maxX
            n.notchHeight = s.safeAreaInsets.top
        } else { n.notchWidth = 0; n.notchHeight = 30 }
        p.setFrameOrigin(NSPoint(x: f.midX - Self.size.width / 2, y: f.maxY - Self.size.height))
    }

    /// O rato: dentro do entalho abre; fora (0,35 s) fecha; fora dele os cliques passam para o que está por baixo.
    func tick() {
        guard let p = panel else { return }
        let callUp = Farol.shared.isOpen
        let target: CGFloat = callUp ? 0 : 1
        if p.alphaValue != target { NSAnimationContext.runAnimationGroup { $0.duration = 0.15; p.animator().alphaValue = target } }
        if callUp { p.ignoresMouseEvents = true; if n.open { n.open = false }; return }
        let r = n.hit
        let box = NSRect(x: p.frame.minX + r.minX, y: p.frame.maxY - r.maxY, width: r.width, height: r.height).insetBy(dx: -6, dy: -6)
        let inside = box.contains(NSEvent.mouseLocation)
        p.ignoresMouseEvents = !inside
        if Date() < peekUntil { return }
        if inside { leftAt = nil; if !n.open { n.open = true; readMusic() } }
        else if n.open {
            if leftAt == nil { leftAt = Date() }
            if let l = leftAt, Date().timeIntervalSince(l) > 0.35 { n.open = false; leftAt = nil }
        }
    }

    /// agenteamg://entalho: abre-o 4 s (para o ver sem passar o rato).
    var peekUntil = Date.distantPast
    func peek() { peekUntil = Date().addingTimeInterval(4); n.open = true; readMusic() }

    func talk() {
        n.open = false
        Farol.shared.toggle()
    }

    func music(_ verb: String) {
        let app = n.app.isEmpty ? Farol.shared.player : n.app
        if verb == "playpause" { n.playing.toggle() }
        background {
            osa("tell application \"\(app)\" to \(verb)")
            Thread.sleep(forTimeInterval: 0.35)
            self.readMusic()
        }
    }

    /// O que está a tocar (Spotify primeiro, senão a Música). Nunca abre uma app que esteja fechada.
    func readMusic() {
        let ws = NSWorkspace.shared.runningApplications
        let app = ws.contains { $0.bundleIdentifier == "com.spotify.client" } ? "Spotify"
            : ws.contains { $0.bundleIdentifier == "com.apple.Music" } ? "Music" : ""
        guard !app.isEmpty else {
            DispatchQueue.main.async { self.n.title = ""; self.n.artist = ""; self.n.playing = false; self.n.art = nil; self.n.app = "" }
            return
        }
        background {
            let art = app == "Spotify" ? " & \"\\n\" & (artwork url of current track)" : ""
            let out = osa("""
            tell application "\(app)"
              if player state is stopped then return ""
              return ((player state is playing) as text) & "\\n" & (name of current track) & "\\n" & (artist of current track)\(art)
            end tell
            """)
            let f = out.components(separatedBy: "\n")
            let key = f.count >= 3 ? f[1] + f[2] : ""
            var img: NSImage?
            if key != self.lastTrack, f.count > 3, let u = URL(string: f[3]), let d = try? Data(contentsOf: u) { img = NSImage(data: d) }
            DispatchQueue.main.async {
                self.n.app = app
                guard f.count >= 3, !f[1].isEmpty else { self.n.title = ""; self.n.artist = ""; self.n.playing = false; return }
                self.n.playing = f[0] == "true"
                self.n.title = f[1]; self.n.artist = f[2]
                if key != self.lastTrack { self.lastTrack = key; self.n.art = img }
            }
        }
    }
}
