import Cocoa
import SwiftUI
import Combine

// O olho do Farol (28 dez, Marco): a esfera no topo do ecrã, no entalhe e na cápsula da chamada. Mostra o estado
// verdadeiro: parado (azul apagado, pisca), a ouvir (azul forte, abre e segue o microfone), a pensar (âmbar, arco a
// rodar), a falar (branco, pulsa com o som da resposta), sem microfone (cinzento, meio fechado). Um ponto verde quando
// há uma sessão do Claude mesmo a trabalhar. É tudo Core Animation: parado, a app não redesenha nada.

enum FEyeState: String {
    case idle = "parado", listening = "a ouvir", thinking = "a pensar", speaking = "a falar", muted = "em silêncio"

    static func of(_ m: FarolModel) -> FEyeState {
        if m.light.speaking { return .speaking }
        // Em silêncio o trabalho continua: a pensar / a trabalhar mantém-se à vista.
        if m.phase == .thinking || m.light.working || m.light.preparing { return .thinking }
        if m.muted { return .muted }
        // a fase fica em «a ouvir» depois de fechar: só conta com o Farol à vista
        if m.light.visible && m.phase == .listening { return .listening }
        return .idle
    }

    var color: NSColor {
        switch self {
        case .idle: return NSColor(srgbRed: 0.34, green: 0.52, blue: 0.80, alpha: 1)
        case .listening: return NSColor(srgbRed: 0.22, green: 0.55, blue: 1.00, alpha: 1)
        case .thinking: return NSColor(srgbRed: 0.93, green: 0.70, blue: 0.30, alpha: 1)
        case .speaking: return NSColor(srgbRed: 0.95, green: 0.97, blue: 1.00, alpha: 1)
        case .muted: return NSColor(white: 0.45, alpha: 1)
        }
    }

    /// O tamanho da íris (fração do olho).
    var iris: CGFloat {
        switch self {
        case .idle: return 0.44
        case .listening: return 0.66
        case .thinking: return 0.40
        case .speaking: return 0.60
        case .muted: return 0.44
        }
    }
}

/// Há alguma sessão do Claude Code a trabalhar neste Mac? Lê o que o próprio Claude escreve em ~/.claude/sessions
/// (o cérebro do Farol, `sdk-cli`, não conta). De 4 em 4 s, fora do ecrã.
final class FClaudeBusy: ObservableObject {
    static let shared = FClaudeBusy()
    @Published var busy = false
    private var timer: Timer?

    private init() {
        read()
        timer = Timer.scheduledTimer(withTimeInterval: 4, repeats: true) { [weak self] _ in self?.read() }
        timer?.tolerance = 1
    }

    private func read() {
        DispatchQueue.global(qos: .utility).async {
            let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".claude/sessions")
            let files = (try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? []
            let busy = files.contains { f in
                guard f.pathExtension == "json", let pid = Int32(f.deletingPathExtension().lastPathComponent),
                      kill(pid, 0) == 0,   // um processo que já morreu deixa o ficheiro para trás
                      let d = try? Data(contentsOf: f),
                      let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { return false }
                return j["status"] as? String == "busy" && j["entrypoint"] as? String != "sdk-cli"
            }
            DispatchQueue.main.async { if self.busy != busy { self.busy = busy } }
        }
    }
}

final class FEyeView: NSView {
    private let eye = CALayer()        // tudo o que pisca
    private let halo = CAGradientLayer()
    private let rim = CAShapeLayer()
    private let arc = CAShapeLayer()
    private let iris = CAShapeLayer()
    private let pupil = CAShapeLayer()
    private let glint = CAShapeLayer()
    private let dot = CAShapeLayer()   // o Claude a trabalhar
    private(set) var state = FEyeState.idle
    private var blinkLater: DispatchWorkItem?
    private var subs: Set<AnyCancellable> = []
    private let model: FarolModel
    private let size: CGFloat
    private let log: Bool

