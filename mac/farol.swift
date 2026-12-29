// Farol: o agente pessoal de um botão (⌥J, o botão do widget, ou agenteamg://farol).
//
// A pílula preta no topo do ecrã, como no vídeo que o David mandou (Dynamic Island do Mac): ouve em português no próprio
// Mac (SFSpeechRecognizer, sem enviar a voz a ninguém), manda o texto ao cérebro no Hub (/api/farol/ask: Sonnet com o
// contexto da empresa, que pergunta quando tem dúvidas e pede um «sim» antes de mandar mensagens ou arrancar trabalho),
// fala a resposta e faz o que lhe pertence aqui no Mac: música, volume, apps, lembretes, temporizadores, WhatsApp.
// A lógica (o que perguntar, a quem mandar, quando confirmar) está toda no Hub (backend/app/routers/farol.py); aqui
// só há ouvidos, voz, mãos e a pílula.

import Cocoa
import SwiftUI
import Speech
import AVFoundation
import Carbon.HIToolbox
import SQLite3

// MARK: - cores e peças da pílula (o desenho do vídeo, no vidro do widget)

enum FC {
    static let bg = Color(red: 0.035, green: 0.035, blue: 0.045)
    static let row = Color.white.opacity(0.065)
    static let green = Color(red: 0.886, green: 0.910, blue: 0.941)   // o acento da pílula: prata (17 dez, Marco: sem verde)
    static let cyan = Color(red: 0.25, green: 0.80, blue: 0.94)
    static let red = Color(red: 1.0, green: 0.27, blue: 0.24)
    static let text = Color.white.opacity(0.94)
    static let dim = Color.white.opacity(0.5)
    static let waGreen = Color(red: 0.0, green: 0.36, blue: 0.29)
    /// O cromado dos ícones do widget (app_icon em window.py): branco em cima, aço em baixo.
    static let chrome = LinearGradient(stops: [.init(color: .white, location: 0),
                                               .init(color: Color(red: 0.886, green: 0.898, blue: 0.918), location: 0.5),
                                               .init(color: Color(red: 0.573, green: 0.6, blue: 0.639), location: 1)],
                                       startPoint: .top, endPoint: .bottom)
}

/// O ecrã por trás, desfocado e escuro (o vidro do iPhone sobre qualquer fundo: branco, cinzento ou escuro).
struct FBlur: NSViewRepresentable {
    func makeNSView(context: Context) -> NSVisualEffectView {
        let v = NSVisualEffectView()
        v.material = .hudWindow
        v.blendingMode = .behindWindow
        v.state = .active
        v.appearance = NSAppearance(named: .darkAqua)
        return v
    }
    func updateNSView(_ v: NSVisualEffectView, context: Context) {}
}

/// 14 Dez, David: «num design mais bonito, tipo o nosso widget, vidro do iPhone». É o clear_glass do widget
/// (window.py): um véu escuro para as letras, o reflexo no terço de cima e o fio de luz, mais forte na borda de cima.
/// Por baixo, o ecrã desfocado (`blur`), que o widget não precisa porque tem o carro escuro por trás.
struct FGlass: ViewModifier {
    var radius: CGFloat
    var blur = true
    var tint = 0.42
    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
        return content
            .background(
                ZStack(alignment: .top) {
                    if blur { FBlur() }
                    Color.black.opacity(blur ? tint : 0.13)
                    LinearGradient(stops: [.init(color: .white.opacity(0.063), location: 0), .init(color: .white.opacity(0.02), location: 0.5),
                                           .init(color: .white.opacity(0.035), location: 1)], startPoint: .top, endPoint: .bottom)
                    GeometryReader { g in
                        LinearGradient(colors: [.white.opacity(blur ? 0.10 : 0.12), .white.opacity(0)], startPoint: .top, endPoint: .bottom)
                            .frame(height: g.size.height * 0.42)
                    }
                }
                .clipShape(shape)
            )
            .overlay(
                shape.strokeBorder(LinearGradient(stops: [.init(color: Color.white.opacity(0.62), location: 0), .init(color: Color.white.opacity(0.2), location: 0.25),
                                                          .init(color: Color.white.opacity(0.07), location: 0.7), .init(color: Color.white.opacity(0.25), location: 1)],
                                                  startPoint: .top, endPoint: .bottom), lineWidth: 1)
            )
    }
}

extension View {
    func fGlass(_ radius: CGFloat, blur: Bool = true) -> some View { modifier(FGlass(radius: radius, blur: blur)) }
}

struct FContact {
    var name = "", sub = ""
    var photo: NSImage?
    /// Um símbolo em vez da cara (as maneiras de ligar: «video.fill», «phone.fill»…).
    var icon = ""
    var initials: String {
        name.split(separator: " ").prefix(2).compactMap { $0.first }.map(String.init).joined().uppercased()
    }
}

/// O cartão que o Hub manda (kind: choose, compose, confirm, sent, weather) ou que o Mac faz (nowplaying).
struct FEvent: Hashable {
    var time: String; var title: String; var place: String; var allDay: Bool
}

struct FCard {
    var kind = "", app = "", title = "", sub = "", text = "", yes = "Sim", no = "Não", sky = ""
    var ok = true
    var contact: FContact?
    var options: [FContact] = []
    var now: Int?, max: Int?, min: Int?, rain: Int?, code = 0
    var heavy: [String] = []   // kind "pc": o que mais pesa («Chrome · 2.3 GB»)
    var events: [FEvent] = []  // kind "briefing": agenda Hoje
    var crmLine = "", tasksLine = "", emailsLine = "", priority = "", approvalId = "", category = ""
    var gmailConnected = false
    var art: NSImage?, position = 0.0, duration = 0.0, since = Date()

    init(kind: String) { self.kind = kind }

    init?(_ d: [String: Any]?) {
        guard let d, let k = d["kind"] as? String else { return nil }
        kind = k
        app = d["app"] as? String ?? ""
        title = d["title"] as? String ?? ""
        sub = d["sub"] as? String ?? ""
        text = d["text"] as? String ?? ""
        yes = d["yes"] as? String ?? "Sim"
        no = d["no"] as? String ?? "Não"
        sky = d["sky"] as? String ?? ""
        ok = d["ok"] as? Bool ?? true
        contact = (d["contact"] as? [String: Any]).map(FCard.person)
        options = (d["options"] as? [[String: Any]] ?? []).map(FCard.person)
        now = FCard.int(d["now"]); max = FCard.int(d["max"]); min = FCard.int(d["min"]); rain = FCard.int(d["rain"])
        code = FCard.int(d["code"]) ?? 0
        approvalId = d["approval_id"] as? String ?? ""
        category = d["category"] as? String ?? ""
        crmLine = d["crm_line"] as? String ?? ""
        tasksLine = d["tasks_line"] as? String ?? ""
        emailsLine = d["emails_line"] as? String ?? ""
        priority = d["priority"] as? String ?? ""
        gmailConnected = d["gmail_connected"] as? Bool ?? false
        events = (d["events"] as? [[String: Any]] ?? []).map {
            FEvent(time: $0["time"] as? String ?? "", title: $0["title"] as? String ?? "",
                   place: $0["place"] as? String ?? "", allDay: $0["all_day"] as? Bool ?? false)
        }
        if k == "pc" {   // o Mac: memória, CPU e disco nas barras; o lixo em "sky"
            now = FCard.int(d["mem"]); max = FCard.int(d["cpu"]); min = FCard.int(d["disk"])
            sky = d["junk"] as? String ?? ""
            heavy = (d["heavy"] as? [[String: Any]] ?? []).map { "\($0["name"] as? String ?? "") · \($0["mem"] as? String ?? "")" }
        }
    }

    static func int(_ v: Any?) -> Int? { (v as? NSNumber).map { Int($0.doubleValue.rounded()) } }

    static func person(_ d: [String: Any]) -> FContact {
        var img: NSImage?
        if let uri = d["photo"] as? String, let comma = uri.firstIndex(of: ","),
           let data = Data(base64Encoded: String(uri[uri.index(after: comma)...])) {
            img = NSImage(data: data)
        }
        return FContact(name: d["name"] as? String ?? "", sub: d["sub"] as? String ?? "", photo: img, icon: d["icon"] as? String ?? "")
    }
}

final class FarolModel: ObservableObject {
    enum Phase: String { case listening, thinking, answer }
    @Published var phase: Phase = .listening
    @Published var heard = ""
    @Published var say = ""
    @Published var card: FCard?
    @Published var levels: [CGFloat] = Array(repeating: 0.15, count: 6)
    @Published var draft = ""
    @Published var sending = false
    /// O que a chamada está a fazer («a tocar ✓», «carrega em Ligar»): fica no cartão da chamada.
    @Published var calling = ""
    /// O que as mãos estão a fazer («A descer… diz "para"»), no sítio do «Fale…» enquanto ouve.
    @Published var status = ""
    /// A chamada (17 Dez, David: «faz tipo como fosse uma call, a gente liga po Farol»): ligada até desligar.
    @Published var inCall = false
    @Published var muted = false
    /// O entalhe da câmara do MacBook (pontos): a chamada sai dele, como a Dynamic Island. 0 = ecrã sem entalhe.
    @Published var notchH: CGFloat = 0
    @Published var notchW: CGFloat = 0
    var callStart = Date()
    /// Onde está a pílula dentro da janela (para os cliques fora dela passarem para o que está por baixo).
    var hit = CGRect.zero
    var shape: String { (card?.kind ?? "pill") + phase.rawValue }
    /// A luz à volta (à parte, para só ela se redesenhar ~45 vezes por segundo, não a pílula toda).
    let light = FLight()
}

/// O que a luz segue: o volume (energy) e o tom (pitch) de quem fala; `speaking` = é o Farol a falar.
final class FLight: ObservableObject {
    @Published var energy: CGFloat = 0     // 0…1, sobe logo e desce devagar
    @Published var pitch: CGFloat = 0.4    // 0 = grave (~85 Hz) … 1 = agudo (~350 Hz)
    @Published var speaking = false
    @Published var preparing = false   // a resposta já chegou, a voz ainda vem a caminho
    @Published var visible = false         // a pílula está à vista (escondida não desenha nada)
    @Published var working = false         // ação em execução ou aprovação pendente (anel vermelho/âmbar)
}

enum FAct { case close, cancel, expand, hangup, mute, pick(Int), send(String) }

/// O ícone do vídeo (um ecrã pequeno com dois olhos) feito como as apps do widget: vidro limpo e o desenho em cromado.
struct FIcon: View {
    var size: CGFloat = 28
    static let robot = Bundle.main.image(forResource: "farol-robo")   // o robô do widget, em cromado preto (build.sh)
    var body: some View {
        ZStack {
            if let img = Self.robot { Image(nsImage: img).resizable().interpolation(.high).scaledToFit().padding(1) }
        }
        .frame(width: size, height: size)
        .fGlass(size * 0.27, blur: false)
    }
}

/// Um símbolo do Mac num ícone de vidro como os do widget (cabeçalho dos cartões).
struct FAppIcon: View {
    var symbol: String
    var size: CGFloat = 22
    var body: some View {
        Image(systemName: symbol).font(.system(size: size * 0.45, weight: .semibold)).foregroundStyle(FC.chrome)
            .frame(width: size, height: size)
            .fGlass(size * 0.27, blur: false)
    }
}

struct FDot: View {
    var color: Color
    var body: some View { Circle().fill(color).frame(width: 8, height: 8).shadow(color: color.opacity(0.9), radius: 3) }
}

/// As barras do som (brancas a ouvir, verdes na música).
struct FWave: View {
    var levels: [CGFloat]
    var color = Color.white
    var body: some View {
        HStack(alignment: .center, spacing: 2.5) {
            ForEach(levels.indices, id: \.self) { i in
                Capsule().fill(color).frame(width: 3, height: Swift.max(4, 20 * levels[i]))
            }
        }
        .frame(height: 20)
        .animation(.easeOut(duration: 0.08), value: levels)
    }
}

/// Os pontinhos verdes «•••» de quando pensa ou ouve dentro de um cartão.
struct FDots: View {
    var count = 3
    var color = FC.green
    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 60)) { t in
            let s = t.date.timeIntervalSinceReferenceDate
            HStack(spacing: 3) {
                ForEach(0..<count, id: \.self) { i in
                    Circle().fill(color).frame(width: 4, height: 4)
                        .opacity(0.3 + 0.7 * Swift.max(0, sin((s * 5) - Double(i) * 0.7)))
                }
            }
        }
    }
}

/// Os botões de cima, como as teclas do Controlo do widget: um disco de vidro limpo e o desenho em cromado; afunda ao clicar.
struct FTopButton: View {
    var symbol: String
    var circle = false
    var act: () -> Void
    var body: some View {
        Button(action: act) {
            Image(systemName: symbol)
                .font(.system(size: symbol == "xmark" ? 8.5 : 9.5, weight: .bold))
                .foregroundStyle(FC.chrome)
                .frame(width: 24, height: 24)
                .fGlass(12, blur: false)
                .contentShape(Circle())
        }
        .buttonStyle(FPress())
    }
}

struct FPress: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.scaleEffect(configuration.isPressed ? 0.92 : 1).brightness(configuration.isPressed ? 0.08 : 0)
    }
}

struct FAvatar: View {
    var c: FContact
    var size: CGFloat = 30
    var body: some View {
        Group {
            if let img = c.photo {
                Image(nsImage: img).resizable().scaledToFill()
            } else if !c.icon.isEmpty {
                ZStack {
                    Circle().fill(Color.white.opacity(0.14))
                    Image(systemName: c.icon).font(.system(size: size * 0.4, weight: .semibold)).foregroundColor(.white.opacity(0.9))
                }
            } else {
                ZStack {
                    Circle().fill(Color.white.opacity(0.14))
                    Text(c.initials).font(.system(size: size * 0.36, weight: .bold)).foregroundColor(.white.opacity(0.85))
                }
            }
        }
        .frame(width: size, height: size).clipShape(Circle())
    }
}

/// O contorno a brilhar. Com `light` é a luz viva (14 dez, David: «uma luz à volta a seguir a minha fala e o meu tom
/// de voz»): o volume dá a força, a largura e a velocidade a que a luz corre à volta; o tom dá a cor (grave = verde
/// fundo, agudo = verde-lima a ciano). Quando é o Farol a falar, a luz é ciano e segue a voz dele.
/// Sem `light` (a música) é o contorno verde fixo de antes.
struct FGlow: ViewModifier {
    var on: Bool
    var radius: CGFloat
    var light: FLight? = nil
    func body(content: Content) -> some View {
        content.overlay {
            if let light {
                FLiveGlow(light: light, on: on, radius: radius).allowsHitTesting(false)
            } else {
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .stroke(FC.green.opacity(on ? 0.95 : 0), lineWidth: 2)
                    .shadow(color: FC.green.opacity(on ? 0.85 : 0), radius: 7)
            }
        }
    }
}

struct FLiveGlow: View {
    @ObservedObject var light: FLight
    var on: Bool
    var radius: CGFloat

    var body: some View {
        let lit = light.visible && (on || light.speaking)
        Group {
            if lit {
                TimelineView(.animation(minimumInterval: 1 / 60)) { t in
                    glow(t.date)
                }
                .transition(.opacity)
            }
        }
        .animation(.easeOut(duration: 0.25), value: lit)
    }

    func glow(_ now: Date) -> some View {
        let s = now.timeIntervalSinceReferenceDate
        let e = Double(light.energy)
        // o tom: a voz dele mexe sozinha à volta de um tom fixo (o MP3 não dá o tom, só o volume)
        let p = light.speaking ? 0.78 + 0.12 * sin(s * 2.3) * e : Double(light.pitch)
        let hue = light.speaking ? 0.50 + 0.06 * (p - 0.78) : 0.27 + 0.20 * p
        let main = Color(hue: hue, saturation: 0.78, brightness: 1)
        let hot = Color(hue: hue + 0.05, saturation: 0.35, brightness: 1)
        let deep = Color(hue: hue - 0.06, saturation: 0.9, brightness: 0.85)
        // a luz corre à volta: devagar em silêncio, depressa a falar alto
        let angle = Angle.degrees((s * (40 + 260 * e)).truncatingRemainder(dividingBy: 360) + 120 * sin(s * 0.7))
        let breath = 0.5 + 0.5 * sin(s * 2.2)
        let gradient = AngularGradient(stops: [
            .init(color: hot, location: 0),
            .init(color: main, location: 0.12),
            .init(color: deep.opacity(0.35 + 0.4 * e), location: 0.32),
            .init(color: main.opacity(0.55 + 0.45 * e), location: 0.5),
            .init(color: hot.opacity(0.7 + 0.3 * e), location: 0.62),
            .init(color: deep.opacity(0.35 + 0.4 * e), location: 0.82),
            .init(color: hot, location: 1),
        ], center: .center, angle: angle)
        let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
        return ZStack {
            // halo largo por fora: cresce com a voz
            shape.stroke(gradient, lineWidth: 6 + 16 * e)
                .blur(radius: 9 + 16 * e)
                .opacity(0.45 + 0.5 * e + 0.08 * breath)
            // brilho médio
            shape.stroke(gradient, lineWidth: 3 + 5 * e)
                .blur(radius: 3 + 3 * e)
                .opacity(0.75 + 0.25 * e)
            // o fio nítido
            shape.stroke(gradient, lineWidth: 1.4 + 1.2 * e)
        }
        .padding(40)
        .drawingGroup()          // desenhado pela placa gráfica (Metal): o processador fica livre
        .padding(-40)
        .blendMode(.plusLighter)
    }
}

// MARK: - a pílula (sem cartão): ouvir, pensar, responder

