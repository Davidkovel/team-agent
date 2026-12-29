import Cocoa
import SwiftUI

// O entalho do Farol (18 dez, Marco: «baseia-te bastante no Kobi... estupidamente funcional»).
// Uma pílula preta sempre no topo do ecrã, ao centro: o orbe pequeno e o que está a tocar. Passa-se o rato e abre:
// as horas, a música com capa e botões, e o microfone que abre a chamada. Some quando a cápsula da chamada está aberta
// e quando uma app está em ecrã inteiro (jogos, vídeos). Leve: a música lê-se de 3 em 3 s, só com o Spotify/Música abertos.
// 19 dez (o reel): o tempo agora e nas próximas horas (do Hub, de 30 em 30 min) e os copiados (o que se copia fica
// guardado em ~/.team-agent/farol/copiados.json, menos palavras-passe; tocar num volta a copiá-lo).

final class FNotchModel: ObservableObject {
    @Published var open = false
    @Published var title = ""
    @Published var artist = ""
    @Published var art: NSImage?
    @Published var playing = false
    @Published var app = ""
    @Published var hit = CGRect.zero
    @Published var temp: Int?
    @Published var code = 0
    @Published var place = "Benedita, Alcobaça"
    @Published var weatherDesc = ""
    @Published var hours: [FHour] = []
    @Published var hubOnline = false
    @Published var team: [FNotchPerson] = []
    @Published var crmCount = 0
    @Published var tasksCount = 0
    @Published var blockedCount = 0
    @Published var clips: [String] = []
    var notchWidth: CGFloat = 0   // a largura do entalhe do MacBook (0 sem entalhe)
    var notchHeight: CGFloat = 30
}

struct FNotchPerson: Hashable {
    var name: String
    var online: Bool
}