    init(model: FarolModel, size: CGFloat, log: Bool) {
        self.model = model
        self.size = size
        self.log = log
        super.init(frame: NSRect(x: 0, y: 0, width: size, height: size))
        wantsLayer = true
        build()
        apply(FEyeState.of(model), animated: false)
        // @Published avisa antes de o valor mudar: ler no turno seguinte
        let changes: [AnyPublisher<Void, Never>] = [
            model.$phase.map { _ in () }.eraseToAnyPublisher(),
            model.$muted.map { _ in () }.eraseToAnyPublisher(),
            model.light.$speaking.map { _ in () }.eraseToAnyPublisher(),
            model.light.$preparing.map { _ in () }.eraseToAnyPublisher(),
            model.light.$working.map { _ in () }.eraseToAnyPublisher(),
            model.light.$visible.map { _ in () }.eraseToAnyPublisher(),
        ]
        Publishers.MergeMany(changes).receive(on: DispatchQueue.main).sink { [weak self] in
            guard let self else { return }
            let s = FEyeState.of(self.model)
            if s != self.state { self.apply(s, animated: true) }
        }.store(in: &subs)
        model.light.$energy.receive(on: DispatchQueue.main).sink { [weak self] e in self?.hear(e) }.store(in: &subs)
        FClaudeBusy.shared.$busy.receive(on: DispatchQueue.main).sink { [weak self] b in
            self?.dot.opacity = b ? 1 : 0
        }.store(in: &subs)
        blinkSoon()
    }

    required init?(coder: NSCoder) { fatalError() }
    deinit { blinkLater?.cancel() }

    // o clique é do botão SwiftUI por baixo
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
    override var intrinsicContentSize: NSSize { NSSize(width: size, height: size) }