struct FCallTime: View {
    var start: Date
    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { c in
            let s = max(0, Int(c.date.timeIntervalSince(start)))
            Text(String(format: "%02d:%02d", s / 60, s % 60)).monospacedDigit()
                .font(.system(size: 12, weight: .semibold)).foregroundColor(FC.green)
        }
    }
}

struct FCallButton: View {
    var symbol: String
    var red = false
    var act: () -> Void
    var body: some View {
        Button(action: act) {
            Image(systemName: symbol).font(.system(size: 11, weight: .bold)).foregroundStyle(.white)
                .frame(width: 32, height: 26)
                .background(Capsule().fill(red ? FC.red : Color.white.opacity(0.16)))
                .contentShape(Capsule())
        }
        .buttonStyle(FPress())
    }
}

struct FPill: View {
    @ObservedObject var m: FarolModel
    var act: (FAct) -> Void

    var body: some View {
        HStack(spacing: 10) {
            FEye(size: 30)
            if m.inCall { FCallTime(start: m.callStart) }
            switch m.phase {
            case .listening:
                FDot(color: m.muted ? FC.dim : FC.red)
                if m.heard.isEmpty {
                    TextField("", text: $m.draft, prompt: Text(m.status.isEmpty ? "Fale…" : m.status).foregroundColor(FC.dim))
                        .textFieldStyle(.plain).foregroundColor(FC.text)
                        .onSubmit { act(.send(m.draft)) }
                } else {
                    Text(m.heard).foregroundColor(FC.text).lineLimit(2)
                }
                Spacer(minLength: 6)
                FWave(levels: m.levels)
            case .thinking:
                Text(m.heard).foregroundColor(FC.text).lineLimit(2)
                FDots()
                Spacer(minLength: 6)
            case .answer:
                Text(m.say).foregroundColor(FC.text).lineLimit(8).fixedSize(horizontal: false, vertical: true)
                    .lineSpacing(2)
                Spacer(minLength: 6)
            }
            if m.inCall {
                HStack(spacing: 6) {
                    FCallButton(symbol: m.muted ? "mic.slash.fill" : "mic.fill") { act(.mute) }
                    FCallButton(symbol: "phone.down.fill", red: true) { act(.hangup) }
                }
            } else {
                HStack(spacing: 6) {
                    FTopButton(symbol: "arrow.up.left.and.arrow.down.right") { act(.expand) }
                    FTopButton(symbol: "xmark", circle: true) { act(m.phase == .answer ? .close : .cancel) }
                }
            }
        }
        .font(.system(size: 15.5, weight: .semibold))
        .padding(.leading, 9).padding(.trailing, 11)
        .padding(.vertical, m.phase == .answer ? 10 : 0)
        .frame(width: 480)
        .frame(minHeight: 48)
        .fGlass(m.phase == .answer ? 22 : 24)
        .modifier(FGlow(on: m.phase == .listening, radius: m.phase == .answer ? 22 : 24, light: m.light))
    }
}

// MARK: - a chamada (18 Dez, Marco: «tenho de ligar e depois aquilo nem está em forma de chamada... à patrão, clean»)
// Diz-se «Farol» (ou ⌥J, §) e fica logo em chamada: uma cápsula preta AMG no topo, com um orbe que respira com a voz,
// as horas, o tempo da chamada, o que ele ouviu ou responde, e micro / desligar. Os cartões (WhatsApp, escolhas) continuam.

struct FOrbMini: View {
    @ObservedObject var light: FLight
    var phase: FarolModel.Phase
    var muted: Bool
    var idle: Bool = false

    var body: some View {
        let fps: Double = idle ? 30.0 : 45.0
        TimelineView(.animation(minimumInterval: 1.0 / fps)) { tl in
            Canvas { g, size in
                let t = tl.date.timeIntervalSinceReferenceDate
                let c = CGPoint(x: size.width / 2, y: size.height / 2)
                let e = Double(light.energy)
                let isWorking = light.working || phase == .thinking
                let isSpeaking = light.speaking

                // Estados do orbe (inspirado no OpenJarvis): idle teal, ouvir azul-ciano, pensar/ação anel vermelho-âmbar, falar ciano luminoso
                let coreCol: Color = muted && !isWorking ? Color.white.opacity(0.35)
                    : isWorking ? Color(red: 0.96, green: 0.36, blue: 0.24)
                    : isSpeaking ? Color(red: 0.88, green: 0.97, blue: 1.0)
                    : idle ? Color(red: 0.14, green: 0.78, blue: 0.82)
                    : Color(red: 0.28, green: 0.72, blue: 1.0)
                let ringCol: Color = muted && !isWorking ? Color.white.opacity(0.22)
                    : isWorking ? Color(red: 0.98, green: 0.28, blue: 0.20)
                    : isSpeaking ? Color(red: 0.45, green: 0.90, blue: 1.0)
                    : idle ? Color(red: 0.18, green: 0.84, blue: 0.86)
                    : Color(red: 0.36, green: 0.78, blue: 1.0)

                let base = min(size.width, size.height) * 0.28 * (1 + 0.03 * sin(t * (isWorking ? 4.2 : 1.5)))

                // 1) Halo exterior
                let glow = base * (1.75 + e * 0.85)
                g.fill(Path(ellipseIn: CGRect(x: c.x - glow, y: c.y - glow, width: glow * 2, height: glow * 2)),
                       with: .radialGradient(Gradient(colors: [coreCol.opacity(0.42 + e * 0.35), coreCol.opacity(0)]),
                                             center: c, startRadius: 0, endRadius: glow))

                // 2) Anéis orbitais elípticos inclinados (2 órbitas suaves)
                let speed = isWorking ? 2.2 : isSpeaking ? 1.5 : idle ? 0.42 : 0.95
                for orbit in 0..<2 {
                    let tilt = (orbit == 0 ? 0.48 : -0.52) + sin(t * speed * 0.4 + Double(orbit)) * 0.08
                    let rx = base * (orbit == 0 ? 1.48 : 1.36)
                    let ry = base * (orbit == 0 ? 0.56 : 0.50)
                    var p = Path()
                    p.addEllipse(in: CGRect(x: -rx, y: -ry, width: rx * 2, height: ry * 2))
                    var tr = CGAffineTransform.identity
                    tr = tr.translatedBy(x: c.x, y: c.y)
                    tr = tr.rotated(by: tilt + (orbit == 0 ? t * speed * 0.35 : -t * speed * 0.28))
                    g.stroke(p.applying(tr), with: .color(ringCol.opacity(isWorking ? 0.65 : 0.38)), lineWidth: isWorking ? 1.1 : 0.85)
                }

                // 3) Esfera escura metálica + núcleo arc-reactor
                let sphereR = base * 0.94
                g.fill(Path(ellipseIn: CGRect(x: c.x - sphereR, y: c.y - sphereR, width: sphereR * 2, height: sphereR * 2)),
                       with: .radialGradient(Gradient(colors: [Color(white: 0.14), Color(white: 0.04)]),
                                             center: CGPoint(x: c.x - sphereR * 0.2, y: c.y - sphereR * 0.2),
                                             startRadius: 0, endRadius: sphereR))
                g.stroke(Path(ellipseIn: CGRect(x: c.x - sphereR, y: c.y - sphereR, width: sphereR * 2, height: sphereR * 2)),
                         with: .color(ringCol.opacity(isWorking ? 0.88 : 0.45)), lineWidth: isWorking ? 1.35 : 0.9)

                // Segmentos do anel interno
                let segR = base * 0.58
                let segRot = t * (isWorking ? 2.6 : 0.7)
                for i in 0..<6 {
                    let a0 = segRot + Double(i) * (.pi / 3.0)
                    let a1 = a0 + .pi / 5.2
                    var arc = Path()
                    arc.addArc(center: c, radius: segR, startAngle: .radians(a0), endAngle: .radians(a1), clockwise: false)
                    g.stroke(arc, with: .color(coreCol.opacity(0.82)), lineWidth: 1.4)
                }

                // Núcleo luminoso
                let coreR = base * (0.34 + e * 0.14)
                g.fill(Path(ellipseIn: CGRect(x: c.x - coreR, y: c.y - coreR, width: coreR * 2, height: coreR * 2)),
                       with: .radialGradient(Gradient(colors: [Color.white.opacity(0.95), coreCol.opacity(0.85), coreCol.opacity(0)]),
                                             center: c, startRadius: 0, endRadius: coreR * 1.3))

                // 4) Anel externo ativo (vermelho/âmbar em execução ou pulso de voz)
                if isWorking || e > 0.04 {
                    let rr = base * (1.28 + (isWorking ? 0.16 * abs(sin(t * 3.8)) : e * 0.34))
                    g.stroke(Path(ellipseIn: CGRect(x: c.x - rr, y: c.y - rr, width: rr * 2, height: rr * 2)),
                             with: .color(ringCol.opacity(isWorking ? 0.78 : e * 0.72)), lineWidth: isWorking ? 1.5 : 1.1)
                }
            }
        }
        .frame(width: 52, height: 52)
    }
}

struct FCallCapsule: View {
    @ObservedObject var m: FarolModel
    var act: (FAct) -> Void

    var label: String {
        if m.muted { return "Micro desligado" }
        if m.light.speaking { return "A falar" }
        switch m.phase {
        case .listening: return "A ouvir"
        case .thinking: return "A pensar"
        case .answer: return AgentName.value
        }
    }

    var line: String {
        switch m.phase {
        case .listening: return m.heard.isEmpty ? (m.status.isEmpty ? "Diz, estou a ouvir." : m.status) : m.heard
        case .thinking: return m.heard
        case .answer: return m.say
        }
    }

    var tint: Color { m.phase == .thinking ? Color(red: 0.89, green: 0.74, blue: 0.42) : Color.white.opacity(0.55) }