struct FHour: Hashable {
    var h: String; var t: Int; var code: Int
    /// O símbolo do tempo, com lua de noite (das 20h às 7h) quando está limpo ou pouco nublado.
    static func symbol(_ code: Int, _ hour: Int) -> String {
        let night = hour >= 20 || hour < 7
        if night && code <= 1 { return "moon.stars.fill" }
        if night && code <= 3 { return "cloud.moon.fill" }
        return FCardView.weatherSymbol(code)
    }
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
            // o olho do Farol: clicar chama-o (passar o rato no resto do entalhe abre-o)
            Button { FarolNotch.shared.talk() } label: { FLeowRound(size: 22).contentShape(Rectangle()) }
                .buttonStyle(.plain).help("Chamar o Farol")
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
            else if let t = n.temp {
                HStack(spacing: 3) {
                    Image(systemName: FHour.symbol(n.code, Calendar.current.component(.hour, from: Date()))).symbolRenderingMode(.multicolor).font(.system(size: 10.5))
                    Text("\(t)°").font(.system(size: 11.5, weight: .semibold)).monospacedDigit().foregroundColor(.white.opacity(0.85))
                }
            }
        }
        .padding(.horizontal, 12)
        .frame(width: closedWidth, height: n.notchHeight)
    }

    var opened: some View {
        VStack(alignment: .leading, spacing: 11) {
            // Topo: Tempo real de Benedita, Alcobaça + estado Online do Hub + botões Falar (⌥J) e Painel
            HStack(alignment: .center, spacing: 8) {
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 6) {
                        if let t = n.temp {
                            Image(systemName: FHour.symbol(n.code, Calendar.current.component(.hour, from: Date())))
                                .symbolRenderingMode(.multicolor).font(.system(size: 15))
                            Text("\(t)°").font(.system(size: 18, weight: .semibold)).monospacedDigit().foregroundColor(.white.opacity(0.96))
                            if !n.weatherDesc.isEmpty {
                                Text("· \(n.weatherDesc)").font(.system(size: 12.5, weight: .medium)).foregroundColor(.white.opacity(0.65)).lineLimit(1)
                            }
                        } else {
                            Text("Benedita, Alcobaça").font(.system(size: 13, weight: .semibold)).foregroundColor(.white.opacity(0.9))
                        }
                    }
                    HStack(spacing: 6) {
                        Text(n.place.uppercased()).font(.system(size: 9.5, weight: .semibold)).kerning(1.1).foregroundColor(.white.opacity(0.46)).lineLimit(1)
                        Circle().fill(n.hubOnline ? Color(red: 0.20, green: 0.78, blue: 0.35) : Color.white.opacity(0.3)).frame(width: 5.5, height: 5.5)
                        Text(n.hubOnline ? "Online" : "Offline").font(.system(size: 9.5, weight: .semibold)).foregroundColor(n.hubOnline ? Color(red: 0.45, green: 0.88, blue: 0.56) : .white.opacity(0.4))
                    }
                }
                Spacer(minLength: 4)
                Button { FarolNotch.shared.briefing() } label: {
                    Text("Briefing").font(.system(size: 11.5, weight: .semibold))
                        .foregroundColor(Color(red: 0.42, green: 0.90, blue: 0.92))
                        .padding(.horizontal, 10).padding(.vertical, 7)
                        .background(Capsule().fill(Color(red: 0.14, green: 0.78, blue: 0.82).opacity(0.16)))
                }
                .buttonStyle(FPress())
                .help("Briefing Bom dia, Marco")
                Button { FarolNotch.shared.dash() } label: {
                    Text("Painel").font(.system(size: 11.5, weight: .semibold))
                        .foregroundColor(.white.opacity(0.86))
                        .padding(.horizontal, 11).padding(.vertical, 7)
                        .background(Capsule().fill(Color.white.opacity(0.1)))
                }
                .buttonStyle(FPress())
                .help("Abrir o Painel Farol")
                Button { FarolNotch.shared.talk() } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "mic.fill").font(.system(size: 11.5, weight: .bold))
                        Text("Falar").font(.system(size: 12, weight: .semibold))
                        Text("⌥J").font(.system(size: 10, weight: .medium)).foregroundColor(.black.opacity(0.55))
                    }
                    .foregroundColor(.black)
                    .padding(.horizontal, 12).padding(.vertical, 7)
                    .background(Capsule().fill(LinearGradient(colors: [.white, Color(white: 0.78)], startPoint: .top, endPoint: .bottom)))
                }
                .buttonStyle(.plain)
            }

            // Equipa online agora (dados reais do Hub)
            if !n.team.isEmpty {
                HStack(spacing: 8) {
                    Text("EQUIPA").font(.system(size: 9, weight: .bold)).kerning(1.2).foregroundColor(.white.opacity(0.38))
                    ForEach(n.team.prefix(4), id: \.self) { p in
                        HStack(spacing: 5) {
                            Circle()
                                .fill(p.online ? Color(red: 0.20, green: 0.78, blue: 0.35) : Color.white.opacity(0.24))
                                .frame(width: 6, height: 6)
                            Text(p.name).font(.system(size: 12.5, weight: p.online ? .semibold : .regular))
                                .foregroundColor(p.online ? .white.opacity(0.92) : .white.opacity(0.45))
                                .lineLimit(1)
                        }
                        .padding(.horizontal, 8).padding(.vertical, 4)
                        .background(Capsule().fill(Color.white.opacity(p.online ? 0.09 : 0.04)))
                    }
                    Spacer(minLength: 0)
                }
            }

            // Pulso rápido do negócio (3 números reais clicáveis)
            HStack(spacing: 7) {
                notchKpi(title: "CRM", value: "\(n.crmCount)", accent: n.crmCount > 0 ? Color(red: 0.89, green: 0.74, blue: 0.42) : .white) {
                    FarolNotch.shared.openHub("crm")
                }
                notchKpi(title: "Tarefas", value: "\(n.tasksCount)", accent: .white) {
                    FarolNotch.shared.openHub("tarefas")
                }
                notchKpi(title: "Bloqueios", value: "\(n.blockedCount)", accent: n.blockedCount > 0 ? Color(red: 0.89, green: 0.74, blue: 0.42) : .white.opacity(0.55)) {
                    FarolNotch.shared.openHub("tarefas")
                }
            }

            // Próximas horas (compacto)
            if !n.hours.isEmpty {
                HStack(spacing: 0) {
                    ForEach(n.hours.prefix(6), id: \.self) { h in
                        VStack(spacing: 2) {
                            Text(h.h + "h").font(.system(size: 9, weight: .semibold)).foregroundColor(.white.opacity(0.4))
                            Image(systemName: FHour.symbol(h.code, Int(h.h) ?? 12)).symbolRenderingMode(.multicolor).font(.system(size: 10.5))
                            Text("\(h.t)°").font(.system(size: 10, weight: .semibold)).monospacedDigit().foregroundColor(.white.opacity(0.78))
                        }.frame(maxWidth: .infinity)
                    }
                }
                .padding(.vertical, 5)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.white.opacity(0.04)))
            }

            // Música (apenas quando algo está a tocar)
            if !n.title.isEmpty {
                HStack(spacing: 10) {
                    Group {
                        if let a = n.art { Image(nsImage: a).resizable().scaledToFill() }
                        else { ZStack { Color.white.opacity(0.08); Image(systemName: "music.note").foregroundColor(.white.opacity(0.5)) } }
                    }
                    .frame(width: 34, height: 34).clipShape(RoundedRectangle(cornerRadius: 7, style: .continuous))
                    VStack(alignment: .leading, spacing: 1) {
                        Text(n.title).font(.system(size: 12, weight: .semibold)).foregroundColor(.white.opacity(0.92)).lineLimit(1)
                        Text(n.artist).font(.system(size: 10.5, weight: .medium)).foregroundColor(.white.opacity(0.48)).lineLimit(1)
                    }
                    Spacer(minLength: 4)
                    HStack(spacing: 2) {
                        FNotchButton(symbol: "backward.fill", size: 11) { FarolNotch.shared.music("previous track") }
                        FNotchButton(symbol: n.playing ? "pause.fill" : "play.fill", size: 14) { FarolNotch.shared.music("playpause") }
                        FNotchButton(symbol: "forward.fill", size: 11) { FarolNotch.shared.music("next track") }
                    }
                }
            }
        }
        .padding(.horizontal, 16).padding(.top, n.notchWidth > 0 ? n.notchHeight + 10 : 12).padding(.bottom, 14)
        .frame(width: 400)
    }

    func notchKpi(title: String, value: String, accent: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(spacing: 2) {
                Text(value).font(.system(size: 17.5, weight: .semibold)).monospacedDigit().foregroundColor(accent)
                Text(title.uppercased()).font(.system(size: 8.5, weight: .bold)).kerning(1.0).foregroundColor(.white.opacity(0.42))
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 7)
            .background(
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(Color.white.opacity(0.06))
                    .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Color.white.opacity(0.09), lineWidth: 0.7))
            )
        }
        .buttonStyle(FPress())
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
    static let size = NSSize(width: 440, height: 330)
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
        Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.readClip() }
        Timer.scheduledTimer(withTimeInterval: 1800, repeats: true) { [weak self] _ in self?.readWeather() }
        readMusic()
        loadClips()
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { self.readWeather() }   // o Hub já arrancou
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
        let callUp = Farol.shared.isOpen || FarolDash.shared.isOpen
        let target: CGFloat = callUp ? 0 : 1
        if p.alphaValue != target { NSAnimationContext.runAnimationGroup { $0.duration = 0.15; p.animator().alphaValue = target } }
        if callUp { p.ignoresMouseEvents = true; if n.open { n.open = false }; return }
        let r = n.hit
        let box = NSRect(x: p.frame.minX + r.minX, y: p.frame.maxY - r.maxY, width: r.width, height: r.height).insetBy(dx: -6, dy: -6)
        let inside = box.contains(NSEvent.mouseLocation)
        p.ignoresMouseEvents = !inside
        if Date() < peekUntil { return }
        // em cima do olho (os primeiros 40 pt) não abre, para se poder clicar nele
        let onEye = !n.open && NSEvent.mouseLocation.x < box.minX + 6 + 40
        if inside { leftAt = nil; if !n.open && !onEye { n.open = true; readMusic() } }
        else if n.open {
            if leftAt == nil { leftAt = Date() }
            if let l = leftAt, Date().timeIntervalSince(l) > 0.35 { n.open = false; leftAt = nil }
        }
    }

    /// agenteamg://entalho: abre-o 4 s (para o ver sem passar o rato).
    var peekUntil = Date.distantPast
    func peek() { peekUntil = Date().addingTimeInterval(4); n.open = true; readMusic() }

    func briefing() {
        n.open = false
        Farol.shared.triggerBriefing()
    }

    func dash() {
        n.open = false
        FarolDash.shared.show()
    }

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

    /// O tempo do Hub (Open-Meteo, guardado lá 30 min).
    func openHub(_ page: String) {
        n.open = false
        (NSApp.delegate as? AppDelegate)?.openHub(page)
    }

    func readWeather() {
        Farol.shared.call("api/farol/notch", nil, timeout: 12) { j in
            guard let j else { self.n.hubOnline = false; return }
            self.n.hubOnline = (j["hub_online"] as? Bool) ?? true
            if let p = j["place"] as? String, !p.isEmpty { self.n.place = p }
            if let d = j["desc"] as? String { self.n.weatherDesc = d }
            if let t = FCard.int(j["t"]) {
                self.n.temp = t
                self.n.code = FCard.int(j["code"]) ?? 0
            }
            self.n.hours = (j["hours"] as? [[String: Any]] ?? []).prefix(6).map {
                FHour(h: $0["h"] as? String ?? "", t: FCard.int($0["t"]) ?? 0, code: FCard.int($0["code"]) ?? 0)
            }
            if let tm = j["team"] as? [[String: Any]] {
                self.n.team = tm.compactMap { row in
                    guard let name = row["name"] as? String, !name.isEmpty else { return nil }
                    return FNotchPerson(name: name, online: (row["online"] as? Bool) ?? false)
                }
            }
            if let pulse = j["pulse"] as? [String: Any] {
                self.n.crmCount = FCard.int(pulse["crm"]) ?? 0
                self.n.tasksCount = FCard.int(pulse["tasks"]) ?? 0
                self.n.blockedCount = FCard.int(pulse["blocked"]) ?? 0
            }
        }
    }

    // MARK: copiados
    static let clipFile = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".team-agent/farol/copiados.json")
    var clipCount = NSPasteboard.general.changeCount
    var clipRows: [[String: Any]] = []

    func loadClips() {
        if let d = try? Data(contentsOf: Self.clipFile), let rows = try? JSONSerialization.jsonObject(with: d) as? [[String: Any]] {
            clipRows = rows
            n.clips = rows.reversed().compactMap { $0["text"] as? String }
        }
    }

    /// Só olha para o contador do sistema (barato); lê o texto quando muda. Palavras-passe (marcadas pelos gestores) ficam de fora.
    func readClip() {
        let pb = NSPasteboard.general
        guard pb.changeCount != clipCount else { return }
        clipCount = pb.changeCount
        let types = (pb.types ?? []).map { $0.rawValue }
        if types.contains(where: { $0.contains("Concealed") || $0.contains("Transient") || $0.contains("AutoGenerated") }) { return }
        guard var text = pb.string(forType: .string)?.trimmingCharacters(in: .whitespacesAndNewlines), !text.isEmpty else { return }
        if text.count > 2000 { text = String(text.prefix(2000)) }
        clipRows.removeAll { ($0["text"] as? String) == text }
        clipRows.append(["text": text, "at": Int(Date().timeIntervalSince1970),
                         "app": NSWorkspace.shared.frontmostApplication?.localizedName ?? ""])
        if clipRows.count > 30 { clipRows.removeFirst(clipRows.count - 30) }
        n.clips = clipRows.reversed().compactMap { $0["text"] as? String }
        let rows = clipRows
        background {
            try? FileManager.default.createDirectory(at: Self.clipFile.deletingLastPathComponent(), withIntermediateDirectories: true)
            if let d = try? JSONSerialization.data(withJSONObject: rows) { try? d.write(to: Self.clipFile, options: .atomic) }
        }
    }

    func copyBack(_ text: String) {
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.setString(text, forType: .string)
        readClip()   // sobe para o topo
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


// O Léow, a capivara pintada (29 dez): a versão redonda pequena no lugar do orbe do entalhe fechado.
// Se a imagem faltar, fica o olho de antes.
struct FLeowRound: View {
    var size: CGFloat
    var body: some View {
        Group {
            if let img = Bundle.main.image(forResource: "leow-round") {
                Image(nsImage: img).resizable().interpolation(.high)
                    .frame(width: size, height: size)
                    .clipShape(Circle())
            } else {
                FEye(size: size, log: true)
            }
        }
        .frame(width: size, height: size)
    }
}