    // ao voltar à janela o AppKit tira as animações: voltam a pôr-se
    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if window != nil { apply(state, animated: false) }
    }

    private func circle(_ d: CGFloat) -> CGPath {
        CGPath(ellipseIn: CGRect(x: (size - d) / 2, y: (size - d) / 2, width: d, height: d), transform: nil)
    }

    private func build() {
        let box = CGRect(x: 0, y: 0, width: size, height: size)
        eye.frame = box
        halo.frame = box
        halo.type = .radial
        halo.startPoint = CGPoint(x: 0.5, y: 0.5)
        halo.endPoint = CGPoint(x: 1, y: 1)
        for l in [rim, arc, iris, pupil, glint, dot] { l.frame = box }
        rim.fillColor = NSColor(white: 0.07, alpha: 1).cgColor
        rim.path = circle(size * 0.90)
        arc.fillColor = nil
        arc.lineCap = .round
        arc.lineWidth = max(1.6, size * 0.075)
        arc.path = circle(size * 0.68)
        arc.strokeStart = 0
        arc.strokeEnd = 0.30
        glint.path = CGPath(ellipseIn: CGRect(x: size * 0.53, y: size * 0.54, width: size * 0.11, height: size * 0.11), transform: nil)
        glint.fillColor = NSColor(white: 1, alpha: 0.9).cgColor
        let d = max(4.5, size * 0.22)
        dot.path = CGPath(ellipseIn: CGRect(x: size - d, y: 0, width: d, height: d), transform: nil)
        dot.fillColor = NSColor(srgbRed: 0.24, green: 0.82, blue: 0.45, alpha: 1).cgColor
        dot.strokeColor = NSColor.black.cgColor
        dot.lineWidth = 1
        dot.opacity = 0
        for l in [halo, rim, arc, iris, pupil, glint] as [CALayer] { eye.addSublayer(l) }
        layer?.addSublayer(eye)
        layer?.addSublayer(dot)
        layer?.masksToBounds = false
    }

    private func apply(_ s: FEyeState, animated: Bool) {
        let was = state
        state = s
        if log && animated && was != s { flog("olho: \(s.rawValue)") }
        let c = s.color
        CATransaction.begin()
        CATransaction.setAnimationDuration(animated ? 0.28 : 0)
        CATransaction.setDisableActions(!animated)
        halo.colors = [c.withAlphaComponent(0.55).cgColor, c.withAlphaComponent(0).cgColor]
        halo.opacity = s == .idle ? 0.35 : s == .muted ? 0 : 0.85
        rim.strokeColor = c.withAlphaComponent(s == .idle ? 0.55 : 0.95).cgColor
        rim.lineWidth = s == .listening || s == .speaking ? max(1.4, size * 0.07) : max(1, size * 0.045)
        iris.path = circle(size * s.iris)
        iris.fillColor = c.cgColor
        iris.opacity = s == .thinking ? 0 : s == .idle ? 0.85 : 1
        arc.strokeColor = c.cgColor
        arc.opacity = s == .thinking ? 1 : 0
        pupil.path = circle(size * (s == .speaking ? 0 : s == .thinking ? 0.22 : s.iris * 0.45))
        pupil.fillColor = (s == .thinking ? c : NSColor(white: 0.03, alpha: 1)).cgColor
        glint.opacity = s == .speaking || s == .thinking ? 0 : 0.85
        eye.transform = s == .muted ? CATransform3DMakeScale(1, 0.38, 1) : CATransform3DIdentity
        iris.transform = CATransform3DIdentity
        halo.transform = CATransform3DIdentity
        CATransaction.commit()

        arc.removeAllAnimations()
        pupil.removeAllAnimations()
        rim.removeAnimation(forKey: "breath")
        if s == .idle {
            // respiração lenta: quem a faz é o servidor gráfico, a app fica parada
            let a = CABasicAnimation(keyPath: "opacity")
            a.fromValue = 1; a.toValue = 0.55; a.duration = 2.6; a.autoreverses = true; a.repeatCount = .infinity
            a.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
            a.preferredFrameRateRange = CAFrameRateRange(minimum: 10, maximum: 20, preferred: 15)
            rim.add(a, forKey: "breath")
        }
        if s == .thinking {
            let r = CABasicAnimation(keyPath: "transform.rotation.z")
            r.fromValue = 0; r.toValue = -2 * Double.pi; r.duration = 1.8; r.repeatCount = .infinity
            arc.add(r, forKey: "spin")
            let p = CAKeyframeAnimation(keyPath: "transform.translation")
            let k = size * 0.07
            p.values = [CGSize(width: -k, height: 0), CGSize(width: 0, height: k), CGSize(width: k, height: 0),
                        CGSize(width: 0, height: -k), CGSize(width: -k, height: 0)].map { NSValue(size: $0) }
            p.duration = 2.9; p.repeatCount = .infinity; p.calculationMode = .cubicPaced
            pupil.add(p, forKey: "drift")
        }
    }

    /// O volume verdadeiro (microfone ou voz da resposta): a íris e o halo crescem com ele.
    private func hear(_ e: CGFloat) {
        guard state == .listening || state == .speaking else { return }
        let k = state == .speaking ? 0.55 : 0.38
        CATransaction.begin()
        CATransaction.setAnimationDuration(0.06)
        iris.transform = CATransform3DMakeScale(1 + e * k, 1 + e * k, 1)
        pupil.transform = CATransform3DMakeScale(1 + e * 0.2, 1 + e * 0.2, 1)
        halo.transform = CATransform3DMakeScale(1 + e * 0.7, 1 + e * 0.7, 1)
        CATransaction.commit()
    }

    /// Piscar: de 3 em 3 a 7 em 7 s, às vezes duas vezes. É só enfeite; o estado vem sempre do Farol.
    private func blinkSoon() {
        let w = DispatchWorkItem { [weak self] in
            guard let self else { return }
            if let win = self.window, win.isVisible, win.alphaValue > 0.01, self.state == .idle || self.state == .listening {
                let a = CAKeyframeAnimation(keyPath: "transform.scale.y")
                let twice = Int.random(in: 0..<5) == 0
                a.values = twice ? [1, 0.08, 1, 0.08, 1] : [1, 0.08, 1]
                a.duration = twice ? 0.42 : 0.2
                self.eye.add(a, forKey: "blink")
            }
            self.blinkSoon()
        }
        blinkLater = w
        DispatchQueue.main.asyncAfter(deadline: .now() + .random(in: 3...7), execute: w)
    }
}

struct FEye: NSViewRepresentable {
    var size: CGFloat
    var log = false   // só um dos olhos escreve no registo
    func makeNSView(context: Context) -> FEyeView { FEyeView(model: Farol.shared.m, size: size, log: log) }
    func updateNSView(_ v: FEyeView, context: Context) {}
    func sizeThatFits(_ proposal: ProposedViewSize, nsView: FEyeView, context: Context) -> CGSize? {
        CGSize(width: size, height: size)
    }
}