    // 18 dez, Marco: «a câmara está a ocupar... não está a combinar». Num MacBook com entalhe a chamada SAI do entalhe:
    // preta, colada ao topo, a linha de cima à volta da câmara (estado à esquerda, tempo à direita) e a conversa por baixo.
    // A letra é a do Mac (SF Pro), em minúsculas, sem o espaçado de cartaz.
    var body: some View {
        let island = m.notchH > 0
        return VStack(alignment: .leading, spacing: 0) {
            if island {
                HStack(spacing: 0) {
                    HStack(spacing: 6) {
                        Circle().fill(m.muted ? FC.red : tint).frame(width: 6, height: 6)
                        Text(label).font(.system(size: 12, weight: .semibold)).foregroundColor(tint)
                        if m.phase == .answer, !m.status.isEmpty {
                            Text(m.status).font(.system(size: 10.5, weight: .semibold))
                                .foregroundColor(.white.opacity(0.85))
                                .padding(.horizontal, 7).padding(.vertical, 2)
                                .background(Capsule().fill(Color.white.opacity(0.12)))
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Color.clear.frame(width: m.notchW + 16)   // a câmara
                    HStack(spacing: 8) {
                        TimelineView(.periodic(from: .now, by: 1)) { c in
                            Text(c.date, format: .dateTime.hour().minute()).font(.system(size: 12, weight: .medium)).monospacedDigit()
                                .foregroundColor(.white.opacity(0.55))
                        }
                        FCallTime(start: m.callStart)
                    }
                    .frame(maxWidth: .infinity, alignment: .trailing)
                }
                .frame(height: m.notchH)
                .padding(.horizontal, 18)
            }
            HStack(spacing: 12) {
                FEye(size: 40)
                VStack(alignment: .leading, spacing: 3) {
                    if !island {
                        HStack(spacing: 8) {
                            Text(label).font(.system(size: 12, weight: .semibold)).foregroundColor(tint)
                            Spacer(minLength: 4)
                            FCallTime(start: m.callStart)
                        }
                    }
                    Text(line)
                        .font(.system(size: 15, weight: m.phase == .answer ? .regular : .medium))
                        .foregroundColor(m.phase == .listening && m.heard.isEmpty ? .white.opacity(0.45) : FC.text)
                        .lineLimit(m.phase == .answer ? 5 : 2).fixedSize(horizontal: false, vertical: true).lineSpacing(2)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                HStack(spacing: 7) {
                    FCallButton(symbol: m.muted ? "mic.slash.fill" : "mic.fill") { act(.mute) }
                    FCallButton(symbol: "phone.down.fill", red: true) { act(.hangup) }
                }
            }
            .padding(.leading, 10).padding(.trailing, 14).padding(.top, island ? 2 : 9).padding(.bottom, island ? 12 : 9)
        }
        .frame(width: island ? 540 : 520)
        .background(
            Group {
                if island {
                    NotchShape(radius: 28).fill(Color.black)
                } else {
                    RoundedRectangle(cornerRadius: 30, style: .continuous).fill(Color.black.opacity(0.94))
                        .overlay(RoundedRectangle(cornerRadius: 30, style: .continuous)
                            .strokeBorder(LinearGradient(colors: [Color.white.opacity(0.28), Color.white.opacity(0.05)], startPoint: .top, endPoint: .bottom), lineWidth: 0.8))
                }
            }
        )
    }
}

// MARK: - os cartões (WhatsApp, «Qual X?», confirmar, tempo)

struct FCardView: View {
    @ObservedObject var m: FarolModel
    var c: FCard
    var act: (FAct) -> Void

    var header: String {
        switch c.kind {
        case "choose", "weather", "briefing": return c.title
        default:
            switch c.app {
            case "whatsapp": return "WhatsApp"
            case "imessage": return "Mensagens"
            case "task": return "Claude"
            case "note": return "Memória"
            default: return c.title
            }
        }
    }

    @ViewBuilder var status: some View {
        switch c.kind {
        case "compose", "confirm":
            Text(c.title).foregroundColor(FC.green)
        case "sent":
            if !c.ok {
                Text(c.title).foregroundColor(FC.dim)
            } else if (c.app == "whatsapp" || c.app == "imessage") && m.sending {
                Text("enviando…").foregroundColor(FC.dim)
            } else if c.app == "whatsapp" || c.app == "imessage" {
                Text(c.title == "pronta" ? "pronta · carrega Enter" : "enviada ✓").foregroundColor(FC.green)
            } else if c.app == "call" {
                Text(m.calling.isEmpty ? "a ligar…" : m.calling).foregroundColor(FC.green)
            } else {
                Text(c.app == "task" ? "a trabalhar ✓" : c.app == "habit" ? c.text : c.app == "pc" ? "\(c.text) libertados ✓"
                     : c.app == "routine" ? "rotina ✓" : "guardado ✓").foregroundColor(FC.green)
            }
        default:
            EmptyView()
        }
    }

    var appIcon: String {
        switch c.app {
        case "task": return "sparkle"
        case "note": return "brain"
        case "call": return "phone.fill"
        case "imessage": return "message.fill"
        case "ask": return "questionmark"
        default: return c.kind == "weather" ? "location.fill" : "bubble.left.fill"
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 11) {
            HStack(spacing: 8) {
                FAppIcon(symbol: appIcon)
                FEye(size: 24)
                Text(header).font(.system(size: 15.5, weight: .bold)).foregroundColor(FC.text).lineLimit(1)
                Spacer(minLength: 8)
                status.font(.system(size: 12.5, weight: .semibold))
                FTopButton(symbol: "arrow.up.left.and.arrow.down.right") { act(.expand) }
                FTopButton(symbol: "xmark", circle: true) { act(.close) }
            }
            content
            footer
        }
        .padding(.horizontal, 16).padding(.vertical, 14)
        .frame(width: 500)
        .fGlass(26)
        .modifier(FGlow(on: m.phase == .listening && c.kind != "weather", radius: 26, light: m.light))
    }

    func person(_ p: FContact, _ size: CGFloat = 34) -> some View {
        HStack(spacing: 10) {
            FAvatar(c: p, size: size)
            VStack(alignment: .leading, spacing: 1) {
                Text(p.name).font(.system(size: 13.5, weight: .bold)).foregroundColor(FC.text).lineLimit(1)
                if !p.sub.isEmpty { Text(p.sub).font(.system(size: 11)).foregroundColor(FC.dim) }
            }
        }
    }

    @ViewBuilder var content: some View {
        switch c.kind {
        case "choose":
            VStack(alignment: .leading, spacing: 6) {
                if let p = c.contact { person(p, 30).padding(.bottom, 2) }
                ForEach(Array(c.options.enumerated()), id: \.offset) { i, p in
                    Button { act(.pick(i)) } label: {
                        HStack(spacing: 10) {
                            FAvatar(c: p, size: 30)
                            Text(p.name).font(.system(size: 13.5, weight: .bold)).foregroundColor(FC.text).lineLimit(1)
                            Spacer()
                            Image(systemName: "chevron.right").font(.system(size: 11, weight: .bold)).foregroundStyle(FC.chrome)
                        }
                        .padding(.horizontal, 10).frame(height: 44)
                        .fGlass(14, blur: false)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }
        case "compose":
            VStack(alignment: .leading, spacing: 8) {
                if let p = c.contact { person(p) }
                HStack(spacing: 7) {
                    Image(systemName: "mic.fill").font(.system(size: 11)).foregroundColor(FC.green.opacity(0.8))
                    TextField("", text: $m.draft, prompt: Text("fale ou digite a mensagem…").foregroundColor(FC.green.opacity(0.55)))
                        .textFieldStyle(.plain).foregroundColor(FC.text).font(.system(size: 12.5, weight: .medium))
                        .onSubmit { act(.send(m.draft)) }
                }
                .padding(.horizontal, 11).frame(height: 32)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(FC.green.opacity(0.12)))
                .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(FC.green.opacity(0.35), lineWidth: 1))
                .padding(.leading, 44)
            }
        case "confirm":
            VStack(alignment: .leading, spacing: 10) {
                if c.app == "whatsapp" || c.app == "imessage" {
                    if let p = c.contact { person(p) }
                    HStack {
                        Spacer(minLength: 40)
                        Text(c.text).font(.system(size: 13)).foregroundColor(.white)
                            .padding(.horizontal, 12).padding(.vertical, 8)
                            .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(c.app == "imessage" ? Color(red: 0.04, green: 0.52, blue: 1) : FC.waGreen))
                            .fixedSize(horizontal: false, vertical: true)
                    }
                } else if c.app == "approval" {
                    HStack(spacing: 6) {
                        Circle().fill(Color(red: 0.96, green: 0.34, blue: 0.24)).frame(width: 7, height: 7)
                        Text((c.category.isEmpty ? "SEGURANÇA" : c.category.replacingOccurrences(of: "_", with: " ").uppercased()))
                            .font(.system(size: 10, weight: .bold)).kerning(1.0)
                            .foregroundColor(Color(red: 0.98, green: 0.56, blue: 0.42))
                    }
                    Text(c.sub).font(.system(size: 13, weight: .semibold)).foregroundColor(FC.text)
                    ScrollView {
                        Text(c.text).font(.system(size: 12)).foregroundColor(FC.dim)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(8)
                            .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(Color.white.opacity(0.05)))
                    }
                    .frame(maxHeight: 96)
                } else {
                    Text(c.sub).font(.system(size: 13.5, weight: .bold)).foregroundColor(FC.text)
                    ScrollView {
                        Text(c.text).font(.system(size: 12)).foregroundColor(FC.dim)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxHeight: 120)
                }
                HStack(spacing: 8) {
                    Spacer()
                    Button { act(.pick(0)) } label: {
                        Text(c.no).font(.system(size: 12.5, weight: .bold)).foregroundColor(FC.text)
                            .padding(.horizontal, 16).frame(height: 30).fGlass(15, blur: false)
                    }.buttonStyle(.plain)
                    Button { act(.pick(1)) } label: {
                        // o «sim» aceso como as teclas ligadas do widget: cromado polido e letras escuras
                        Text(c.yes).font(.system(size: 12.5, weight: .bold)).foregroundColor(Color(white: 0.1))
                            .padding(.horizontal, 16).frame(height: 30)
                            .background(Capsule().fill(LinearGradient(colors: [Color(red: 0.98, green: 0.984, blue: 0.992),
                                                                               Color(red: 0.87, green: 0.886, blue: 0.914)],
                                                                      startPoint: .top, endPoint: .bottom)))
                            .overlay(Capsule().strokeBorder(Color.white.opacity(0.9), lineWidth: 0.5))
                    }.buttonStyle(.plain)
                }
            }
        case "sent":
            if let p = c.contact { person(p, 30) }
            if c.app == "task" || c.app == "note" {
                VStack(alignment: .leading, spacing: 2) {
                    Text(c.text).font(.system(size: 13.5, weight: .bold)).foregroundColor(FC.text)
                    if !c.sub.isEmpty { Text(c.sub).font(.system(size: 11.5)).foregroundColor(FC.dim) }
                }
            }
        case "pc":
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 10) {
                    FGauge(label: "Memória", value: c.now ?? 0)
                    FGauge(label: "CPU", value: c.max ?? 0)
                    FGauge(label: "Disco", value: c.min ?? 0)
                }
                ForEach(c.heavy, id: \.self) { h in
                    Text(h).font(.system(size: 11.5, weight: .medium)).foregroundColor(FC.dim).lineLimit(1)
                }
            }
        case "briefing":
            VStack(alignment: .leading, spacing: 9) {
                HStack(alignment: .center, spacing: 8) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(c.sub).font(.system(size: 11.5, weight: .medium)).foregroundColor(FC.dim).lineLimit(1)
                    }
                    Spacer()
                    if !c.sky.isEmpty {
                        HStack(spacing: 4) {
                            Image(systemName: FCardView.weatherSymbol(c.code)).symbolRenderingMode(.multicolor).font(.system(size: 12))
                            Text(c.sky).font(.system(size: 11.5, weight: .semibold)).foregroundColor(FC.text)
                        }
                        .padding(.horizontal, 8).padding(.vertical, 3)
                        .background(Capsule().fill(Color.white.opacity(0.08)))
                    }
                }
                // Cartão «Hoje» (agenda do dia)
                VStack(alignment: .leading, spacing: 5) {
                    if c.events.isEmpty {
                        Text("Sem eventos marcados para hoje.")
                            .font(.system(size: 12, weight: .medium)).foregroundColor(FC.dim)
                    } else {
                        ForEach(Array(c.events.prefix(4).enumerated()), id: \.offset) { idx, ev in
                            HStack(spacing: 8) {
                                RoundedRectangle(cornerRadius: 2).fill(idx == 0 ? Color(red: 0.20, green: 0.80, blue: 0.84) : Color(red: 0.92, green: 0.68, blue: 0.30))
                                    .frame(width: 3, height: 18)
                                Text(ev.time).font(.system(size: 11.5, weight: .bold)).monospacedDigit()
                                    .foregroundColor(.white.opacity(0.72)).frame(width: 54, alignment: .leading)
                                Text(ev.title).font(.system(size: 12.5, weight: .semibold)).foregroundColor(FC.text).lineLimit(1)
                                Spacer(minLength: 0)
                            }
                        }
                    }
                }
                .padding(9)
                .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.white.opacity(0.06)))
                // Estado CRM / Tarefas / Email
                VStack(alignment: .leading, spacing: 3) {
                    if !c.crmLine.isEmpty { Text(c.crmLine).font(.system(size: 11.5, weight: .medium)).foregroundColor(FC.dim).lineLimit(1) }
                    if !c.tasksLine.isEmpty { Text(c.tasksLine).font(.system(size: 11.5, weight: .medium)).foregroundColor(FC.dim).lineLimit(1) }
                    if !c.emailsLine.isEmpty { Text(c.emailsLine).font(.system(size: 11.5, weight: .medium)).foregroundColor(FC.dim).lineLimit(1) }
                }
                if !c.priority.isEmpty {
                    HStack(alignment: .top, spacing: 6) {
                        Text("PRIORIDADE").font(.system(size: 9.5, weight: .bold)).kerning(0.9)
                            .foregroundColor(Color(red: 0.20, green: 0.84, blue: 0.86))
                        Text(c.priority).font(.system(size: 12, weight: .semibold)).foregroundColor(FC.text)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.top, 2)
                }
            }
        case "weather":
            HStack(spacing: 14) {
                Image(systemName: FCardView.weatherSymbol(c.code)).symbolRenderingMode(.multicolor).font(.system(size: 30))
                VStack(alignment: .leading, spacing: 0) {
                    Text(c.now.map { "\($0)°" } ?? "—").font(.system(size: 30, weight: .bold)).foregroundColor(FC.text)
                    Text(c.sky).font(.system(size: 12, weight: .semibold)).foregroundColor(FC.dim)
                }
                Spacer()
                VStack(alignment: .trailing, spacing: 4) {
                    Text("↑ \(c.max.map(String.init) ?? "—")°   ↓ \(c.min.map(String.init) ?? "—")°")
                        .font(.system(size: 13, weight: .bold)).foregroundColor(FC.text)
                    Text("chuva \(c.rain ?? 0)%").font(.system(size: 12, weight: .semibold)).foregroundColor(.white.opacity(0.62))
                }
            }
        default:
            if !m.say.isEmpty { Text(m.say).font(.system(size: 13)).foregroundColor(FC.text) }
        }
    }

    @ViewBuilder var footer: some View {
        if m.phase == .listening {
            HStack(spacing: 8) {
                FDots(count: 5)
                Text(m.heard.isEmpty ? "ouvindo… pode falar" : m.heard)
                    .font(.system(size: 12.5, weight: .semibold)).foregroundColor(FC.green).lineLimit(2)
            }
        } else if m.phase == .thinking {
            HStack(spacing: 8) {
                FDots()
                Text(m.heard).font(.system(size: 12.5, weight: .semibold)).foregroundColor(FC.green).lineLimit(2)
            }
        }
    }

    /// Códigos WMO do Open-Meteo para os símbolos do Mac.
    static func weatherSymbol(_ code: Int) -> String {
        switch code {
        case 0: return "sun.max.fill"
        case 1, 2: return "cloud.sun.fill"
        case 3: return "cloud.fill"
        case 45, 48: return "cloud.fog.fill"
        case 51...57: return "cloud.drizzle.fill"
        case 61...67, 80...82: return "cloud.rain.fill"
        case 71...77, 85, 86: return "cloud.snow.fill"
        case 95...99: return "cloud.bolt.rain.fill"
        default: return "cloud.sun.fill"
        }
    }
}

// MARK: - a música a tocar (o cartão «Highway to Hell» do vídeo)

struct FNowPlaying: View {
    var c: FCard
    var act: (FAct) -> Void
    var body: some View {
        TimelineView(.periodic(from: .now, by: 0.25)) { t in
            let pos = c.position + t.date.timeIntervalSince(c.since)
            let s = t.date.timeIntervalSinceReferenceDate
            HStack(spacing: 12) {
                Group {
                    if let art = c.art {
                        Image(nsImage: art).resizable().scaledToFill()
                    } else {
                        ZStack { Color.white.opacity(0.1); Image(systemName: "music.note").foregroundColor(FC.dim) }
                    }
                }
                .frame(width: 48, height: 48).clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.white.opacity(0.25), lineWidth: 0.5))
                VStack(alignment: .leading, spacing: 3) {
                    Text(c.title).font(.system(size: 15, weight: .bold)).foregroundColor(FC.text).lineLimit(1)
                    Text(c.sub).font(.system(size: 12, weight: .medium)).foregroundColor(FC.dim).lineLimit(1)
                    GeometryReader { g in
                        ZStack(alignment: .leading) {
                            Capsule().fill(Color.white.opacity(0.13))
                            Capsule().fill(FC.green)
                                .frame(width: c.duration > 0 ? g.size.width * Swift.min(1, pos / c.duration) : 0)
                        }
                    }
                    .frame(height: 3).padding(.top, 4)
                }
                FWave(levels: (0..<4).map { i in 0.3 + 0.6 * abs(sin(s * 3.1 + Double(i) * 1.3)) }, color: FC.green)
                    .frame(width: 22)
            }
        }
        .padding(.horizontal, 14).padding(.vertical, 11)
        .frame(width: 360)
        .fGlass(22)
        .modifier(FGlow(on: true, radius: 22))
        .onTapGesture { act(.close) }
    }
}

struct FHitKey: PreferenceKey {
    static let defaultValue = CGRect.zero
    static func reduce(value: inout CGRect, nextValue: () -> CGRect) { value = value.union(nextValue()) }
}

struct FarolRoot: View {
    @ObservedObject var m: FarolModel
    var act: (FAct) -> Void

    var body: some View {
        VStack(spacing: 0) {
            Group {
                if let c = m.card, c.kind == "nowplaying" {
                    FNowPlaying(c: c, act: act)
                } else if let c = m.card {
                    FCardView(m: m, c: c, act: act)
                } else if m.inCall {
                    FCallCapsule(m: m, act: act)
                } else {
                    FPill(m: m, act: act)
                }
            }
            .background(GeometryReader { g in Color.clear.preference(key: FHitKey.self, value: g.frame(in: .global)) })
            .shadow(color: .black.opacity(0.35), radius: 18, y: 9)
            .transition(.scale(scale: 0.9, anchor: .top).combined(with: .opacity))
            Spacer(minLength: 0)
        }
        // a chamada num MacBook com entalhe cola ao topo (sai da câmara); o resto fica logo por baixo do entalhe
        .padding(.top, m.notchH > 0 ? (m.inCall && m.card == nil ? 0 : m.notchH + 8) : 14)
        .frame(width: FarolPanel.size.width, height: FarolPanel.size.height, alignment: .top)
        .animation(.spring(response: 0.36, dampingFraction: 0.82), value: m.shape)
        .onPreferenceChange(FHitKey.self) { r in m.hit = r }
    }
}

final class FarolPanel: NSPanel {
    static let size = NSSize(width: 640, height: 470)
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}

// MARK: - os ouvidos: português no próprio Mac

/// 16 Dez, David: «se eu falar por cima para corrigir que ele me ouça e se cale logo». O microfone fica aberto enquanto o
/// Farol pensa e fala, e a voz do Duarte toca pelo mesmo motor: o Mac tira-a do que o microfone ouve (cancelamento de
/// eco), e o que sobra é ele a falar.
final class FarolEar {
    let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "pt-PT"))
    let engine = AVAudioEngine()
    let player = AVAudioPlayerNode()
    let voiceFormat = AVAudioFormat(standardFormatWithSampleRate: 24000, channels: 1)!   // o MP3 do Duarte
    var request: SFSpeechAudioBufferRecognitionRequest?
    var task: SFSpeechRecognitionTask?
    let lock = NSLock()
    var feed: SFSpeechAudioBufferRecognitionRequest?   // para onde o microfone manda o som (lido no fio do áudio)
    var session = 0   // o motor
    var round = 0     // a frase que o reconhecimento está a escrever
    var tapped = false
    var ready = false
    var echoFree = false   // o cancelamento de eco ligou
    var onText: ((String) -> Void)?
    var onLevel: ((Float) -> Void)?
    var onPitch: ((Float) -> Void)?
    var onVoice: ((Float) -> Void)?   // o volume do que o Farol está a dizer (a onda mexe com ele)
    var running: Bool { request != nil }

    /// Uma vez, já com a autorização do microfone (tocar no inputNode antes disso faz o Mac pedir o microfone).
    private func setUp() {
        guard !ready else { return }
        ready = true
        let input = engine.inputNode
        do {
            // `defaults write pt.amg.agente FarolSemEco -bool true` desliga-o (testes com o `say`, que ele apagaria)
            if UserDefaults.standard.bool(forKey: "FarolSemEco") { throw NSError(domain: "desligado nas definições", code: 0) }
            try input.setVoiceProcessingEnabled(true)
            // a música que ele tem a tocar quase não baixa enquanto a pílula ouve
            if #available(macOS 14.0, *) {
                input.voiceProcessingOtherAudioDuckingConfiguration = .init(enableAdvancedDucking: false, duckingLevel: .min)
            }
            echoFree = true
            flog("ouvido: cancelamento de eco ligado, microfone \(input.outputFormat(forBus: 0))")
        } catch {
            flog("ouvido: sem cancelamento de eco (\(error.localizedDescription))")
        }
        engine.attach(player)
        engine.connect(player, to: engine.mainMixerNode, format: voiceFormat)
        player.installTap(onBus: 0, bufferSize: 1024, format: nil) { [weak self] buf, _ in
            let rms = buf.jRMS()
            DispatchQueue.main.async { self?.onVoice?(rms) }
        }
    }

    func start() throws {
        stop()
        setUp()
        session += 1
        let mine = session
        tapInput(mine)
        // 18 dez: neste Mac o eco cancelado só arranca com a saída em mono; a 1.ª tentativa falhada custava ~0,8 s por
        // chamada. Depois de uma vez, vai direto à que funciona.
        let monoKey = "farol.ear.monoOut"
        if echoFree, UserDefaults.standard.bool(forKey: monoKey) {
            let hw = engine.outputNode.outputFormat(forBus: 0)
            engine.connect(engine.mainMixerNode, to: engine.outputNode,
                           format: AVAudioFormat(standardFormatWithSampleRate: hw.sampleRate > 0 ? hw.sampleRate : 48000, channels: 1))
        }
        do {
            try run()
        } catch where echoFree {
            flog("ouvido: com eco cancelado não arrancou (\(error.localizedDescription)); tento a saída noutro formato")
            engine.stop()
            let hw = engine.outputNode.outputFormat(forBus: 0)
            flog("ouvido: saída \(hw)")
            engine.connect(engine.mainMixerNode, to: engine.outputNode,
                           format: AVAudioFormat(standardFormatWithSampleRate: hw.sampleRate > 0 ? hw.sampleRate : 48000, channels: 1))
            do {
                try run()
                UserDefaults.standard.set(true, forKey: monoKey)
                flog("ouvido: arrancou com a saída em mono")
            } catch {
                // sem o cancelamento de eco: ouve na mesma (o eco do Farol sai pelas palavras, em interrupts)
                flog("ouvido: sem cancelamento de eco (\(error.localizedDescription))")
                engine.stop()
                engine.inputNode.removeTap(onBus: 0)
                try? engine.inputNode.setVoiceProcessingEnabled(false)
                echoFree = false
                engine.connect(engine.mainMixerNode, to: engine.outputNode, format: nil)
                tapInput(mine)
                try run()
            }
        }
        fresh()
    }

    private func run() throws {
        engine.prepare()
        try engine.start()
    }

    private func tapInput(_ mine: Int) {
        let input = engine.inputNode
        let fmt = input.outputFormat(forBus: 0)
        // com o cancelamento de eco alguns Macs dão vários canais ao microfone: o reconhecimento quer um
        let mono = fmt.channelCount > 1 ? AVAudioFormat(standardFormatWithSampleRate: fmt.sampleRate, channels: 1) : nil
        input.installTap(onBus: 0, bufferSize: 1024, format: fmt) { [weak self] buf, _ in
            guard let self else { return }
            let one = mono.flatMap { buf.jFirst($0) } ?? buf
            self.lock.lock()
            let r = self.feed
            self.keep(one)
            self.lock.unlock()
            r?.append(one)
            let rms = one.jRMS()
            self.peak = max(self.peak, rms)   // para o registo: o microfone apanhou alguma coisa?
            // o tom só quando há voz (a luz muda de cor com ele); fPitch está em farol_wake.swift
            let hz = rms > 0.012 ? one.fPitch() : nil
            DispatchQueue.main.async {
                guard self.session == mine else { return }
                self.onLevel?(rms)
                if let hz { self.onPitch?(hz) }
            }
        }
        tapped = true
    }

    /// Uma frase nova (o que já ouviu fica para trás) sem largar o microfone nem calar a voz que está a tocar.
    var peak: Float = 0
    private var tape: [Int16] = []   // o som da frase, a 16 kHz, para o Whisper (protegido por `lock`)
    private(set) var lastText = ""
    /// O que o reconhecimento já fechou nesta frase: no próprio Mac ele recomeça o texto depois de cada pausa, e sem
    /// isto uma frase comprida chegava só com o fim.
    private var committed = ""

    /// Só com o `lock`: junta um pedaço à fita, a 16 kHz (no máximo 4 minutos).
    func keep(_ buf: AVAudioPCMBuffer) {
        guard let x = buf.floatChannelData?[0], tape.count < 16000 * 240 else { return }
        let step = buf.format.sampleRate / 16000
        var i = 0.0
        while i < Double(buf.frameLength) {
            let a = Int(i), b = Swift.min(Int(i + step), Int(buf.frameLength))
            var sum: Float = 0
            for k in a..<Swift.max(b, a + 1) { sum += x[k] }
            tape.append(Int16(Swift.max(-1, Swift.min(1, sum / Float(Swift.max(b - a, 1)))) * 32767))
            i += step
        }
    }

    /// A frase em WAV (16 bits, mono, 16 kHz); nil se não há som que chegue.
    func wav() -> Data? {
        lock.lock()
        let s = tape
        lock.unlock()
        guard s.count > 4000 else { return nil }
        var d = Data("RIFF".utf8)
        func put<T: FixedWidthInteger>(_ v: T) { withUnsafeBytes(of: v.littleEndian) { d.append(contentsOf: $0) } }
        put(UInt32(36 + s.count * 2)); d.append(contentsOf: Array("WAVEfmt ".utf8))
        put(UInt32(16)); put(UInt16(1)); put(UInt16(1)); put(UInt32(16000)); put(UInt32(32000)); put(UInt16(2)); put(UInt16(16))
        d.append(contentsOf: Array("data".utf8)); put(UInt32(s.count * 2))
        s.withUnsafeBytes { d.append(contentsOf: $0) }
        return d
    }

    func fresh() {
        lock.lock()
        tape = []
        lock.unlock()
        committed = ""
        lastText = ""
        listenOn()
    }

    /// Um pedido novo ao reconhecimento, sem perder o que já ouviu.
    private func listenOn() {
        round += 1
        let mine = round
        let r = SFSpeechAudioBufferRecognitionRequest()
        r.shouldReportPartialResults = true
        r.addsPunctuation = false   // 17 dez, Marco: o que ele diz aparece como o disse, sem corretor
        if recognizer?.supportsOnDeviceRecognition == true { r.requiresOnDeviceRecognition = true }
        lock.lock()
        let old = feed
        feed = r
        lock.unlock()
        old?.endAudio()
        task?.cancel()
        request = r
        task = recognizer?.recognitionTask(with: r) { [weak self] res, err in
            let text = res?.bestTranscription.formattedString ?? ""
            let closed = res?.speechRecognitionMetadata != nil
            let over = res?.isFinal ?? false
            let code = (err as NSError?)?.code
            DispatchQueue.main.async {
                guard let self, self.round == mine else { return }
                if res != nil {
                    // se o texto novo já traz o que estava fechado, não se junta outra vez
                    let again = !self.committed.isEmpty && text.lowercased().hasPrefix(self.committed.lowercased())
                    let full = again ? text : [self.committed, text].filter { !$0.isEmpty }.joined(separator: " ")
                    if closed { self.committed = full }
                    if !full.isEmpty { self.lastText = full; self.onText?(full) }
                }
                // o pedido acabou sozinho e ele ainda está a falar: abre outro e continua
                if over || code != nil {
                    if let code, res == nil { flog("ouvido: reconhecimento parou (\(code))") }
                    self.committed = self.lastText
                    DispatchQueue.main.asyncAfter(deadline: .now() + (over ? 0 : 0.5)) {
                        if self.round == mine && self.request != nil { self.listenOn() }
                    }
                }
            }
        }
    }

    /// Um pedaço da voz, a seguir ao que já está a tocar; `done` quando se acabou de ouvir. false: o motor não está
    /// a correr ou o MP3 não se leu (quem chama toca-o de outra maneira).
    func play(_ data: Data, _ done: @escaping () -> Void) -> Bool {
        guard ready, engine.isRunning, let buf = Self.pcm(data, voiceFormat) else { return false }
        player.scheduleBuffer(buf, completionCallbackType: .dataPlayedBack) { _ in DispatchQueue.main.async(execute: done) }
        if !player.isPlaying { player.play() }
        return true
    }

    /// Cala a voz que está a tocar (o microfone continua).
    func hush() {
        if ready { player.stop() }
    }

    func stop() {
        session += 1
        round += 1
        hush()
        if engine.isRunning { engine.stop() }
        // só se o microfone já foi aberto: tocar no inputNode antes disso faz o Mac pedir o microfone (e bloqueia a app)
        if tapped { engine.inputNode.removeTap(onBus: 0); tapped = false }
        lock.lock()
        let old = feed
        feed = nil
        lock.unlock()
        old?.endAudio()
        task?.cancel()
        request = nil
        task = nil
    }

    /// O MP3 do Hub em som pronto a tocar, no formato do leitor.
    static func pcm(_ data: Data, _ fmt: AVAudioFormat) -> AVAudioPCMBuffer? {
        let url = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("farol-\(UUID().uuidString).mp3")
        defer { try? FileManager.default.removeItem(at: url) }
        guard (try? data.write(to: url)) != nil, let f = try? AVAudioFile(forReading: url), f.length > 0,
              let b = AVAudioPCMBuffer(pcmFormat: f.processingFormat, frameCapacity: AVAudioFrameCount(f.length)),
              (try? f.read(into: b)) != nil else { return nil }
        if f.processingFormat == fmt { return b }
        guard let c = AVAudioConverter(from: f.processingFormat, to: fmt),
              let out = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity:
                AVAudioFrameCount(Double(b.frameLength) * fmt.sampleRate / f.processingFormat.sampleRate) + 4096) else { return nil }
        var given = false
        var err: NSError?
        c.convert(to: out, error: &err) { _, st in
            if given { st.pointee = .endOfStream; return nil }
            given = true
            st.pointee = .haveData
            return b
        }
        return err == nil && out.frameLength > 0 ? out : nil
    }
}

extension AVAudioPCMBuffer {
    /// Só o primeiro canal, num buffer à parte com o formato `fmt` (mono, mesma frequência).
    func jFirst(_ fmt: AVAudioFormat) -> AVAudioPCMBuffer? {
        guard let src = floatChannelData?[0], let out = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: frameLength),
              let dst = out.floatChannelData?[0] else { return nil }
        let stride = format.isInterleaved ? Int(format.channelCount) : 1
        let n = Int(frameLength)
        for i in 0..<n { dst[i] = src[i * stride] }
        out.frameLength = frameLength
        return out
    }
}

// MARK: - o Farol

final class Farol: NSObject, AVSpeechSynthesizerDelegate, AVAudioPlayerDelegate {
    static let shared = Farol()

    let m = FarolModel()
    let ear = FarolEar()
    let voice = AVSpeechSynthesizer()
    var mouth: AVAudioPlayer?       // a voz do Duarte a tocar
    var speakTurn = 0          // cada fala nova invalida a que ainda vinha a caminho do Hub
    var mouthTimer: Timer?
    var panel: FarolPanel?
    var token: String?
    var listenAfter = false
    var hideLater: DispatchWorkItem?
    var tick: Timer?
    var mouse: Timer?
    var startedAt = Date()
    var lastHeard = Date()
    var escKey: EventHotKeyRef?
    /// O teclado é dele (17 Dez, Marco: «nunca rouba o teclado nem o rato enquanto eu escrevo»): o que abre janelas ou
    /// mexe no rato e nas teclas espera que ele pare de escrever.
    var lastKey = Date.distantPast
    var waiting: [(action: [String: Any], since: Date)] = []
    var waitTimer: Timer?
    static let steals: Set<String> = ["open", "open_app", "open_url", "search", "youtube", "play", "hub", "mail", "keys",
                                      "click", "type", "media", "fullscreen", "quit_app", "hide", "scroll"]

    var typing: Bool {
        if AXIsProcessTrusted() { return Date().timeIntervalSince(lastKey) < 3 }
        return CGEventSource.secondsSinceLastEventType(.hidSystemState, eventType: .keyDown) < 3
    }

    func holdBack(_ a: [String: Any]) {
        waiting.append((a, Date()))
        guard waitTimer == nil else { return }
        waitTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] t in
            guard let self else { t.invalidate(); return }
            if let first = self.waiting.first, Date().timeIntervalSince(first.since) > 60 {
                self.waiting = []
                self.handsReport(false, "Não fiz: estavas a escrever e não quis tirar-te o teclado.")
            } else if !self.typing, !self.waiting.isEmpty {
                var a = self.waiting.removeFirst().action
                a["free"] = true
                _ = self.run(a)
            }
            if self.waiting.isEmpty { t.invalidate(); self.waitTimer = nil }
        }
    }
    var turn = 0
    var cardComing = false    // a música: o cartão chega daqui a meio segundo, não fechar antes
    var playing = ""          // «Thunderstruck — AC/DC», para o cérebro saber o que está a tocar
    /// Em conversa: depois de cada ordem volta a ouvir, até ele dizer «obrigado», «é tudo», «podes ir»… (16 Dez, David:
    /// «quero que ele só pare de me ouvir quando eu disser, porque às vezes tenho tarefas seguidas para lhe pedir»).
    var conversing = false
    /// Quanto espera que ele comece a falar: 12 s ao abrir, 40 s entre ordens de uma conversa.
    var listenLimit = 12.0
    /// Falar por cima (16 Dez): o microfone fica aberto enquanto pensa e fala. Se ele continua a frase enquanto o Farol
    /// pensa, junta-se ao que já tinha dito (`heardBase`) e a pergunta a meio vai como `redo`; se fala por cima da
    /// resposta, o Farol cala-se e a pergunta seguinte vai com `cut`.
    var barge = false
    var heardBase = ""
    var written: Written?   // o que o Whisper está a escrever desta frase
    var redoNext = ""
    var cutNext = false
    var lastLoud = Date.distantPast
    var lastWarm = Date.distantPast
    /// A falar (ou a voz a caminho do Hub). `talkText`: o que está a dizer; o que o microfone ouvir disto é eco.
    var talking = false
    var talkText = ""
    /// A resposta em pedaços: a primeira frase toca enquanto as outras ainda vêm do Hub.
    var pieces: [String] = []
    var got: [Int: Data] = [:]
    var failed: Set<Int> = []
    var nextPiece = 0
    var donePieces = 0
    var viaEar = false
    var askedAt = Date()
    let home = NSHomeDirectory() + "/.team-agent/farol"

    override init() {
        super.init()
        voice.delegate = self
        ear.onText = { [weak self] t in self?.heardText(t) }
        ear.onLevel = { [weak self] rms in self?.level(rms) }
        ear.onPitch = { [weak self] hz in self?.pitch(hz) }
        ear.onVoice = { [weak self] rms in
            guard let self, self.talking, self.viaEar else { return }
            self.wave(rms / 9)
        }
        // as mãos contam o que não conseguiram («Não encontrei «X» no ecrã.») na pílula, sem voz
        FarolHands.shared.say = { [weak self] t in
            guard let self else { return }
            if FarolJob.shared.active { self.m.status = t; return }
            self.m.say = t
            self.m.status = ""
            self.m.card = nil
            self.m.phase = .answer
            self.show()
            self.hide(after: 3)
        }
        FarolHands.shared.report = { [weak self] ok, t in self?.handsReport(ok, t) }
    }

    /// Arranca com a app: contactos do WhatsApp para o Hub e o correio do telemóvel (o que o telemóvel manda fazer no Mac).
    func boot() {
        Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in
            guard let self else { return }
            self.shareTicks += 1
            // A falar, o nível da voz vai para o painel 10 vezes por segundo; no resto, a cada 0,4 s.
            if self.m.light.speaking || self.shareTicks % 4 == 0 { self.shareCall() }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 25) { [weak self] in self?.syncContacts() }
        Timer.scheduledTimer(withTimeInterval: 6 * 3600, repeats: true) { [weak self] _ in self?.syncContacts() }
        Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in self?.pollQueue() }
        NSEvent.addGlobalMonitorForEvents(matching: .keyDown) { [weak self] e in   // as teclas dele, não as das mãos
            if e.cgEvent?.getIntegerValueField(.eventSourceUserData) != FarolHands.mark { self?.lastKey = Date() }
        }
        // a palavra «Farol» (farol_wake.swift): começa a vigiar uns segundos depois de a app abrir
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { FarolWake.shared.resume() }
        // Skydive (farol_sky.swift): os sons com truque e o calendário para o Hub
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { [weak self] in self?.loadTricks() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 30) { FarolCalendar.shared.start() }
    }

    // MARK: botão

    /// ⌥J ou o botão: abre a ouvir; carregar outra vez enquanto ouve manda já o que ouviu.
    func toggle() {
        if m.inCall { hangUp() } else { startCall() }
    }

    var inCall: Bool { m.inCall }

    /// Ligar ao Farol: ele atende, e a conversa fica aberta (sempre a ouvir, sem tempo limite) até desligares:
    /// o botão vermelho, ⌥J, Esc, ou «tchau» / «é tudo» / «podes ir».
    func startCall(firstAsk: String? = nil) {
        hideLater?.cancel()
        stopAll()
        m.inCall = true
        m.muted = false
        m.callStart = Date()
        m.card = nil
        m.heard = ""
        m.status = ""
        m.draft = ""
        conversing = true
        m.say = ""
        m.phase = .listening
        show()
        warmUp()
        refreshPlaying()
        askedAt = Date()
        flog("chamada: ligada")
        // o microfone abre já, e a saudação toca por ele: ouve desde o primeiro segundo e pode ser interrompido
        FarolWake.shared.drop()
        if Self.micOK && !ear.running {
            do { try ear.start() } catch { flog("microfone: \(error)") }   // sem ele aqui, o listen() tenta outra vez e diz porquê
        }
        // 18 Dez, Marco: «quero que comece logo com as horas... não com bom dia com esta voz irritante». Atende calado:
        // abre o painel (as horas em grande, a empresa à volta) e fica a ouvir. O ponto da situação só se lho pedires.
        // Atende calado e já a ouvir; o ecrã inteiro (FarolHUD) só se lho pedires («modo Farol», «bom dia»):
        // por cima de tudo tapava o que as mãos dele vão clicar.
        flog("chamada: aberta, a ouvir")
        if let q = firstAsk, !q.isEmpty { ask(q, byVoice: true) } else { listen(fresh: false) }
    }

    /// O que se diz em voz alta de um aviso: sem links, ids de sessões nem hashes de commits (18 dez, Marco: «prompts de merda»).
    static func plain(_ t: String) -> String {
        var s = t.replacingOccurrences(of: #"\[([^\]]+)\]\([^)]*\)"#, with: "$1", options: .regularExpression)
        s = s.replacingOccurrences(of: #"\s*\([^)]*\)"#, with: "", options: .regularExpression)
        s = s.replacingOccurrences(of: #"\b(?=[a-f]*[0-9])[0-9a-f]{7,40}\b"#, with: "", options: .regularExpression)
        s = s.replacingOccurrences(of: #"https?://\S+"#, with: "", options: .regularExpression)
        return s.replacingOccurrences(of: #"\s{2,}"#, with: " ", options: .regularExpression).trimmingCharacters(in: .whitespaces)
    }

    func hangUp() {
        guard m.inCall else { close(); return }
        flog("ouvido: pico do microfone \(String(format: "%.3f", ear.peak)), ouvi «\(ear.lastText.prefix(80))»")
        ear.peak = 0
        flog("chamada: desligada (\(Int(Date().timeIntervalSince(m.callStart))) s)")
        close()
    }

    /// O que a barra de chamada do widget mostra (widget/team_widget/ui/call_bar.py): escrito quando muda, e de 3 em 3 s
    /// enquanto há chamada, para o widget saber que a app continua viva.
    var shared = ""
    var sharedAt = Date.distantPast
    var shareTicks = 0
    func shareCall() {
        // chamada esquecida (aberta com «Farol» e ninguém fala há 90 s): desliga-se sozinha, o micro não fica aberto
        if m.inCall, m.phase == .listening, m.heard.isEmpty, !m.light.speaking,
           Date().timeIntervalSince(lastHeard) > 90, Date().timeIntervalSince(m.callStart) > 90 {
            flog("chamada: 90 s calado, desliguei")
            hangUp()
        }
        let state: [String: Any] = ["inCall": m.inCall, "muted": m.muted, "phase": "\(m.phase)",
                                    "heard": String(m.heard.suffix(160)), "say": String(m.say.prefix(160)),
                                    "speaking": m.light.speaking, "preparing": m.light.preparing,
                                    "working": m.light.working, "level": Double((m.light.energy * 100).rounded() / 100),
                                    "visible": m.light.visible,
                                    "since": m.inCall ? Int(m.callStart.timeIntervalSince1970) : 0]
        guard let d = try? JSONSerialization.data(withJSONObject: state, options: .sortedKeys),
              let line = String(data: d, encoding: .utf8),
              line != shared || ((m.inCall || m.light.visible || m.light.working || m.light.speaking || m.phase == .thinking)
                               && Date().timeIntervalSince(sharedAt) > 3) else { return }
        shared = line
        sharedAt = Date()
        var out = state
        out["at"] = Int(sharedAt.timeIntervalSince1970)
        let url = URL(fileURLWithPath: NSHomeDirectory() + "/.team-agent/farol/call.json")
        try? (try? JSONSerialization.data(withJSONObject: out))?.write(to: url, options: .atomic)
    }

    func toggleMute() {
        m.muted.toggle()
        if m.muted {
            // Silenciar só cala a voz e o microfone. O pedido em curso, as ações e a fila seguem.
            // A fase não volta a «a ouvir» se estava a pensar ou a responder: o texto e o cartão ficam.
            tick?.invalidate()
            ear.stop()
            barge = false
            hushOutput()
            if m.phase == .listening {
                m.heard = ""
                m.status = "Em silêncio"
            } else if m.status.isEmpty {
                m.status = "Em silêncio"
            }
        } else {
            if m.status == "Em silêncio" { m.status = "" }
            // Se ainda está a pensar ou a mostrar a resposta, não recomeça a ouvir por cima.
            if m.phase == .listening { listen(fresh: false) }
        }
    }

    /// Cala só o que está a sair pelos altifalantes, sem cancelar o pedido.
    func hushOutput() {
        speakTurn += 1
        mouthTimer?.invalidate()
        mouth?.stop()
        mouth = nil
        ear.hush()
        voice.stopSpeaking(at: .immediate)
        talking = false
        m.light.speaking = false
        m.light.preparing = false
        unduck()
    }

    var isOpen: Bool { panel?.isVisible == true && (panel?.alphaValue ?? 0) > 0.01 }

    func act(_ a: FAct) {
        switch a {
        case .hangup:
            hangUp()
        case .mute:
            toggleMute()
        case .close:
            if m.inCall { hangUp() } else { close() }
        case .cancel:
            if m.inCall { hangUp(); return }
            if m.phase == .listening && m.card == nil { close() } else { stopAll(); m.phase = .answer; m.say = "Ok."; hide(after: 0.8) }
        case .expand:
            (NSApp.delegate as? AppDelegate)?.openHub("farol")
            close()
        case .pick(let i):
            ask("", pick: i)
        case .send(let text):
            let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
            if !t.isEmpty { ask(t) }
        }
    }

    // MARK: ouvir

    func listen(fresh: Bool) {
        FarolWake.shared.drop()   // ⌥J enquanto a palavra «Farol» apanhava a frase: fica o ⌥J
        hideLater?.cancel()
        shutUp()
        listenAfter = false
        if fresh { m.card = nil; m.say = ""; m.status = ""; conversing = true }
        listenLimit = fresh ? 12 : 40
        heardBase = ""
        m.heard = ""
        m.draft = ""
        m.phase = .listening
        m.light.energy = 0
        show()
        if m.muted { m.status = "Em silêncio"; return }
        flog("ouvido: à escuta")
        refreshPlaying()
        warmUp()
        if ear.running { ear.fresh(); watch(); return }   // a conversa segue: o microfone já está aberto
        allowed { [weak self] ok, why in
            guard let self else { return }
            guard ok else { flog("sem permissão: \(why.prefix(40))"); self.problem(why); return }
            do {
                try self.ear.start()
            } catch {
                flog("microfone: \(error)")
                self.problem("Não consegui abrir o microfone (\(error.localizedDescription)). Podes escrever aqui.")
                return
            }
            self.watch()
        }
    }

    /// Vê 20 vezes por segundo se ele já acabou de falar.
    func watch() {
        startedAt = Date()
        lastHeard = Date()
        tick?.invalidate()
        tick = Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { [weak self] _ in self?.watchSilence() }
    }

    /// O Hub deixa já um cérebro arrancado e a linha da voz aberta, para a primeira resposta não esperar por eles.
    func warmUp() {
        guard Date().timeIntervalSince(lastWarm) > 20 else { return }
        lastWarm = Date()
        call("api/farol/warm", [:], timeout: 5) { _ in }
    }

    static var micOK: Bool {
        SFSpeechRecognizer.authorizationStatus() == .authorized && AVCaptureDevice.authorizationStatus(for: .audio) == .authorized
    }

    /// Microfone e reconhecimento de fala: pede uma vez; se foram recusados, diz onde se ligam.
    func allowed(_ done: @escaping (Bool, String) -> Void) {
        let main: (Bool, String) -> Void = { ok, why in DispatchQueue.main.async { done(ok, why) } }
        SFSpeechRecognizer.requestAuthorization { st in
            guard st == .authorized else {
                main(false, "Preciso de autorização para reconhecer a fala: Definições › Privacidade › Reconhecimento de fala › Agente AMG.")
                return
            }
            AVCaptureDevice.requestAccess(for: .audio) { ok in
                main(ok, "Preciso do microfone: Definições › Privacidade › Microfone › Agente AMG. Entretanto podes escrever aqui.")
            }
        }
    }

    /// «Farol…»: a pílula abre a ouvir, mas quem ouve a frase é ainda a palavra (farol_wake.swift), para não a cortar.
    func wakeOpened() {
        hideLater?.cancel()
        shutUp()
        listenAfter = false
        conversing = true
        m.card = nil
        m.say = ""
        m.status = ""
        m.heard = ""
        m.draft = ""
        m.phase = .listening
        m.light.energy = 0
        show()
        refreshPlaying()
        warmUp()
    }

    func wakeHeard(_ rest: String) {
        guard m.phase == .listening, !ear.running else { return }
        m.heard = rest
    }

    func heardText(_ t: String) {
        let clean = t.trimmingCharacters(in: .whitespaces)
        switch m.phase {
        case .listening:
            let full = [heardBase, clean].filter { !$0.isEmpty }.joined(separator: " ")
            // começou a falar: lê já o ecrã que ele está a ver, para o pedido seguir sem esperar
            if m.heard.isEmpty && !full.isEmpty { FarolHands.shared.screen(fresh: 1.5) { _ in } }
            if full != m.heard { m.heard = full; lastHeard = Date() }
            // «para!» enquanto a página desce sozinha: pára já, sem esperar pelo silêncio nem pelo Hub
            if FarolHands.shared.scrolling && FarolHands.isStop(clean) { stopScroll() }
        case .thinking:
            // ainda não tinha acabado: continuou a falar enquanto o Farol pensava. Junta e continua a ouvir; a resposta
            // que vinha a caminho deixa de contar
            guard barge, interrupts(clean, echo: "") else { return }
            flog("continuou a falar: «\(clean.prefix(30))»")
            redoNext = m.heard
            turn += 1
            backToListening(base: m.heard, heard: clean)
        case .answer:
            // falou por cima: cala-se já e ouve-o até ao fim
            guard barge, talking, interrupts(clean, echo: talkText) else { return }
            flog("falou por cima: «\(clean.prefix(30))»")
            cutNext = true
            shutUp()
            turn += 1
            backToListening(base: "", heard: clean)
        }
    }

    func backToListening(base: String, heard: String) {
        hideLater?.cancel()
        listenAfter = false
        listenLimit = 40
        heardBase = base
        m.heard = [base, heard].filter { !$0.isEmpty }.joined(separator: " ")
        m.draft = ""
        m.phase = .listening
        show()
        watch()
    }

    /// Palavras que, ditas por cima, querem dizer «espera» mesmo sozinhas.
    static let stops: Set<String> = ["para", "espera", "calma", "nao", "cala", "chega", "stop", "farol", "olha", "ouve", "pronto"]

    static func words(_ s: String) -> [String] {
        s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "pt_PT")).lowercased()
            .split { !$0.isLetter }.map(String.init)
    }

    /// É ele a falar, e não o eco do Farol, a música ou um barulho: a voz soou há pouco e há palavras que o Farol não
    /// está a dizer (duas, ou uma das de «espera»; três com música a tocar). Com o eco cancelado o som que chega já vem
    /// limpo e mais baixo, por isso aí não se olha ao volume.
    func interrupts(_ text: String, echo: String) -> Bool {
        let w = Self.words(text)
        guard !w.isEmpty, ear.echoFree || Date().timeIntervalSince(lastLoud) < 1.2 else { return false }
        let said = Set(Self.words(echo))
        let new = w.filter { !said.contains($0) }
        if new.contains(where: Self.stops.contains) { return true }
        if echo.isEmpty && playing.isEmpty && new.count == 1 && new[0].count >= 4 { return true }
        return new.count >= (playing.isEmpty ? 2 : 3)
    }

    func stopScroll() {
        FarolHands.shared.stop()
        tick?.invalidate()
        ear.stop()
        turn += 1
        m.status = ""
        m.heard = ""
        m.say = "Parei"
        m.phase = .answer
        show()
        hide(after: 1.0)
    }

    /// O barulho de fundo: desce logo para o mais baixo que ouviu e sobe devagar (~10 s), para «há voz» ser um som bem
    /// acima dele, alto ou baixo que esteja o microfone (com o eco cancelado chega tudo mais baixo).
    var hum: Float = 0.01
    /// O microfone.
    func level(_ rms: Float) {
        hum = rms < hum ? rms : hum + (rms - hum) * 0.01
        let voice = rms > Swift.max(0.006, hum * 2.5) && (ear.echoFree || playing.isEmpty)
        // ainda está a falar (o reconhecimento às vezes atrasa-se uma palavra): não acabar a meio
        if voice && !m.heard.isEmpty && m.phase == .listening { lastHeard = Date() }
        if voice { lastLoud = Date() }
        guard !talking else { return }   // a falar: a onda mexe com a voz do Farol
        wave(rms)
    }

    /// A onda da pílula e a luz à volta.
    func wave(_ rms: Float) {
        let v = CGFloat(Swift.min(1, Double(rms) * 14))
        m.levels = Array(m.levels.dropFirst()) + [Swift.max(0.15, v)]
        // a luz: sobe logo com a voz, desce devagar
        let l = m.light
        let e = v > l.energy ? l.energy + (v - l.energy) * 0.6 : l.energy * 0.9 + v * 0.1
        if abs(e - l.energy) > 0.004 { l.energy = e }
    }

    /// O tom da voz (Hz) → 0…1 em escala de oitavas, de ~85 Hz a ~350 Hz.
    func pitch(_ hz: Float) {
        let p = CGFloat(Swift.min(1, Swift.max(0, log2(Double(hz) / 85) / 2.04)))
        let l = m.light
        l.pitch += (p - l.pitch) * 0.3
    }

    /// Palavras que, no fim da frase, querem dizer que ele ainda não acabou («abre o… », «clica no botão que…»).
    static let connectors: Set<String> = ["e", "que", "para", "pra", "o", "a", "os", "as", "de", "do", "da", "dos", "das", "no",
        "na", "nos", "nas", "com", "mas", "ou", "se", "em", "um", "uma", "porque", "quando", "tipo", "depois", "também", "ao",
        "à", "aos", "pelo", "pela", "sobre", "entre", "até", "esse", "essa", "este", "esta", "aquele", "aquela", "meu", "minha"]

    /// Acaba sozinho quando ele acaba de falar (`endOfTurn`); 40 s no máximo.
    /// Sem dizer nada: 12 s ao abrir, 40 s entre as ordens de uma conversa, 65 s enquanto a página desce à espera do «para».
    /// 16 Dez, David: «dá-me muito pouco tempo para falar, às vezes quero dizer alguma coisa e ele pára de me ouvir a meio»,
    /// e depois «que responda logo quando eu acabar a frase». As duas coisas: acaba depressa, e se ele afinal continuar,
    /// o microfone ainda está aberto e junta o resto (heardText, .thinking).
    func watchSilence() {
        guard m.phase == .listening, ear.running else { tick?.invalidate(); return }
        if !m.draft.isEmpty { ear.stop(); tick?.invalidate(); return }   // está a escrever: deixa-o escrever
        let quiet = Date().timeIntervalSince(lastHeard)
        let total = Date().timeIntervalSince(startedAt)
        let scrolling = FarolHands.shared.scrolling
        if !m.heard.isEmpty && (quiet > Self.endOfTurn(m.heard) || total > 240) {   // resposta imediata sem bloquear no Whisper
            finishListening()
        } else if m.inCall && m.heard.isEmpty {
            startedAt = Date()   // numa chamada não há tempo limite: fica a ouvir até desligares
        } else if m.heard.isEmpty && total > (scrolling ? 65 : listenLimit) {
            ear.stop()
            tick?.invalidate()
            if m.card == nil { close() } else { hide(after: 25) }   // com um cartão aberto ainda dá para clicar
        }
    }

    /// Quanto silêncio quer dizer «acabei»: 0,8 s depois de uma frase com ponto final ou ponto de interrogação, 1,1 s
    /// sem pontuação, 2,2 s se ficou a meio («abre o…»).
    static func endOfTurn(_ text: String) -> Double {
        let t = text.trimmingCharacters(in: .whitespaces)
        let last = t.lowercased().split { !$0.isLetter }.last.map(String.init) ?? ""
        // Resposta rápida sem cortar frases a meio (o microfone continua aberto durante .thinking para juntar continuações)
        if connectors.contains(last) || ["tipo", "mano", "pronto", "assim"].contains(last) { return 1.5 }
        if let c = t.last, ".?!…".contains(c) { return 0.55 }
        return t.split(separator: " ").count > 12 ? 1.35 : 0.85
    }

    /// «E», «hum», «ah»: um som solto (ou o fim do eco da voz dele) não é uma pergunta.
    static let fillers: Set<String> = ["e", "eh", "hum", "hmm", "humm", "ah", "ahn", "ha", "uh", "um", "mm"]

    /// A frase escrita pelo Whisper do Hub. Começa a meio da primeira pausa, para já estar feita quando ele acaba.
    final class Written {
        let key: String
        var text: String?
        var done = false
        var then: (() -> Void)?
        init(_ key: String) { self.key = key }
    }

    func write(_ heard: String) {
        guard written?.key != heard else { return }
        let job = Written(heard)
        written = job
        let finish = { (t: String?) in
            guard !job.done else { return }
            job.done = true
            job.text = t
            job.then?()
        }
        guard let wav = ear.wav() else { finish(nil); return }
        hear(wav) { finish($0) }
        DispatchQueue.main.asyncAfter(deadline: .now() + 8) { finish(nil) }
    }

    func hear(_ wav: Data, _ done: @escaping (String?) -> Void) {
        guard let token, let u = URL(string: base() + "api/farol/hear") else { done(nil); return }
        var r = URLRequest(url: u, timeoutInterval: 8)
        r.httpMethod = "POST"
        r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        r.setValue("audio/wav", forHTTPHeaderField: "Content-Type")
        r.httpBody = wav
        URLSession.shared.dataTask(with: r) { data, resp, _ in
            let ok = (resp as? HTTPURLResponse)?.statusCode == 200
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
            DispatchQueue.main.async { done(ok ? json?["text"] as? String : nil) }
        }.resume()
    }

    func finishListening() {
        let text = m.heard.trimmingCharacters(in: .whitespacesAndNewlines)
        let w = Self.words(text)
        if !w.isEmpty && w.count <= 2 && w.allSatisfy(Self.fillers.contains) {
            flog("ouvi só «\(text)»: continuo a ouvir")
            m.heard = ""
            heardBase = ""
            ear.fresh()
            return
        }
        tick?.invalidate()
        if text.isEmpty { ear.stop(); if m.card == nil { close() }; return }
        if Self.isGoodbye(text) && m.card == nil { ear.stop(); goodbye(); return }
        flog("ouvi: «\(text.prefix(50))» (\(Int(Date().timeIntervalSince(lastHeard) * 1000)) ms calado)")
        self.written = nil
        // Usa direto a transcrição nativa on-device do macOS (0 ms de espera em vez de 6–8 s no Whisper local)
        self.ask(text)
    }

    /// «Obrigado», «é tudo», «podes ir», «para de ouvir», «até já»: a conversa acaba aqui (o resto vai para o cérebro).
    static func isGoodbye(_ text: String) -> Bool {
        let t = text.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "pt_PT")).lowercased()
            .split { !$0.isLetter }.joined(separator: " ")
        let stop = FarolHands.shared.scrolling ? "" : "|para|chega|basta|pronto"
        let re = "^(?:(?:farol|ok|pronto|esta bem|ta bem|ta|fixe|boa|perfeito|isso|era so isso|e) )*(?:obrigad[oa]|obrigadao|valeu|"
            + "e tudo|era tudo|e so isso|so isso|mais nada|nada mais|podes ir|podes parar|podes fechar|para de ouvir|deixa de ouvir|"
            + "ja chega|ate ja|ate logo|ate amanha|adeus|tchau|xau|fecha te|vai dormir|esquece|desliga te|cala te|sai" + stop + ")"
            + "(?: (?:farol|obrigad[oa]|mano|pa|por agora|entao|ai|la|de ouvir|isso))*$"
        return t.range(of: re, options: .regularExpression) != nil
    }

    func goodbye() {
        conversing = false
        m.inCall = false
        m.muted = false
        m.card = nil
        m.status = ""
        m.heard = ""
        m.say = "Até já."
        m.phase = .answer
        show()
        speak("Até já.", thenListen: false)
    }

    /// O que as mãos conseguiram mesmo, 1-2 s depois da resposta. Fica na conversa do Hub (o cérebro nunca diz «feito»
    /// por uma coisa que não foi); o que correu bem vê-se na pílula, o que falhou diz-se em voz alta.
    func handsReport(_ ok: Bool, _ text: String) {
        flog("mãos: \(ok ? "ok" : "falhou") \(text.prefix(60))")
        call("api/farol/result", ["ok": ok, "text": text], timeout: 8) { _ in }
        if FarolJob.shared.active { m.status = (ok ? "✓ " : "✗ ") + text; return }   // a tarefa segue; o passo seguinte já sabe
        if ok {
            if m.phase == .listening { m.status = "✓ " + text; return }
            guard m.card == nil, m.phase == .answer else { return }
            m.say = "✓ " + text
            show()
            if !talking { hide(after: 2.2) }
            return
        }
        // falhou: diz-lho, a não ser que ele já esteja a falar ou a pedir outra coisa
        if m.phase == .thinking || (m.phase == .listening && !m.heard.isEmpty) { return }
        tick?.invalidate()
        ear.stop()
        hideLater?.cancel()
        m.card = nil
        m.status = ""
        m.heard = ""
        m.say = text
        m.phase = .answer
        show()
        speak(text, thenListen: conversing)
    }

    // MARK: pensar (o cérebro está no Hub)

    /// `images`: fotos do ecrã ou da câmara (look); `goal`/`step`: o passo seguinte de uma tarefa; `sound`: um truque.
    /// `byVoice`: «Farol, …» dito de uma vez (o ouvido da pílula ainda não estava aberto).
    func ask(_ text: String, pick: Int? = nil, images: [String] = [], goal: String = "", step: Int = 0, sound: String = "",
             byVoice: Bool = false) {
        FarolWake.shared.drop()
        tick?.invalidate()
        shutUp()
        hideLater?.cancel()
        turn += 1
        let mine = turn
        let quiet = !goal.isEmpty || !images.isEmpty || !sound.isEmpty   // o que ele disse continua a ser o mesmo
        askedAt = Date()
        let redo = redoNext, cut = cutNext
        redoNext = ""
        cutNext = false
        heardBase = ""
        if !quiet { m.heard = text.isEmpty ? (pick.map { m.card?.kind == "choose" ? "o \($0 + 1).º" : ($0 == 1 ? "sim" : "não") } ?? "") : text }
        m.draft = ""
        // uma pergunta nova fecha o cartão antigo (o tempo, a música); só fica o que está à espera de resposta
        if pick == nil, let k = m.card?.kind, !["choose", "compose", "confirm"].contains(k) { m.card = nil }
        m.phase = .thinking
        show()
        // o microfone fica aberto enquanto pensa e fala (falar por cima); nos passos de uma tarefa, não
        if quiet { ear.stop() } else if ear.running { ear.fresh() } else if byVoice && Self.micOK { try? ear.start() }
        barge = !quiet && ear.running
        // com o pedido vai o que está no ecrã (o que se pode clicar), para o cérebro escolher pelo sentido
        let send: ([[String: Any]]) -> Void = { [weak self] screen in
            guard let self, mine == self.turn else { return }
            var body: [String: Any] = ["text": text, "device": "mac", "here": self.here()]
            if !redo.isEmpty { body["redo"] = redo }
            if cut { body["cut"] = true }
            flog("ask: vai \(Int(Date().timeIntervalSince(self.askedAt) * 1000)) ms depois\(redo.isEmpty ? "" : ", junta à anterior")\(cut ? ", cortou a fala" : "")")
            if let pick { body["pick"] = pick }
            if !screen.isEmpty { body["screen"] = screen }
            if !images.isEmpty { body["images"] = images }
            if !goal.isEmpty { body["goal"] = goal; body["step"] = step }
            if !sound.isEmpty { body["sound"] = sound }
            self.call("api/farol/ask", body, timeout: 150) { [weak self] res in
                guard let self, mine == self.turn else { return }
                flog(res == nil ? "ask: sem resposta do Hub" : "ask: ok card=\((res?["card"] as? [String: Any])?["kind"] ?? "-") ações=\((res?["actions"] as? [Any])?.count ?? 0) ecrã=\(screen.count)")
                guard let res else {
                    self.answer(["say": "Não chego ao Hub. Ele está ligado? Abre o widget e tenta outra vez."])
                    return
                }
                self.answer(res)
            }
        }
        if !goal.isEmpty || !sound.isEmpty { FarolHands.shared.screen(fresh: 0, send) }   // o ecrã de agora, não o de há 8 s
        else if pick == nil && !text.isEmpty { FarolHands.shared.screen(send) } else { send([]) }
    }

    /// O que o cérebro precisa de saber do Mac neste momento.
    func here() -> String {
        var parts: [String] = []
        if let app = NSWorkspace.shared.frontmostApplication?.localizedName { parts.append("app à frente: \(app)") }
        if !playing.isEmpty { parts.append("a tocar: \(playing)") }
        let title = FarolHands.shared.frontTitle()
        if !title.isEmpty { parts.append("janela: \(title.prefix(120))") }
        return parts.joined(separator: "; ")
    }

    func answer(_ res: [String: Any]) {
        let say = (res["say"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        // volta a ouvir: quando pergunta alguma coisa, ou em conversa (a não ser que agora toque um vídeo, música, a chamada)
        let stay = res["stay"] as? Bool ?? true
        if !stay { conversing = false }
        let listenAgain = (res["listen"] as? Bool ?? false) || (conversing && stay) || m.inCall
        // `show`: 2-4 palavras do que as mãos estão a fazer («A abrir o YouTube», «A descer… diz "para"»). Uma ação
        // à vista não precisa de voz: ele vê-a, e é aí que se ganha a rapidez do vídeo.
        let shown = (res["show"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        m.say = say.isEmpty ? shown : say
        m.status = shown
        m.card = FCard(res["card"] as? [String: Any])
        m.phase = .answer
        var spoken = say
        cardComing = false
        // uma ação de cada vez, como uma pessoa: depois de abrir alguma coisa, a seguinte espera que a janela apareça
        var wait = 0.0
        for a in res["actions"] as? [[String: Any]] ?? [] {
            let type = a["type"] as? String ?? ""
            if wait == 0 {
                if let extra = run(a), spoken.isEmpty { spoken = extra }
            } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + wait) { [weak self] in _ = self?.run(a) }
            }
            wait += (["open", "open_app", "open_url", "search", "hub", "mail"].contains(type) ? 1.4 : ["keys", "click", "type"].contains(type) ? 0.4 : type == "shot" ? 0.9 : 0) * FarolHands.pace
        }
        let types = (res["actions"] as? [[String: Any]] ?? []).map { $0["type"] as? String ?? "" }
        let goal = (res["goal"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        // falar por cima só enquanto a conversa segue: com um vídeo ou música a começar, o microfone fecha (o som deles
        // não é ele a falar)
        if !(listenAgain && goal.isEmpty && !(types.contains("look") && say.isEmpty)) { ear.stop(); barge = false }
        // "look": a resposta a sério vem depois de ele ver; a pílula fica aberta à espera (e a tarefa segue com a imagem)
        if types.contains("look") && say.isEmpty {
            if !goal.isEmpty && !listenAgain { _ = FarolJob.shared.next(goal) }
            return
        }
        // uma tarefa com vários passos: depois destas ações, olha outra vez e faz o passo seguinte
        if !goal.isEmpty && !listenAgain && m.card == nil {
            if !spoken.isEmpty { m.say = spoken }
            nextStep(goal, after: wait + 1.6 * FarolHands.pace)
            return
        }
        FarolJob.shared.end()
        if m.card == nil && spoken.isEmpty && !listenAgain { hide(after: cardComing ? 4 : shown.isEmpty ? 0.6 : 1.4); return }
        if m.card == nil && !spoken.isEmpty { m.say = spoken }
        speak(spoken, parts: spoken == say ? res["parts"] as? [String] ?? [] : [], thenListen: listenAgain)
    }

    // MARK: falar

    lazy var bestVoice: AVSpeechSynthesisVoice? = {
        let pt = AVSpeechSynthesisVoice.speechVoices().filter { $0.language == "pt-PT" }
        return pt.max { $0.quality.rawValue < $1.quality.rawValue } ?? AVSpeechSynthesisVoice(language: "pt-PT")
    }()

    /// 14 Dez, David: «um homem, voz suave, calma, um agente profissional, bom português de Portugal». A voz é o Duarte
    /// (neural, pt-PT) que o Hub prepara (POST api/farol/voice); se o Hub não a tiver em 7 s, fala a voz do Mac.
    /// `parts`: a resposta em frases (o Hub manda a primeira à parte): a primeira começa a tocar enquanto as outras
    /// ainda se fazem. Com o microfone aberto, toca pelo motor dele (o eco sai do que ouve e ele pode falar por cima).
    static func splitSentences(_ text: String) -> [String] {
        let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard clean.count > 65 else { return clean.isEmpty ? [] : [clean] }
        var out: [String] = []
        var cur = ""
        for ch in clean {
            cur.append(ch)
            if (ch == "." || ch == "!" || ch == "?") && cur.count >= 38 {
                out.append(cur.trimmingCharacters(in: .whitespacesAndNewlines))
                cur = ""
            }
        }
        let tail = cur.trimmingCharacters(in: .whitespacesAndNewlines)
        if !tail.isEmpty {
            if let last = out.last, tail.count < 28 { out[out.count - 1] = last + " " + tail }
            else { out.append(tail) }
        }
        return out.isEmpty ? [clean] : out
    }

    func speak(_ text: String, parts: [String] = [], thenListen: Bool) {
        shutUp()
        listenAfter = thenListen
        guard !text.isEmpty else { afterSpeech(); return }
        if m.muted {
            // Em silêncio a resposta fica em texto e cartão; só a voz é suprimida.
            m.phase = .answer
            talking = false
            m.light.speaking = false
            m.light.preparing = false
            flog("voz: em silêncio, resposta só em texto")
            afterSpeech()
            return
        }
        talking = true
        m.light.preparing = true
        duck()
        talkText = text
        pieces = parts.count > 1 ? parts : Self.splitSentences(text)
        got = [:]
        failed = []
        nextPiece = 0
        donePieces = 0
        viaEar = ear.running
        if viaEar { ear.fresh() }   // o que ouvir daqui em diante: ele por cima (ou o eco, que interrupts deita fora)
        let mine = speakTurn
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { [weak self] in
            guard let self, self.speakTurn == mine, self.nextPiece == 0 else { return }
            self.speakTurn += 1
            flog("voz: o Hub tardou, falo com a do Mac")
            self.speakLocal(text)
        }
        for (i, p) in pieces.enumerated() {
            fetchVoice(p) { [weak self] data in
                guard let self, self.speakTurn == mine else { return }
                if let data { self.got[i] = data } else { self.failed.insert(i) }
                self.pump(mine)
            }
        }
    }

    /// Toca os pedaços por ordem, cada um logo que chega.
    func pump(_ mine: Int) {
        while speakTurn == mine && nextPiece < pieces.count {
            let i = nextPiece
            let busy = viaEar ? donePieces < i : mouth != nil
            if failed.contains(i) {
                guard !busy else { return }   // a voz do Mac diz o resto quando o pedaço que toca acabar
                speakTurn += 1
                speakLocal(pieces[i...].joined(separator: " "))
                return
            }
            guard let data = got[i] else { return }
            if viaEar {
                guard ear.play(data, { [weak self] in self?.pieceDone(mine) }) else { failed.insert(i); continue }
                m.light.speaking = true
            } else {
                guard !busy else { return }
                guard let p = try? AVAudioPlayer(data: data) else { failed.insert(i); continue }
                p.delegate = self
                p.isMeteringEnabled = true
                mouth = p
                p.play()
                moveMouth()
            }
            if i == 0 { flog("voz: a primeira frase toca \(Int(Date().timeIntervalSince(askedAt) * 1000)) ms depois do pedido (\(viaEar ? (ear.echoFree ? "pelo ouvido, com eco cancelado" : "pelo ouvido, sem cancelar o eco") : "leitor"), \(pieces.count) pedaços)") }
            nextPiece += 1
        }
    }

    func pieceDone(_ mine: Int) {
        guard speakTurn == mine else { return }
        donePieces += 1
        if donePieces < pieces.count { pump(mine); return }
        flog("voz: acabou de falar \(Int(Date().timeIntervalSince(askedAt) * 1000)) ms depois do pedido")
        mouthTimer?.invalidate()
        mouth = nil
        talking = false
        afterSpeech()
    }

    func speakLocal(_ text: String) {
        talking = true
        duck()
        let u = AVSpeechUtterance(string: text)
        u.voice = bestVoice
        u.rate = AVSpeechUtteranceDefaultSpeechRate * 1.04
        voice.speak(u)
        // a voz do Mac não dá o volume: a luz bate a cada palavra que ela diz (willSpeakRange)
        m.light.speaking = true
        mouthTimer?.invalidate()
    }

    func speechSynthesizer(_ s: AVSpeechSynthesizer, willSpeakRangeOfSpeechString r: NSRange, utterance u: AVSpeechUtterance) {
        DispatchQueue.main.async {
            guard self.talking else { return }
            self.wave(0.07)
            for i in 1...4 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.045 * Double(i)) { if self.talking { self.wave(0.004) } }
            }
        }
    }

    /// Cala tudo (a voz do Duarte, a do Mac, e a que ainda vinha a caminho).
    func shutUp() {
        speakTurn += 1
        mouthTimer?.invalidate()
        mouth?.stop()
        mouth = nil
        ear.hush()
        voice.stopSpeaking(at: .immediate)
        talking = false
        m.light.speaking = false
        m.light.preparing = false
        unduck()
    }

    // 18 dez, Marco: como o Kobi, a música baixa enquanto o Farol fala e volta ao fim. Só o volume da app (Spotify ou
    // Música) e só se estiver a tocar; nunca abre uma que esteja fechada. Tudo numa fila só, por ordem, fora do ecrã.
    let duckQ = DispatchQueue(label: "farol.duck")
    var ducked: [String: Int] = [:]   // só mexido na duckQ
    func duck() {
        let apps = [("Spotify", "com.spotify.client"), ("Music", "com.apple.Music")].filter { isRunning($0.1) }.map { $0.0 }
        guard !apps.isEmpty else { return }
        duckQ.async {
            for a in apps where self.ducked[a] == nil {
                let v = Int(osa("tell application \"\(a)\"\nif player state is playing then return sound volume\nend tell")) ?? 0
                guard v > 12 else { continue }
                self.ducked[a] = v
                osa("tell application \"\(a)\" to set sound volume to \(Swift.max(8, v * 30 / 100))")
            }
        }
    }
    func unduck() {
        duckQ.async {
            for (a, v) in self.ducked { osa("tell application \"\(a)\" to set sound volume to \(v)") }
            self.ducked = [:]
        }
    }

    /// A onda da pílula e a luz à volta mexem com a voz dele enquanto fala.
    func moveMouth() {
        m.light.speaking = true
        mouthTimer?.invalidate()
        mouthTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60, repeats: true) { [weak self] t in
            guard let self, let p = self.mouth, p.isPlaying else { t.invalidate(); return }
            p.updateMeters()
            let db = p.averagePower(forChannel: 0)
            self.wave(pow(10, db / 20) / 9)
        }
    }

    func audioPlayerDidFinishPlaying(_ p: AVAudioPlayer, successfully ok: Bool) {
        DispatchQueue.main.async {
            guard p === self.mouth else { return }
            self.mouthTimer?.invalidate()
            self.mouth = nil
            self.pieceDone(self.speakTurn)
        }
    }

    func speechSynthesizer(_ s: AVSpeechSynthesizer, didFinish u: AVSpeechUtterance) {
        DispatchQueue.main.async {
            self.talking = false
            self.afterSpeech()
        }
    }

    /// O MP3 da resposta na voz do Duarte, ou nil (sem internet, sem edge-tts no Hub).
    func fetchVoice(_ text: String, again: Bool = true, _ done: @escaping (Data?) -> Void) {
        guard let token else {
            login { ok in ok && again ? self.fetchVoice(text, again: false, done) : done(nil) }
            return
        }
        guard let u = URL(string: base() + "api/farol/voice") else { done(nil); return }
        var r = URLRequest(url: u, timeoutInterval: 8)
        r.httpMethod = "POST"
        r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try? JSONSerialization.data(withJSONObject: ["text": text])
        URLSession.shared.dataTask(with: r) { data, resp, _ in
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            DispatchQueue.main.async {
                if code == 401 && again { self.token = nil; self.fetchVoice(text, again: false, done) }
                else { done(code == 200 ? data : nil) }
            }
        }.resume()
    }

    func afterSpeech() {
        m.light.preparing = false
        m.light.speaking = false
        unduck()
        guard isOpen, m.phase == .answer else { return }
        if m.muted {
            // Em silêncio a resposta em texto fica à vista: não volta a ouvir nem esconde a pílula sozinha.
            listenAfter = false
            hideLater?.cancel()
            return
        }
        if listenAfter || m.inCall {
            listenAfter = false
            listen(fresh: false)
        } else {
            ear.stop()
            barge = false
            let k = m.card?.kind ?? ""
            hide(after: k == "nowplaying" ? 5 : k == "weather" ? 7 : k.isEmpty ? 2.5 : 4)
        }
    }

    // MARK: a pílula no ecrã

    func show() {
        m.light.visible = true
        // larga o microfone da palavra «Farol» antes de o ouvido abrir o dele (menos enquanto ela apanha a frase)
        if !FarolWake.shared.capturing { FarolWake.shared.pause() }
        if panel == nil { build() }
        guard let panel else { return }
        place(panel)
        if !panel.isVisible || panel.alphaValue < 1 {
            panel.alphaValue = 0
            panel.orderFrontRegardless()
            NSAnimationContext.runAnimationGroup { $0.duration = 0.16; panel.animator().alphaValue = 1 }
        }
        grabEsc(true)
        mouse?.invalidate()
        mouse = Timer.scheduledTimer(withTimeInterval: 0.08, repeats: true) { [weak self] _ in self?.trackMouse() }
    }

    func build() {
        let p = FarolPanel(contentRect: NSRect(origin: .zero, size: FarolPanel.size),
                            styleMask: [.nonactivatingPanel, .borderless, .fullSizeContentView], backing: .buffered, defer: false)
        p.isFloatingPanel = true
        p.level = NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue + 1)
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        p.backgroundColor = .clear
        p.isOpaque = false
        p.hasShadow = false
        p.hidesOnDeactivate = false
        p.isMovable = false
        p.becomesKeyOnlyIfNeeded = true
        let host = NSHostingView(rootView: FarolRoot(m: m, act: { [weak self] a in self?.act(a) }))
        host.frame = NSRect(origin: .zero, size: FarolPanel.size)
        p.contentView = host
        panel = p
    }

    /// Ao centro, no topo do ecrã onde está o rato; num Mac com entalhe fica logo por baixo dele.
    func place(_ p: NSPanel) {
        let mouse = NSEvent.mouseLocation
        let screen = NSScreen.screens.first { $0.frame.contains(mouse) } ?? NSScreen.main ?? NSScreen.screens[0]
        let f = screen.frame
        let notch = screen.safeAreaInsets.top
        if notch > 0, let l = screen.auxiliaryTopLeftArea, let r = screen.auxiliaryTopRightArea {
            m.notchH = notch; m.notchW = r.minX - l.maxX
        } else { m.notchH = 0; m.notchW = 0 }
        let top = notch > 0 ? f.maxY : f.maxY + 4   // com entalhe: colado ao topo (o FarolRoot desce o que não é chamada)
        p.setFrameOrigin(NSPoint(x: f.midX - FarolPanel.size.width / 2, y: top - FarolPanel.size.height))
    }

    /// Fora da pílula os cliques passam para o que está por baixo.
    func trackMouse() {
        guard let p = panel, p.isVisible else { mouse?.invalidate(); return }
        grabEsc(!typing)   // a escrever noutra app, o Esc é dessa app
        let r = m.hit
        let onScreen = NSRect(x: p.frame.minX + r.minX, y: p.frame.maxY - r.maxY, width: r.width, height: r.height)
        p.ignoresMouseEvents = !onScreen.insetBy(dx: -4, dy: -4).contains(NSEvent.mouseLocation)
    }

    func hide(after s: Double) {
        hideLater?.cancel()
        let w = DispatchWorkItem { [weak self] in
            guard let self else { return }
            // numa chamada a pílula não se fecha: volta a ouvir (só o botão vermelho desliga)
            if self.m.inCall { if self.m.phase != .listening && !self.m.muted { self.listen(fresh: false) }; return }
            self.close()
        }
        hideLater = w
        DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: w)
    }

    func stopAll() {
        tick?.invalidate()
        ear.stop()
        shutUp()
        listenAfter = false
        barge = false
        heardBase = ""
        redoNext = ""
        cutNext = false
        turn += 1
    }

    func close() {
        conversing = false
        m.inCall = false
        m.muted = false
        FarolWake.shared.drop()   // uma frase que a palavra «Farol» ainda estava a apanhar: fica por mandar
        stopAll()
        FarolHands.shared.stop()   // fechar a pílula (Esc, ×) também pára a página que descia sozinha
        FarolJob.shared.end()      // e a tarefa de vários passos
        FarolRing.shared.hide()
        m.status = ""
        hideLater?.cancel()
        grabEsc(false)
        mouse?.invalidate()
        guard let p = panel, p.isVisible else { return }
        NSAnimationContext.runAnimationGroup({ $0.duration = 0.18; p.animator().alphaValue = 0 }, completionHandler: {
            if p.alphaValue < 0.01 { p.orderOut(nil); self.m.card = nil; self.m.say = ""; self.m.light.visible = false }
            FarolWake.shared.resume()
        })
    }

    func problem(_ text: String) {
        m.inCall = false
        m.say = text
        m.card = nil
        m.phase = .answer
        hide(after: 9)
    }

    /// Esc fecha a pílula, só enquanto ela está aberta (registado e largado aqui; o tratador está em main.swift).
    func grabEsc(_ on: Bool) {
        if on, escKey == nil {
            let id = EventHotKeyID(signature: OSType(0x414D_4743), id: 3)
            RegisterEventHotKey(UInt32(kVK_Escape), 0, id, GetApplicationEventTarget(), 0, &escKey)
        } else if !on, let k = escKey {
            UnregisterEventHotKey(k)
            escKey = nil
        }
    }

    // MARK: o Hub

    func base() -> String {
        let s = hubURL().absoluteString
        return s.hasSuffix("/") ? s : s + "/"
    }

    func login(_ done: @escaping (Bool) -> Void) {
        guard let u = URL(string: base() + "api/auth/auto") else { done(false); return }
        var r = URLRequest(url: u, timeoutInterval: 10)
        r.httpMethod = "POST"
        URLSession.shared.dataTask(with: r) { data, _, _ in
            let t = (data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any])?["token"] as? String
            DispatchQueue.main.async { self.token = t; done(t != nil) }
        }.resume()
    }

    /// POST (ou GET sem corpo) ao Hub com o token deste Mac; entra sozinho e tenta outra vez se o token caducou.
    func call(_ path: String, _ body: [String: Any]?, timeout: Double = 20, again: Bool = true,
              _ done: @escaping ([String: Any]?) -> Void) {
        guard let token else {
            login { ok in ok && again ? self.call(path, body, timeout: timeout, again: false, done) : done(nil) }
            return
        }
        guard let u = URL(string: base() + path) else { done(nil); return }
        var r = URLRequest(url: u, timeoutInterval: timeout)
        r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        if let body {
            r.httpMethod = "POST"
            r.setValue("application/json", forHTTPHeaderField: "Content-Type")
            r.httpBody = try? JSONSerialization.data(withJSONObject: body)
        }
        URLSession.shared.dataTask(with: r) { data, resp, _ in
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
            DispatchQueue.main.async {
                if code == 401 && again {
                    self.token = nil
                    self.call(path, body, timeout: timeout, again: false, done)
                } else {
                    done(code == 200 ? json : nil)
                }
            }
        }.resume()
    }

    /// Dispara o briefing «Bom dia, Marco» a partir do entalhe ou de um atalho: mostra o cartão Hoje e lê em pt-PT.
    func triggerBriefing() {
        show()
        m.phase = .thinking
        m.light.working = true
        m.heard = "Briefing do dia"
        m.say = "A preparar o teu briefing..."
        call("api/farol/briefing", [:], timeout: 25) { [weak self] res in
            DispatchQueue.main.async {
                guard let self else { return }
                self.m.light.working = false
                guard let res, let spoken = res["spoken"] as? String, !spoken.isEmpty else {
                    self.m.phase = .answer
                    self.m.say = "Não consegui carregar o briefing agora."
                    self.hide(after: 5)
                    return
                }
                self.m.card = FCard(res["card"] as? [String: Any])
                self.m.say = spoken
                self.m.phase = .answer
                self.speak(Farol.plain(spoken), parts: res["parts"] as? [String] ?? [], thenListen: false)
            }
        }
    }

    /// O que ele pediu no telemóvel para fazer aqui (música, volume, apps…).
    func pollQueue() {
        guard token != nil else { return }
        call("api/farol/queue", nil, timeout: 5, again: false) { [weak self] res in
            for a in res?["actions"] as? [[String: Any]] ?? [] { _ = self?.run(a) }
        }
    }

    // MARK: as mãos: o que se faz no Mac

    /// Faz uma ação; devolve uma frase para dizer quando a ação tem algo a contar (a música que está a tocar).
    func run(_ a: [String: Any]) -> String? {
        let type = a["type"] as? String ?? ""
        if Self.steals.contains(type), a["free"] == nil, typing || !waiting.isEmpty {
            holdBack(a)
            return nil
        }
        switch type {
        case "announce":   // uma sessão do Claude acabou, falhou ou precisa dele: a pílula (que não tira o teclado) diz
            let text = a["text"] as? String ?? ""
            if !text.isEmpty {
                show()
                m.card = nil
                m.say = text
                m.phase = .answer
                // 18 Dez, Marco: «falou-me com aquela voz do Farol que eu tinha dito que não queria... "Auto Toma acabou"».
                // Os avisos não falam: um toque curto e o texto na pílula. Só em chamada é que ele o diz.
                if m.inCall { speak(Farol.plain(text), thenListen: true) } else { NSSound(named: "Glass")?.play(); hide(after: 7) }
            }
        case "briefing":   // Briefing «Bom dia, Marco»: cartão Hoje + voz Duarte pt-PT
            let text = a["text"] as? String ?? ""
            if !text.isEmpty {
                show()
                m.card = FCard(a["card"] as? [String: Any])
                m.say = text
                m.phase = .answer
                m.light.working = false
                speak(Farol.plain(text), thenListen: false)
            }
        case "music":
            return music(a["cmd"] as? String ?? "")
        case "play":
            let q = a["query"] as? String ?? ""
            var c = URLComponents(); c.scheme = "spotify"; c.path = "search:" + q
            if isInstalled("com.spotify.client"), let u = c.url {
                NSWorkspace.shared.open(u)
                return "Pus \(q) no Spotify."
            }
            open("https://music.youtube.com/search?q=" + (q.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""))
        case "volume":
            if let level = a["level"] as? Int {
                background { osa("set volume output volume \(Swift.max(0, Swift.min(100, level)))") }
            } else if let d = a["delta"] as? Int {
                background { osa("set volume output volume ((output volume of (get volume settings)) + \(d))") }
            }
        case "open_url":
            if let s = a["url"] as? String, s.hasPrefix("http") { hands.openURL(s, in: a["app"] as? String ?? "") }
        case "open_app", "open":
            // a app aberta ou instalada (o nome mais parecido); senão o site dela; nunca «não encontrei»
            hands.open(a["name"] as? String ?? "", web: a["web"] as? String ?? "")
        case "scroll":
            guard trusted() else { return handsOff }
            hands.scroll(a)
        case "keys":
            guard trusted() else { return handsOff }
            let combo = a["combo"] as? String ?? ""
            if combo == "esc" { grabEsc(false) }   // o Esc é nosso enquanto a pílula está aberta: largá-lo para o jogo
            freeKeys()
            hands.keys(combo)
        case "type":
            guard trusted() else { return handsOff }
            freeKeys()
            hands.type(a["text"] as? String ?? "")
        case "click":
            guard trusted() else { return handsOff }
            freeKeys()
            if let el = (a["el"] as? NSNumber)?.intValue {
                hands.clickElement(el, text: a["text"] as? String ?? "")
            } else if (a["what"] as? String) == "video" {
                hands.clickVideo((a["nth"] as? NSNumber)?.intValue ?? 0, web: a["web"] as? String ?? "")
            } else {
                hands.clickText(a["text"] as? String ?? "")
            }
        case "media":
            guard trusted() else { return handsOff }
            freeKeys()
            hands.media()
        case "fullscreen":
            guard trusted() else { return handsOff }
            freeKeys()
            hands.fullscreen()
        case "quit_app":
            hands.quit(a["name"] as? String ?? "")
        case "hide":
            hands.hide(a["name"] as? String ?? "")
        case "search":
            let q = a["query"] as? String ?? ""
            open("https://www.google.com/search?q=" + (q.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""))
        case "timer":
            let secs = (a["seconds"] as? NSNumber)?.doubleValue ?? 0
            let label = a["label"] as? String ?? ""
            if secs > 0 {
                DispatchQueue.main.asyncAfter(deadline: .now() + secs) { [weak self] in
                    NSSound(named: "Glass")?.play()
                    self?.m.card = nil
                    self?.m.say = "⏰ " + (label.isEmpty ? "O tempo acabou." : "\(label): o tempo acabou.")
                    self?.m.phase = .answer
                    self?.show()
                    self?.speak(label.isEmpty ? "O tempo acabou." : "\(label). O tempo acabou.", thenListen: false)
                }
            }
        case "reminder":
            reminder(a["text"] as? String ?? "", due: a["due"] as? String)
        case "hud":   // o painel em ecrã inteiro (farol_hud.swift)
            if (a["on"] as? Bool) == false { FarolHUD.shared.hide() } else { FarolHUD.shared.show() }
        case "hub":
            (NSApp.delegate as? AppDelegate)?.openHub(a["page"] as? String ?? "")
        case "panel":
            FarolDash.shared.toggle(a["page"] as? String ?? "")
        case "shot":
            background {
                let df = DateFormatter(); df.dateFormat = "yyyyMMdd-HHmmss"
                let out = NSHomeDirectory() + "/Desktop/Captura-Farol-" + df.string(from: Date()) + ".png"
                shell("/usr/sbin/screencapture", ["-x", out])
                shell("/usr/sbin/screencapture", ["-x", "-c"])
            }
        case "lock":
            background { shell("/usr/bin/pmset", ["displaysleepnow"]) }
        case "whatsapp_send":
            whatsapp(a["phone"] as? String ?? "", a["text"] as? String ?? "")
        case "imessage_send":
            imessage(a["phone"] as? String ?? "", a["text"] as? String ?? "", a["name"] as? String ?? "")
        case "call":
            phoneCall(a["via"] as? String ?? "", a["phone"] as? String ?? "", a["name"] as? String ?? "")
        case "skip_ad":
            hands.skipAd()
        // Skydive (farol_sky.swift)
        case "look":
            look(a)
        case "shot":
            shot(a)
        case "mail":
            mail(a)
        case "mail_send":
            guard trusted() else { return handsOff }
            mailSend()
        case "event", "move_event", "delete_event":
            FarolCalendar.shared.run(a) { [weak self] ok, t in self?.handsReport(ok, t) }
        case "point":
            point(a)
        case "speed":
            let pace = a["pace"] as? String ?? ""
            UserDefaults.standard.set(["slow", "fast"].contains(pace) ? pace : "", forKey: "farolPace")
        case "tricks":
            setSounds(a["sounds"] as? [String] ?? [])
        default:
            break
        }
        return nil
    }

    func open(_ s: String) { if let u = URL(string: s) { NSWorkspace.shared.open(u) } }

    var hands: FarolHands { FarolHands.shared }

    /// Rato, teclado e ler o ecrã precisam da Acessibilidade. Sem ela, o macOS mostra o pedido uma vez (e o Farol diz onde se liga).
    var askedTrust = false
    func trusted() -> Bool {
        if AXIsProcessTrusted() { return true }
        if !askedTrust {
            askedTrust = true
            let key = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
            _ = AXIsProcessTrustedWithOptions([key: true] as CFDictionary)
            flog("mãos: sem Acessibilidade, pedi")
        }
        return false
    }
    var handsOff: String? { "Para eu mexer no rato e no teclado, liga o Agente AMG em Definições, Privacidade e segurança, Acessibilidade." }

    /// As teclas vão para a app da frente: se a pílula ficou com o teclado (escreveu-se nela), devolve-o.
    func freeKeys() {
        if NSApp.isActive { NSApp.deactivate() }
        if let p = panel, p.isKeyWindow { p.resignKey() }
    }

    func isInstalled(_ bundle: String) -> Bool { NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundle) != nil }

    func isRunning(_ bundle: String) -> Bool {
        NSWorkspace.shared.runningApplications.contains { $0.bundleIdentifier == bundle }
    }

    /// Spotify se estiver aberto (ou instalado e a Música não estiver a tocar); senão a Música.
    var player: String {
        if isRunning("com.spotify.client") { return "Spotify" }
        if isRunning("com.apple.Music") { return "Music" }
        return isInstalled("com.spotify.client") ? "Spotify" : "Music"
    }

    func music(_ cmd: String) -> String? {
        let app = player
        let verb = ["next": "next track", "previous": "previous track", "pause": "pause", "play": "play"][cmd]
        cardComing = cmd != "pause"
        if let verb {
            background {
                osa("tell application \"\(app)\" to \(verb)")
                if cmd != "pause" { Thread.sleep(forTimeInterval: 0.7); DispatchQueue.main.async { self.showPlaying() } }
            }
            return nil
        }
        // «o que está a tocar?»
        showPlaying(speakIt: true)
        return nil
    }

    /// Nome, artista, capa e posição da música; mostra o cartão verde do vídeo.
    func showPlaying(speakIt: Bool = false) {
        let app = player
        background {
            let art = app == "Spotify" ? " & \"\\n\" & (artwork url of current track)" : " & \"\\n\""
            let out = osa("""
            tell application "\(app)"
              if player state is stopped then return ""
              return (name of current track) & "\\n" & (artist of current track) & "\\n" & ((player position) as text) & "\\n" & ((duration of current track) as text)\(art)
            end tell
            """)
            let f = out.components(separatedBy: "\n")
            guard f.count >= 4, !f[0].isEmpty else {
                DispatchQueue.main.async { if speakIt { self.speak("Não está nada a tocar.", thenListen: false) } }
                return
            }
            let num: (String) -> Double = { Double($0.replacingOccurrences(of: ",", with: ".")) ?? 0 }
            var dur = num(f[3])
            if app == "Spotify" { dur /= 1000 }
            var img: NSImage?
            if f.count > 4, let u = URL(string: f[4]), let d = try? Data(contentsOf: u) { img = NSImage(data: d) }
            DispatchQueue.main.async {
                self.playing = "\(f[0]) — \(f[1])"
                var c = FCard(kind: "nowplaying")
                c.title = f[0]; c.sub = f[1]; c.position = num(f[2]); c.duration = dur; c.art = img
                self.m.card = c
                self.m.phase = .answer
                self.show()
                if speakIt { self.speak("Está a tocar \(f[0]), de \(f[1]).", thenListen: false) } else { self.hide(after: 5) }
            }
        }
    }

    func refreshPlaying() {
        let app = player
        guard isRunning(app == "Spotify" ? "com.spotify.client" : "com.apple.Music") else { playing = ""; return }
        background {
            let s = osa("tell application \"\(app)\" to if player state is playing then return (name of current track) & \" — \" & (artist of current track)")
            DispatchQueue.main.async { self.playing = s }
        }
    }

    /// Lembretes do Mac (aparecem também no iPhone pelo iCloud).
    func reminder(_ text: String, due: String?) {
        let t = text.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
        var date = ""
        if let due, due.count >= 16 {
            let p = due.replacingOccurrences(of: "T", with: "-").replacingOccurrences(of: ":", with: "-")
                .split(separator: "-").compactMap { Int($0) }
            if p.count >= 5 {
                date = """
                set d to current date
                set day of d to 1
                set year of d to \(p[0])
                set month of d to \(p[1])
                set day of d to \(p[2])
                set hours of d to \(p[3])
                set minutes of d to \(p[4])
                set seconds of d to 0
                set remind me date of r to d
                """
            }
        }
        background {
            osa("""
            tell application "Reminders"
              set r to make new reminder with properties {name:"\(t)"}
              \(date)
            end tell
            """)
        }
    }

    /// Abre a conversa com a mensagem escrita e carrega Enter (precisa de Acessibilidade; sem ela fica pronta a enviar).
    func whatsapp(_ phone: String, _ text: String) {
        let digits = phone.filter(\.isNumber)
        var c = URLComponents(); c.scheme = "whatsapp"; c.host = "send"
        c.queryItems = [URLQueryItem(name: "phone", value: digits), URLQueryItem(name: "text", value: text)]
        guard !digits.isEmpty, let u = c.url else { return }
        let trusted = AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary)
        m.sending = trusted
        NSWorkspace.shared.open(u)
        guard trusted else {
            m.card?.title = "pronta"
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) {
                self.speak("Deixei a mensagem escrita no WhatsApp, só falta carregares Enter. Para eu enviar sozinho, liga o Agente AMG em Acessibilidade.", thenListen: false)
            }
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.4) {
            let front = NSWorkspace.shared.frontmostApplication?.bundleIdentifier
            if front == "net.whatsapp.WhatsApp" {
                let src = CGEventSource(stateID: .hidSystemState)
                CGEvent(keyboardEventSource: src, virtualKey: CGKeyCode(kVK_Return), keyDown: true)?.post(tap: .cghidEventTap)
                CGEvent(keyboardEventSource: src, virtualKey: CGKeyCode(kVK_Return), keyDown: false)?.post(tap: .cghidEventTap)
            } else {
                self.m.card?.title = "pronta"
            }
            self.m.sending = false
        }
    }

    // MARK: ligar e iMessage (15 Dez)
    // David: «liga ao Marco pelo FaceTime» e o Farol dizia que não percebia. Agora o Hub percebe a ordem sem IA, pergunta
    // «Qual Marco?» e «Como ligo?» quando há dúvida, e aqui faz-se a chamada a sério: o macOS pergunta «Ligar?» num aviso
    // antes de cada chamada FaceTime ou pelo iPhone, e o Farol carrega nesse botão sozinho (precisa da Acessibilidade).
    // No WhatsApp abre a conversa e carrega no botão da chamada. Conta sempre a verdade: se não carregou, diz.

    func phoneCall(_ via: String, _ phone: String, _ name: String) {
        let digits = phone.filter(\.isNumber)
        let first = name.split(separator: " ").first.map(String.init) ?? name
        m.calling = ""
        guard !digits.isEmpty else { handsReport(false, "Não tenho o número de \(first)."); return }
        let trusted = AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary)
        if via.hasPrefix("whatsapp") {
            guard isInstalled("net.whatsapp.WhatsApp") else {
                handsReport(false, "O WhatsApp não está instalado neste Mac. Queres que ligue pelo FaceTime?"); return
            }
            open("whatsapp://send?phone=\(digits)")
            guard trusted else {
                m.calling = "carrega em ligar"
                handsReport(false, "Abri a conversa com \(first) no WhatsApp. Carrega no botão da chamada; para eu carregar sozinho, liga o Agente AMG em Acessibilidade.")
                return
            }
            let video = via == "whatsapp_video"
            let exact = video ? ["videochamada", "video call", "chamada de vídeo", "videollamada"]
                              : ["chamada de voz", "voice call", "chamada de áudio", "audio call", "llamada de voz"]
            hands.pressWhenSeen(apps: ["net.whatsapp.WhatsApp"], labels: exact + ["ligar", "call", "chamar"], timeout: 9, after: 1.8) { ok, label, _ in
                guard ok else {
                    self.m.calling = "carrega em ligar"
                    self.handsReport(false, "Abri a conversa com \(first) no WhatsApp, mas não encontrei o botão da chamada. Carrega tu nele.")
                    return
                }
                // o botão «Ligar» do WhatsApp às vezes abre um menu (voz ou vídeo): escolhe o que ele pediu
                if !exact.map(jfold).contains(jfold(label)) {
                    self.hands.pressWhenSeen(apps: ["net.whatsapp.WhatsApp"], labels: exact, timeout: 2.5, after: 0.5) { _, _, _ in }
                }
                self.m.calling = "a chamar ✓"
                self.handsReport(true, "A ligar a \(first) pelo WhatsApp.")
            }
            return
        }
        let scheme = via == "facetime_audio" ? "facetime-audio" : via == "phone" ? "tel" : "facetime"
        open("\(scheme)://+\(digits)")
        let how = via == "phone" ? "pelo iPhone" : "pelo FaceTime"
        guard trusted else {
            m.calling = "carrega em ligar"
            handsReport(false, "Carrega em «Ligar» no aviso que apareceu. Para eu carregar sozinho, liga o Agente AMG em Acessibilidade.")
            return
        }
        // o aviso «Ligar?» é do Centro de Notificações; com o FaceTime já aberto pode vir na janela dele
        hands.pressWhenSeen(apps: ["com.apple.notificationcenterui", "com.apple.FaceTime", "com.apple.TelephonyUtilities"],
                            labels: ["ligar", "call", "chamar", "llamar"],
                            done: ["terminar", "end", "end call", "terminar chamada", "desligar"], timeout: 10, after: 0.5) { ok, _, already in
            if ok {
                self.m.calling = already ? "em chamada ✓" : "a chamar ✓"
                self.handsReport(true, "A ligar a \(first) \(how).")
            } else {
                self.m.calling = "carrega em ligar"
                self.handsReport(false, "Abri a chamada para \(first), mas não vi o botão «Ligar». Carrega tu nele.")
            }
        }
    }

    /// Manda pela app Mensagens (iMessage). A primeira vez o macOS pergunta se o Agente AMG pode controlar as Mensagens.
    func imessage(_ phone: String, _ text: String, _ name: String) {
        let digits = phone.filter(\.isNumber)
        let first = name.split(separator: " ").first.map(String.init) ?? name
        guard !digits.isEmpty, !text.isEmpty else { return }
        m.sending = true
        background {
            let out = osa("""
            on run argv
                try
                    tell application "Messages"
                        set s to 1st account whose service type = iMessage
                        send (item 2 of argv) to participant (item 1 of argv) of s
                    end tell
                    return "ok"
                on error e
                    return "ERR:" & e
                end try
            end run
            """, ["+" + digits, text])
            DispatchQueue.main.async {
                self.m.sending = false
                if out == "ok" {
                    self.handsReport(true, "Mandei a mensagem a \(first) por iMessage.")
                } else {
                    flog("imessage: \(out.prefix(160))")
                    self.m.card?.ok = false
                    self.m.card?.title = "não foi"
                    let why = out.contains("-1743") || out.lowercased().contains("not allowed") || out.lowercased().contains("não tem permissão")
                        ? "O Mac não me deixa usar as Mensagens. Em Definições, Privacidade e segurança, Automatização, liga as Mensagens para o Agente AMG."
                        : "Não consegui mandar por iMessage para \(first). Queres que mande pelo WhatsApp?"
                    self.handsReport(false, why)
                }
            }
        }
    }

    // MARK: contactos do WhatsApp (ficam neste Mac: ~/.team-agent/farol, nunca na base de dados nem na nuvem)

    var waChats: [[String: Any]] = []   // as conversas recentes (o painel do entalhe mostra-as, como o WhatsApp)
    var waSyncedAt = Date.distantPast

    func syncContacts() {
        waSyncedAt = Date()
        background {
            guard let rows = self.readWhatsApp(), !rows.isEmpty else { flog("whatsapp: sem contactos (o macOS deixou ler o WhatsApp?)"); return }
            let chats = self.waChats
            DispatchQueue.main.async { self.call("api/farol/contacts", ["contacts": rows, "chats": chats], timeout: 30) { _ in } }
        }
    }

    func readWhatsApp() -> [[String: Any]]? {
        let fm = FileManager.default
        let wa = NSHomeDirectory() + "/Library/Group Containers/group.net.whatsapp.WhatsApp.shared"
        let tmp = NSTemporaryDirectory() + "farol-wa-\(UUID().uuidString)"
        guard (try? fm.createDirectory(atPath: tmp, withIntermediateDirectories: true)) != nil else { return nil }
        defer { try? fm.removeItem(atPath: tmp) }
        for db in ["ContactsV2.sqlite", "ChatStorage.sqlite"] {      // cópia: nunca mexer na base do WhatsApp
            for ext in ["", "-wal", "-shm"] { try? fm.copyItem(atPath: "\(wa)/\(db)\(ext)", toPath: "\(tmp)/\(db)\(ext)") }
        }
        var chats: [[String: Any]] = []
        query("\(tmp)/ChatStorage.sqlite", """
              select ZPARTNERNAME, ZLASTMESSAGETEXT, ZLASTMESSAGEDATE, ZUNREADCOUNT, ZCONTACTJID, ZSESSIONTYPE from ZWACHATSESSION
              where ZLASTMESSAGEDATE is not null order by ZLASTMESSAGEDATE desc limit 40
              """) { r in
            guard let name = r[0] as? String else { return }
            chats.append(["name": name, "text": (r[1] as? String ?? "").prefix(160).description,
                          "at": ((r[2] as? Double) ?? 0) + 978_307_200, "unread": Int((r[3] as? Double) ?? 0),
                          "phone": String((r[4] as? String ?? "").split(separator: "@").first ?? ""), "group": ((r[5] as? Double) ?? 0) == 1])
        }
        waChats = chats
        var last: [String: Double] = [:]
        query("\(tmp)/ChatStorage.sqlite", "select ZCONTACTJID, ZLASTMESSAGEDATE from ZWACHATSESSION where ZSESSIONTYPE = 0") { r in
            if let jid = r[0] as? String { last[jid] = ((r[1] as? Double) ?? 0) + 978_307_200 }
        }
        // a foto mais recente de cada número (Media/Profile/<número>-<hora>.thumb, JPEG)
        var photo: [String: String] = [:]
        let profile = "\(wa)/Media/Profile"
        for f in ((try? fm.contentsOfDirectory(atPath: profile)) ?? []).sorted() where f.hasSuffix(".thumb") {
            if let num = f.split(separator: "-").first, num.allSatisfy(\.isNumber) { photo[String(num)] = f }
        }
        let photos = home + "/photos"
        try? fm.createDirectory(atPath: photos, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        var rows: [[String: Any]] = []
        query("\(tmp)/ContactsV2.sqlite",
              "select ZFULLNAME, ZWHATSAPPID, ZLID from ZWAADDRESSBOOKCONTACT where ZFULLNAME is not null and ZWHATSAPPID like '%@s.whatsapp.net'") { r in
            guard let name = r[0] as? String, let jid = r[1] as? String else { return }
            let lid = r[2] as? String ?? ""
            let num = String(jid.split(separator: "@")[0])
            let lnum = lid.split(separator: "@").first.map(String.init) ?? ""
            var row: [String: Any] = ["name": name, "phone": num,
                                      "last": Swift.max(last[jid] ?? 0, lid.isEmpty ? 0 : last[lid] ?? 0)]
            if let f = photo[num] ?? photo[lnum] {
                let dest = "\(photos)/\(num).jpg"
                try? fm.removeItem(atPath: dest)
                if (try? fm.copyItem(atPath: "\(profile)/\(f)", toPath: dest)) != nil { row["photo"] = "\(num).jpg" }
            }
            rows.append(row)
        }
        return rows
    }

    func query(_ path: String, _ sql: String, _ each: ([Any?]) -> Void) {
        var db: OpaquePointer?
        guard sqlite3_open_v2(path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { sqlite3_close(db); return }
        defer { sqlite3_close(db) }
        var st: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &st, nil) == SQLITE_OK else { return }
        defer { sqlite3_finalize(st) }
        while sqlite3_step(st) == SQLITE_ROW {
            var row: [Any?] = []
            for i in 0..<sqlite3_column_count(st) {
                switch sqlite3_column_type(st, i) {
                case SQLITE_INTEGER, SQLITE_FLOAT: row.append(sqlite3_column_double(st, i))
                case SQLITE_TEXT: row.append(String(cString: sqlite3_column_text(st, i)))
                default: row.append(nil)
                }
            }
            each(row)
        }
    }
}

// MARK: - ajudantes

/// O nome do agente neste computador (19 dez, David: «eu quero o meu Jarvis... só os melhoramentos»). Vem de
/// `~/.team-agent/farol/config.json` → `"nome"` (o mesmo ficheiro que o Hub lê); sem ele é «Farol». Lido uma vez ao arrancar.
enum AgentName {
    static let value: String = {
        let path = NSHomeDirectory() + "/.team-agent/farol/config.json"
        guard let data = FileManager.default.contents(atPath: path),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let n = (obj["nome"] as? String)?.trimmingCharacters(in: .whitespaces), !n.isEmpty else { return "Farol" }
        return String(n.prefix(20))
    }()
}

/// Diário curto do Farol (~/.team-agent/farol/farol.log), para perceber o que correu mal sem abrir nada.
func flog(_ line: String) {
    let path = NSHomeDirectory() + "/.team-agent/farol/farol.log"
    let f = ISO8601DateFormatter()
    f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    let stamp = f.string(from: Date())
    guard let data = "\(stamp) \(line)\n".data(using: .utf8) else { return }
    if let h = FileHandle(forWritingAtPath: path) { h.seekToEndOfFile(); h.write(data); h.closeFile() }
    else { try? data.write(to: URL(fileURLWithPath: path)) }
}

func background(_ work: @escaping () -> Void) { DispatchQueue.global(qos: .userInitiated).async(execute: work) }

@discardableResult
func shell(_ path: String, _ args: [String]) -> Int32 {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: path)
    p.arguments = args
    p.standardOutput = FileHandle.nullDevice
    p.standardError = FileHandle.nullDevice
    do { try p.run() } catch { return -1 }
    p.waitUntilExit()
    return p.terminationStatus
}

/// AppleScript pelo osascript (a permissão de «controlar o Spotify/Lembretes» fica em nome do Agente AMG).
@discardableResult
func osa(_ source: String, _ args: [String] = []) -> String {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
    p.arguments = ["-e", source] + args
    let out = Pipe()
    p.standardOutput = out
    p.standardError = FileHandle.nullDevice
    do { try p.run() } catch { return "" }
    let data = out.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
}

/// O ouvido à prova, sem microfone e sem som: passa ~/.team-agent/farol/teste.wav pelo mesmo reconhecimento da chamada,
/// ao ritmo da fala, e escreve no registo o que ficou.
enum FarolEarTest {
    static var ear: FarolEar?
    static func run() {
        let url = URL(fileURLWithPath: NSHomeDirectory() + "/.team-agent/farol/teste.wav")
        guard ear == nil, let file = try? AVAudioFile(forReading: url) else { return }
        let e = FarolEar()
        ear = e
        e.fresh()
        let rate = file.processingFormat.sampleRate
        DispatchQueue.global().async {
            while file.framePosition < file.length,
                  let b = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: 1024),
                  (try? file.read(into: b)) != nil, b.frameLength > 0 {
                e.lock.lock(); let r = e.feed; e.keep(b); e.lock.unlock()
                r?.append(b)
                Thread.sleep(forTimeInterval: Double(b.frameLength) / rate)
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
                flog("teste do ouvido (Apple): «\(e.lastText)»")
                if let wav = e.wav() { Farol.shared.hear(wav) { flog("teste do ouvido (Whisper): «\($0 ?? "nada")»") } }
                e.stop()
                ear = nil
            }
        }
    }
}


/// Uma barra do Mac (cartão «pc»): o número grande, o nome e a barra; vermelha acima de 85 %.
struct FGauge: View {
    var label: String
    var value: Int
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("\(value)%").font(.system(size: 20, weight: .bold)).monospacedDigit().foregroundColor(FC.text)
            Text(label).font(.system(size: 10.5, weight: .semibold)).foregroundColor(FC.dim)
            GeometryReader { g in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.white.opacity(0.1))
                    Capsule().fill(value > 85 ? Color(red: 0.88, green: 0.02, blue: 0) : Color(red: 0.435, green: 0.659, blue: 1.0))
                        .frame(width: g.size.width * CGFloat(min(100, max(0, value))) / 100)
                }
            }.frame(height: 4)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}
