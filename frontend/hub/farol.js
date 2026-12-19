// O Farol no telemóvel (14 dez 2026, David: «tudo interligado: o meu PC, o meu telemóvel e tudo o que eu pedir ao Farol»).
// The same Farol as the pill on the Mac (mac/farol.swift, routers/farol.py), the same brain and the same history: the
// big button records, Whisper on the Mac writes it down (/api/cerebro/voice), the brain answers (/api/farol/ask with
// device "phone") and Duarte reads it (/api/farol/voice). What only the Mac can do (music, volume, timers, reminders) waits
// in the Mac's queue; a link, a search, a page of the Hub or a WhatsApp ready to send become a button here, one tap away.
// The glass is the widget's (window.py clear_glass): dark tint, white gradient, the top sheen and the bright top rim.
(function () {
  const st = { bot: null, pending: "", poll: 0, rows: "", phase: "idle", rec: null, ctx: null, src: null, card: null, links: [], said: "", heard: "", turn: 0, raf: 0 };
  const $j = (id) => document.getElementById(id);
  const PHASE = { idle: "Carrega e fala", listening: "A ouvir…", writing: "A escrever o que disseste…", thinking: "A pensar…", speaking: "" };
  const SKY = { 0: "sun", 1: "sun", 2: "cloud", 3: "cloud", 45: "fog", 48: "fog" };
  const GLYPH = {
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
    stop: '<rect x="7" y="7" width="10" height="10" rx="2.5"/>',
    send: '<path d="M12 19V5M6 11l6-6 6 6"/>',
    camera: '<path d="M4 8.5A1.5 1.5 0 0 1 5.5 7h2.2l1.5-2h5.6l1.5 2h2.2A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z"/><circle cx="12" cy="12.8" r="3.4"/>',
    link: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    place: '<path d="M20 4 4 10.8l7.1 2.1 2.1 7.1z"/>',
    chat: '<path d="M4 19l1.4-3.6A8 8 0 1 1 8.6 19.2z"/>',
    phone: '<path d="M6.6 3.5h2.6l1.4 4-2 1.3a11 11 0 0 0 6.6 6.6l1.3-2 4 1.4v2.6a2 2 0 0 1-2.2 2A16.5 16.5 0 0 1 4.6 5.7a2 2 0 0 1 2-2.2z"/>',
    video: '<rect x="3" y="6.5" width="12.5" height="11" rx="2.5"/><path d="M15.5 10.5 21 7.5v9l-5.5-3"/>',
    iphone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    ask: '<path d="M9.2 9a2.9 2.9 0 1 1 4.1 2.6c-.8.4-1.3 1.1-1.3 2V14.5M12 18h.01"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/>',
    cloud: '<path d="M7 18a4.5 4.5 0 0 1-.4-9A6 6 0 0 1 18 10a4 4 0 0 1 0 8z"/>',
    fog: '<path d="M7 14a4.5 4.5 0 0 1-.4-9A6 6 0 0 1 18 6a4 4 0 0 1 .5 8M5 18h14M7 21h10"/>',
    rain: '<path d="M7 15a4.5 4.5 0 0 1-.4-9A6 6 0 0 1 18 7a4 4 0 0 1 0 8zM9 18l-1 3M13 18l-1 3M17 18l-1 3"/>',
  };
  // the Mac's SF Symbols on the cards (the ways to call), as the page's own glyphs
  const SYMBOL = { "video.fill": "video", "phone.fill": "phone", "iphone": "iphone", "bubble.left.fill": "chat" };
  const svg = (name, cls = "") => `<svg class="fr-g ${cls}" viewBox="0 0 24 24">${GLYPH[name] || ""}</svg>`;

  /* ---------- talking to the Hub: never through the offline outbox (a «sim» replayed later would send a message) ---------- */
  async function post(path, body, raw = false, again = true) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": raw ? body.type : "application/json", Authorization: `Bearer ${token}` },
                                  body: raw ? body : JSON.stringify(body) });
    if (r.status === 401 && again && await renewToken()) return post(path, body, raw, false);
    return r;
  }

  // the Hub of this Mac, seen on this Mac: the call is the app's, not the page's (the widget's window has no microphone)
  const onMac = () => /Mac/.test(navigator.platform) && ["127.0.0.1", "localhost"].includes(location.hostname) && !document.documentElement.classList.contains("is-phone");
  async function ring() {
    try {
      const r = await post("/api/farol/call", {});
      if (!r.ok) throw new Error((await r.json()).detail || r.status);
    } catch (e) { says(`${t("Não consegui ligar.")} ${e.message || ""}`); }
  }

  /* ---------- the page: header, the Farol, the conversation and the box fixed at the bottom ---------- */
  const ORB_STATE = { idle: "idle", listening: "listening", writing: "thinking", thinking: "thinking", speaking: "speaking" };
  // 18 dez, Marco: o robô era «nojento». No lugar dele o orbe do painel (farol-hud.html), pequeno e leve: 520 pontos,
  // arrays fixos, ecrã a 1,5× no máximo, e o rAF pára quando a página se esconde ou sai do #/farol.
  const ORB = { idle: [111, 168, 255], listening: [70, 140, 255], thinking: [227, 189, 107], speaking: [238, 245, 255] };
  function orbMount(cv) {
    const cx = cv.getContext("2d"), N = 520, P = new Float32Array(N * 4), L = [];
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), th = i * Math.PI * (3 - Math.sqrt(5));
      P[i * 4] = Math.cos(th) * r; P[i * 4 + 1] = y; P[i * 4 + 2] = Math.sin(th) * r; P[i * 4 + 3] = Math.random() * 6.28;
    }
    for (let i = 0; i < N; i += 2) for (const d of [13, 21, 34]) if (i + d < N) L.push(i, i + d);
    const LK = Uint16Array.from(L), X = new Float32Array(N), Y = new Float32Array(N), Z = new Float32Array(N);
    const o = { level: 0, target: 0, state: "idle", rot: 0, col: ORB.idle.slice() };
    let W = 0, H = 0, raf = 0, last = 0, tick = 0;
    const size = () => { const d = Math.min(1.5, devicePixelRatio || 1); W = cv.clientWidth; H = cv.clientHeight; cv.width = W * d | 0; cv.height = H * d | 0; cx.setTransform(d, 0, 0, d, 0, 0); };
    function frame(now) {
      if (!cv.isConnected) { stop(); return; }
      if (document.hidden) { raf = 0; return; }
      raf = requestAnimationFrame(frame);
      const dt = Math.min(0.05, (now - (last || now)) / 1000); last = now;
      if (W !== cv.clientWidth || H !== cv.clientHeight) size();
      const lvl = parseFloat(cv.closest("[data-phase]")?.style.getPropertyValue("--lvl")) || 0;
      o.target = Math.max(o.target * Math.pow(0.02, dt), lvl);
      o.level += (o.target - o.level) * Math.min(1, dt * 14);
      const want = ORB[o.state] || ORB.idle;
      for (let i = 0; i < 3; i++) o.col[i] += (want[i] - o.col[i]) * Math.min(1, dt * 4);
      o.rot += dt * ((o.state === "thinking" ? 1.4 : o.state === "speaking" ? 0.5 : o.state === "listening" ? 0.35 : 0.16) + o.level * 1.2);
      const t = now / 1000, R = Math.min(W, H) * 0.4 * (1 + Math.sin(t * 1.3) * 0.015) * (1 + o.level * 0.15), ox = W / 2, oy = H / 2;
      const r = o.col[0] | 0, g = o.col[1] | 0, b = o.col[2] | 0, lv = o.level * 0.22, think = o.state === "thinking" ? 0.03 : 0;
      const cr = Math.cos(o.rot), sr = Math.sin(o.rot), ct = Math.cos(0.35), stl = Math.sin(0.35);
      cx.clearRect(0, 0, W, H);
      for (let i = 0; i < N; i++) {
        const px = P[i * 4], py = P[i * 4 + 1], pz = P[i * 4 + 2], n = P[i * 4 + 3];
        const wob = 1 + (lv ? lv * Math.sin(n + t * 6 + py * 5) : 0) + (think ? think * Math.sin(n + t * 9) : 0);
        const x = px * cr - pz * sr; let z = px * sr + pz * cr;
        const y = py * ct - z * stl; z = py * stl + z * ct;
        const f = 2.6 / (2.6 + z) * R * wob;
        X[i] = ox + x * f; Y[i] = oy + y * f; Z[i] = z;
      }
      cx.beginPath();
      for (let j = 0; j < LK.length; j += 2) { const a = LK[j], c = LK[j + 1]; if (Z[a] > 0.2 || Z[c] > 0.2) continue; cx.moveTo(X[a], Y[a]); cx.lineTo(X[c], Y[c]); }
      cx.lineWidth = 0.6; cx.strokeStyle = `rgba(${r},${g},${b},${0.08 + o.level * 0.2})`; cx.stroke();
      for (let k = 0; k < 4; k++) {   // 4 camadas de profundidade: 4 cores por frame, não 520
        const lo = 1 - (k + 1) / 2, hi = 1 - k / 2, depth = (k + 0.5) / 4, s = 0.9 + depth * 1.7, h = s / 2;
        cx.fillStyle = `rgba(${r},${g},${b},${(0.2 + depth * 0.8).toFixed(2)})`; cx.beginPath();
        for (let i = 0; i < N; i++) if (Z[i] > lo - 1e-6 && Z[i] <= hi) cx.rect(X[i] - h, Y[i] - h, s, s);
        cx.fill();
      }
      if (o.level > 0.02) { cx.beginPath(); cx.arc(ox, oy, R * (1.18 + o.level * 0.3), 0, 6.283); cx.strokeStyle = `rgba(${r},${g},${b},${o.level * 0.5})`; cx.lineWidth = 1.2; cx.stroke(); }
      if (++tick % 30 === 0) clock();
    }
    const clock = () => {
      const d = new Date(), tm = $j("fr-time"), dt = $j("fr-date");
      if (tm) tm.textContent = d.toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" });
      if (dt) dt.textContent = `${d.toLocaleDateString("pt-PT", { weekday: "long" })} · ${d.getDate()} ${"jan fev mar abr mai jun jul ago set out nov dez".split(" ")[d.getMonth()]}`;
    };
    const start = () => { if (!raf && !document.hidden && cv.isConnected) { last = 0; raf = requestAnimationFrame(frame); } };
    const stop = () => { cancelAnimationFrame(raf); raf = 0; document.removeEventListener("visibilitychange", start); };
    document.addEventListener("visibilitychange", start);
    clock(); size(); start();
    return { set(s) { o.state = ORB[s] ? s : "idle"; if (s !== "idle") o.target = Math.max(o.target, 0.25); }, stop };
  }
  function shell() {
    return `<header class="fr-head">
        <div><h2>FAROL</h2><p>${esc(t("Cérebro da operação"))}</p></div>
        <span class="fr-online"><i></i>online</span>
        <button class="fr-new" type="button" data-fr-forget>${esc(t("Nova conversa"))}</button>
      </header>
      <section class="fr-hero" id="fr-stage" data-phase="idle">
        <div class="fr-orb"><canvas id="fr-orb" aria-hidden="true"></canvas>
          <div class="fr-clock"><b id="fr-time">--:--</b><small id="fr-date"></small></div></div>
        <div class="fr-speech">
          <p class="fr-say" id="fr-say" aria-live="polite"></p>
          <span class="fr-state" id="fr-state">${esc(t(onMac() ? "Diz «Farol» · ⌥J" : PHASE.idle))}</span>
        </div>
      </section>
      <section class="fr-chat">
        <div class="fr-scroll" id="fr-scroll"><div class="fr-log" id="fr-log">${ui.skeleton(3)}</div><div class="fr-card" id="fr-card"></div></div>
        <form class="fr-type" id="fr-type" autocomplete="off">
          ${onMac() ? "" : `<button class="fr-talk fr-call" id="fr-call" type="button" aria-label="${esc(t("Ligar ao Farol"))}" title="${esc(t("Ligar: ouve sem parar até desligares"))}">${svg("phone")}</button>`}
          <button class="fr-talk" id="fr-talk" type="button" aria-label="${esc(t("Falar com o Farol"))}">${svg("mic")}</button>
          <input id="fr-q" type="text" enterkeyhint="send" placeholder="${esc(t("Diz ao Farol…"))}" aria-label="${esc(t("Pedido ao Farol"))}">
          <label class="fr-cam" id="fr-cam" aria-label="${esc(t("Mostrar uma foto ao Farol"))}">${svg("camera")}<input id="fr-photo" type="file" accept="image/*" capture="environment" hidden></label>
          <button class="fr-send" type="submit" aria-label="${esc(t("Enviar"))}">${svg("send")}</button>
        </form>
      </section>`;
  }

  const down = () => { const el = $j("fr-scroll"); if (el) el.scrollTo({ top: el.scrollHeight, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); };
  function says(text) { const el = $j("fr-say"); if (el) paint(el, esc(text)); }

  function phase(p, text) {
    st.phase = p;
    const stage = $j("fr-stage"); if (!stage) return;
    stage.dataset.phase = p;
    st.bot?.set(ORB_STATE[p] || "idle");
    $j("fr-talk").innerHTML = svg(p === "listening" || p === "speaking" ? "stop" : "mic");
    $j("fr-talk").classList.toggle("on", p === "listening");
    paint($j("fr-state"), esc(t(PHASE[p] || "A responder…")));
    if (text != null) says(text);
  }

  function paintCard() {
    const c = st.card, el = $j("fr-card"); if (!el) return;
    setTimeout(down, 30);
    const links = st.links.map((l) => `<a class="fr-link fr-glass" href="${esc(l.href)}" ${/^https?:/.test(l.href) ? 'target="_blank" rel="noopener"' : ""}>${svg(l.icon || "link")}<span>${esc(l.label)}</span></a>`).join("");
    if (!c) { paint(el, links); return; }
    const face = (p) => p.photo ? `<img src="${esc(p.photo)}" alt="">` : p.icon ? `<b>${svg(SYMBOL[p.icon] || "chat")}</b>` : `<b>${esc((p.name || "?").slice(0, 1))}</b>`;
    const who = (p) => `<span class="fr-who">${face(p)}<span><strong>${esc(p.name || "")}</strong>${p.sub ? `<small>${esc(p.sub)}</small>` : ""}</span></span>`;
    const head = (title) => `<div class="fr-ch">${svg(c.kind === "weather" ? "place" : c.app === "call" ? "phone" : c.app === "ask" ? "ask" : "chat", "fr-app")}<span>${esc(title || "")}</span></div>`;
    let html = "";
    if (c.kind === "weather") {
      const sky = c.code >= 51 ? "rain" : SKY[c.code] || "cloud";
      html = `${head(c.title)}<div class="fr-wx">${svg(sky, "fr-sky")}<div><b>${esc(c.now ?? "–")}°</b><small>${esc(c.sky || "")}</small></div>
        <div class="fr-wx-r"><span>↑ ${esc(c.max)}°  ↓ ${esc(c.min)}°</span><em>${esc(t("chuva"))} ${esc(c.rain)}%</em></div></div>`;
    } else if (c.kind === "choose") {
      html = `${head(c.title)}${c.contact ? who(c.contact) : ""}${(c.options || []).map((o, i) => `<button class="fr-row fr-glass" data-pick="${i}">${who(o)}<span class="fr-chev">›</span></button>`).join("")}`;
    } else if (c.kind === "compose") {
      html = `${head(c.title)}${c.contact ? who(c.contact) : ""}<p class="fr-hint">${esc(t("Diz a mensagem e eu escrevo-a bem."))}</p>`;
    } else if (c.kind === "confirm") {
      html = `${head(c.title)}${c.contact ? who(c.contact) : c.sub ? `<strong class="fr-sub">${esc(c.sub)}</strong>` : ""}
        ${c.text ? `<blockquote>${esc(c.text)}</blockquote>` : ""}
        <div class="fr-yn"><button class="fr-no fr-glass" data-pick="0">${esc(t("Não"))}</button><button class="fr-yes" data-pick="1">${esc(t("Sim"))}</button></div>`;
    } else if (c.kind === "sent") {
      html = `${head(c.title)}<p class="fr-done ${c.ok === false ? "bad" : "ok"}">${esc(c.text || "")}${c.sub ? ` · ${esc(c.sub)}` : ""}</p>`;
    }
    paint(el, html ? `<div class="fr-box fr-glass">${html}</div>${links}` : links);
  }

  /* ---------- one turn ---------- */
  // Skydive's eyes on the phone: a photo of the paper, the screen, the thing; shrunk to ~1600 px so it travels fast.
  async function photo(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((ok, fail) => { const i = new Image(); i.onload = () => ok(i); i.onerror = fail; i.src = url; });
      const k = Math.min(1, 1600 / Math.max(img.naturalWidth, img.naturalHeight));
      const c = Object.assign(document.createElement("canvas"), { width: Math.round(img.naturalWidth * k), height: Math.round(img.naturalHeight * k) });
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      return c.toDataURL("image/jpeg", 0.82);
    } finally { URL.revokeObjectURL(url); }
  }

  async function ask(text, pick, image) {
    stopTalking();
    const mine = ++st.turn;
    st.heard = text || (image ? "📷" : pick == null ? "" : st.card?.kind === "choose" ? `o ${pick + 1}.º` : pick === 1 ? t("sim") : t("não"));
    st.pending = st.heard;
    if (pick == null && !["choose", "compose", "confirm"].includes(st.card?.kind)) st.card = null;
    st.links = []; paintCard();
    phase("thinking");
    paintLog();
    let out;
    try {
      const r = await post("/api/farol/ask", pick == null ? { text, device: "phone", ...(image ? { image } : {}) } : { text: "", pick, device: "phone" });
      out = await r.json();
      if (!r.ok) throw new Error(out.detail || r.status);
    } catch (e) {
      if (mine !== st.turn) return;
      st.pending = "";
      phase("idle", t("Não chego ao Mac agora. O Hub está ligado?"));
      paintLog();
      return;
    }
    if (mine !== st.turn) return;
    st.card = out.card || (["choose", "compose", "confirm"].includes(st.card?.kind) ? null : st.card);
    st.links = phoneActions(out.actions || []);
    $j("fr-cam")?.classList.toggle("want", (out.actions || []).some((a) => a.type === "look"));   // «mostra-me»: the camera lights up
    paintCard();
    phase("speaking", out.say || t("Feito."));
    st.pending = "";
    loadLog();
    await speak(out.say || "", mine);
    if (mine !== st.turn) return;
    if (out.listen || st.call) startRec().catch(() => phase("idle", out.say)); else phase("idle", out.say || t("Feito."));
  }

  // 20 dez, David (Windows): «ligar ao Jarvis» como no Mac: em chamada ouve, responde e volta a ouvir até desligares
  function callPaint() { const b = $j("fr-call"); if (b) { b.classList.toggle("live", !!st.call); b.setAttribute("aria-pressed", st.call ? "true" : "false"); } }
  function callStart() { audio(); st.call = true; callPaint(); if (!st.rec && st.phase !== "thinking" && st.phase !== "speaking") startRec(); }
  function callEnd() { st.call = false; callPaint(); st.turn++; stopRec(); stopTalking(); phase("idle", t("Chamada terminada.")); }

  // What the phone can do itself, as a button (Safari opens nothing without a tap); what is the Mac's, said so.
  function phoneActions(list) {
    const out = [];
    for (const a of list) {
      if (a.where === "mac") continue;
      if (a.type === "open_url" && /^https?:\/\//.test(a.url || "")) out.push({ href: a.url, label: a.url.replace(/^https?:\/\/(www\.)?/, "").split("/")[0] });
      else if (a.type === "search" && a.query) out.push({ href: `https://www.google.com/search?q=${encodeURIComponent(a.query)}`, label: `${t("Pesquisar")} «${a.query}»` });
      else if (a.type === "hub" && a.page) out.push({ href: `#/${a.page}`, label: `${t("Abrir")} ${navOf(a.page)?.entry[0] || a.page}` });
      else if (a.type === "call" && a.phone) {
        const n = String(a.phone).replace(/\D/g, ""), name = (a.name || "").split(" ")[0];
        const via = { facetime: [`facetime:+${n}`, "FaceTime", "video"], facetime_audio: [`facetime-audio:+${n}`, "FaceTime áudio", "phone"],
                      phone: [`tel:+${n}`, t("Telefone"), "phone"], whatsapp: [`https://wa.me/${n}`, "WhatsApp", "chat"],
                      whatsapp_video: [`https://wa.me/${n}`, "WhatsApp", "chat"] }[a.via] || [`tel:+${n}`, t("Telefone"), "phone"];
        out.push({ href: via[0], label: `${t("Ligar a")} ${name} · ${via[1]}`, icon: via[2] });
      }
      else if (a.type === "imessage_send" && a.phone) out.push({ href: `sms:+${String(a.phone).replace(/\D/g, "")}&body=${encodeURIComponent(a.text || "")}`, label: t("Abrir nas Mensagens para enviar"), icon: "chat" });
      else if (a.type === "whatsapp_send" && a.phone) out.push({ href: `https://wa.me/${String(a.phone).replace(/\D/g, "")}?text=${encodeURIComponent(a.text || "")}`, label: t("Abrir no WhatsApp para enviar"), icon: "chat" });
    }
    return out;
  }

  /* ---------- the voice: Duarte from the Hub through Web Audio (unlocked by the tap on iOS), else the phone's own ---------- */
  function audio() {
    if (!st.ctx) st.ctx = new (window.AudioContext || window.webkitAudioContext)();
    if (st.ctx.state === "suspended") st.ctx.resume().catch(() => {});
    return st.ctx;
  }
  async function speak(text, mine) {
    if (!text) return;
    try {
      const r = await post("/api/farol/voice", { text });
      if (!r.ok) throw new Error(r.status);
      const ctx = audio(), buf = await ctx.decodeAudioData(await r.arrayBuffer());
      if (mine !== st.turn) return;
      const src = ctx.createBufferSource(), an = ctx.createAnalyser();
      an.fftSize = 256; src.buffer = buf; src.connect(an); an.connect(ctx.destination);
      st.src = src;
      await new Promise((done) => { src.onended = done; src.start(); eyes(an, () => st.src === src); });
      if (st.src === src) st.src = null;
    } catch (e) {
      if (mine !== st.turn || !window.speechSynthesis) return;
      await new Promise((done) => {
        const u = new SpeechSynthesisUtterance(text);
        u.lang = "pt-PT"; u.rate = 0.98;
        u.voice = speechSynthesis.getVoices().find((v) => v.lang === "pt-PT") || null;
        u.onend = u.onerror = done;
        speechSynthesis.speak(u);
      });
    }
  }
  function stopTalking() {
    const s = st.src; st.src = null;
    try { s?.stop(); } catch (e) { /* already over */ }
    window.speechSynthesis?.cancel();
  }
  // the eyes follow the voice or the mic, only while one of them is live (nothing moves on a quiet page)
  function eyes(an, alive) {
    cancelAnimationFrame(st.raf);
    const buf = new Uint8Array(an.fftSize), stage = $j("fr-stage");
    const tick = () => {
      if (!alive() || !stage?.isConnected) { stage?.style.setProperty("--lvl", 0); return; }
      an.getByteTimeDomainData(buf);
      let sum = 0; for (const v of buf) sum += ((v - 128) / 128) ** 2;
      stage.style.setProperty("--lvl", Math.min(1, Math.sqrt(sum / buf.length) * 6).toFixed(3));
      st.raf = requestAnimationFrame(tick);
    };
    st.raf = requestAnimationFrame(tick);
  }

  /* ---------- the ear: the mic until a pause, then Whisper on the Mac ---------- */
  async function startRec() {
    if (st.rec) return;
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
    catch (e) {
      phase("idle", navigator.mediaDevices ? t("Sem acesso ao microfone. Autoriza-o nas definições do browser.") : t("Aqui o microfone não funciona. Escreve em baixo."));
      return;
    }
    const type = ["audio/mp4", "audio/webm;codecs=opus", "audio/webm"].find((x) => window.MediaRecorder?.isTypeSupported?.(x)) || "";
    const rec = new MediaRecorder(stream, type ? { mimeType: type } : {});
    const parts = [], ctx = audio(), an = ctx.createAnalyser();
    an.fftSize = 512;
    const mic = ctx.createMediaStreamSource(stream); mic.connect(an);
    const buf = new Uint8Array(an.fftSize), started = performance.now();
    let heard = 0, quietSince = 0;
    st.rec = rec;
    rec.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
    rec.onstop = async () => {
      stream.getTracks().forEach((tr) => tr.stop()); mic.disconnect();
      if (st.rec === rec) st.rec = null;
      const blob = new Blob(parts, { type: rec.mimeType || type || "audio/mp4" });
      const again = () => { if (st.call && !st.rec && $j("fr-call")) startRec(); };   // em chamada volta a ouvir
      if (blob.size < 1500 || heard < 3) { phase("idle"); again(); return; }
      phase("writing");
      try {
        const r = await post("/api/cerebro/voice", blob, true);
        const j = await r.json();
        if (!r.ok) throw new Error(j.detail || r.status);
        const text = (j.text || "").trim();
        if (st.call && /^(tchau|adeus|desliga|até logo)\b/i.test(text)) { callEnd(); return; }
        if (text) ask(text); else { phase("idle", t("Não ouvi nada. Carrega e fala outra vez.")); again(); }
      } catch (e) { phase("idle", t("Não percebi. Tenta outra vez ou escreve.")); again(); }
    };
    rec.start(250);
    phase("listening");
    says("");
    eyes(an, () => st.rec === rec);
    const watch = () => {
      if (st.rec !== rec) return;
      an.getByteTimeDomainData(buf);
      let sum = 0; for (const v of buf) sum += ((v - 128) / 128) ** 2;
      const loud = Math.sqrt(sum / buf.length) > 0.035, now = performance.now();
      if (loud) { heard++; quietSince = 0; } else if (heard > 6 && !quietSince) quietSince = now;
      if ((quietSince && now - quietSince > 900) || now - started > 30000 || (!heard && now - started > 8000)) { stopRec(); return; }
      setTimeout(watch, 60);
    };
    watch();
  }
  function stopRec() { const r = st.rec; st.rec = null; if (r && r.state !== "inactive") r.stop(); }

  /* ---------- the thread, the same on the Mac and here; what the Farol warns about arrives by itself ---------- */
  let turns = [];
  function paintLog() {
    const el = $j("fr-log"); if (!el) return;
    const clock = (at) => new Date((at || 0) * 1000).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" });
    const bubble = (me, text, meta) => `<div class="fr-turn ${me ? "me" : "him"}"><p>${esc(text)}</p>${meta ? `<span>${esc(meta)}</span>` : ""}</div>`;
    let html = turns.map((r) => bubble(r.who === "eu", r.text || "", `${r.device === "phone" ? t("telemóvel") : "Mac"} · ${clock(r.at)}`)).join("");
    if (st.pending) html += bubble(true, st.pending, "");
    if (st.phase === "thinking") html += `<div class="fr-turn him fr-typing" aria-label="${esc(t("A escrever"))}"><i></i><i></i><i></i></div>`;
    if (!html) html = `<p class="fr-empty">${esc(t("Ainda não falámos. Carrega no microfone ou escreve em baixo."))}</p>`;
    if (html === st.rows) return;
    st.rows = html;
    paint(el, html);
    down();
  }
  // 19 dez, David: cada computador dá o nome ao agente (~/.team-agent/farol/config.json «nome»); no Mac dele é o Jarvis,
  // e dizer «Farol» lá não o acorda. A página troca «Farol» pelo nome deste computador.
  function naming(nome) {
    if (!nome || nome === "Farol") return;
    const h = document.querySelector(".fr-head h2"); if (h) h.textContent = nome.toUpperCase();
    const s = $j("fr-state"); if (s && onMac() && /«Farol»/.test(s.textContent)) s.textContent = s.textContent.replace("Farol", nome);
    document.querySelectorAll("#fr-call, #fr-talk, #fr-q, #fr-cam").forEach((el) => {
      for (const a of ["aria-label", "placeholder"]) { const v = el.getAttribute(a); if (v) el.setAttribute(a, v.replace(/Farol/g, nome)); }
    });
  }
  async function loadLog() {
    if (!$j("fr-log")) return;
    try {
      const r = await api("/api/farol/history");
      turns = (r.turns || []).slice(-24);
      naming(r.nome);
      paintLog();
    } catch (e) { st.rows = ""; paint($j("fr-log"), ui.error(e.message)); }
  }

  // the page takes what is left of the window, so the box stays at the bottom and only the conversation scrolls
  function fit() {
    const page = document.querySelector(".fr-page"); if (!page) return;
    const bar = document.getElementById("m-bar");
    const foot = document.documentElement.classList.contains("is-phone") ? (document.querySelector(".m-tabs, #m-tabs")?.offsetHeight || 78) : 16;
    page.style.height = `${Math.max(420, window.innerHeight - page.getBoundingClientRect().top - foot - (bar ? 0 : 0))}px`;
  }
  window.addEventListener("resize", fit);

  // 19 dez (o reel): a memória do Farol em grafo à volta do orbe. Ele ao centro; à volta o que o Farol sabe dele
  // (rotina, trabalho, pessoas, lugares, gostos, metas) e os hábitos. Desenho parado: não gasta CPU.
  const MEM = { rotina: "Rotina", trabalho: "Trabalho", pessoas: "Pessoas", lugares: "Lugares", gostos: "Gostos", metas: "Metas", habitos: "Hábitos" };
  async function memMount(orb) {
    let v;
    try { v = await api("/api/farol/vida"); } catch { return; }
    if (!orb?.isConnected || !v) return;
    const by = {};
    (v.nos || []).forEach((n) => (by[n.cat] ||= []).push(n.text));
    if ((v.habitos || []).length) by.habitos = v.habitos.map((h) => `${h.today ? "✓" : "○"} ${h.name} · ${h.streak} ${h.streak === 1 ? "dia" : "dias"}`);
    const cats = Object.keys(MEM).filter((c) => by[c]?.length);
    if (!cats.length) return;
    const at = (deg, r) => [50 + r * Math.cos(deg * Math.PI / 180), 50 + r * Math.sin(deg * Math.PI / 180)];
    let lines = "", nodes = "";
    cats.forEach((c, i) => {
      const deg = -90 + i * 360 / cats.length;
      const [x1, y1] = at(deg, 27.5), [x2, y2] = at(deg, 40), [x, y] = at(deg, 45);
      lines += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`;
      nodes += `<button type="button" class="fr-mem-node" data-mem="${c}" style="left:${x}%;top:${y}%">
        <b>${esc(MEM[c])}</b><small>${by[c].length}</small></button>`;
    });
    const box = document.createElement("div");
    box.className = "fr-mem";
    box.innerHTML = `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${lines}</svg>${nodes}`;
    orb.appendChild(box);
    const list = document.createElement("div");
    list.className = "fr-mem-list";
    orb.after(list);
    box.addEventListener("click", (e) => {
      const b = e.target.closest("[data-mem]");
      if (!b) return;
      const c = b.dataset.mem, on = list.dataset.cat === c;
      box.querySelectorAll(".on").forEach((x) => x.classList.remove("on"));
      list.dataset.cat = on ? "" : c;
      if (on) { list.innerHTML = ""; return; }
      b.classList.add("on");
      list.innerHTML = `<h4>${esc(MEM[c])}</h4>` + by[c].slice().reverse().map((x) => `<p>${esc(x)}</p>`).join("");
    });
  }

  HUB_VIEWS.farol = async function () {
    // 18 dez, Marco: «tira esse chat, fica desnecessário». No Mac a página é só o Farol (orbe e horas): fala-se com ele
    // na cápsula do topo. No telemóvel fica só a caixa de falar e os cartões, sem o histórico.
    $("view").innerHTML = `<div class="page fr-page ${onMac() ? "fr-solo" : "fr-lite"}">${shell()}</div>`;
    st.card = null; st.links = []; st.turn++; st.pending = ""; st.rows = ""; turns = []; st.call = false;
    st.bot?.stop?.();
    st.bot = orbMount($j("fr-orb"));
    fit(); setTimeout(fit, 250);
    clearInterval(st.poll);
    if (onMac()) {
      document.querySelector(".fr-orb canvas")?.addEventListener("click", ring);   // tocar no orbe abre a cápsula
      memMount(document.querySelector(".fr-orb"));
      return;
    }
    post("/api/farol/warm", {}).catch(() => {});
    if (/^#\/farol\/ligar/.test(location.hash) || /to=\/farol\/ligar/.test(location.hash)) {   // 20 dez: o «Ligar» do widget no Windows
      history.replaceState(null, "", "#/farol");
      setTimeout(callStart, 300);
    }   // 20 dez: o cérebro e o ouvido carregados antes da primeira frase
    st.poll = setInterval(() => { if (!$j("fr-log")) clearInterval(st.poll); else if (!document.hidden && st.phase === "idle") loadLog(); }, 5000);
    const root = $("view").querySelector(".fr-page");
    root.addEventListener("click", async (e) => {
      if ((onMac() && e.target.closest("#fr-talk"))) { ring(); return; }
      if (e.target.closest("#fr-call")) { if (st.call) callEnd(); else callStart(); return; }
      if (e.target.closest("#fr-talk")) {
        audio();   // the tap unlocks the sound on iOS for the answer that comes later
        if (st.rec) { stopRec(); return; }
        if (st.phase === "speaking") { st.turn++; stopTalking(); phase("idle"); return; }
        startRec();
        return;
      }
      const p = e.target.closest("[data-pick]");
      if (p) { audio(); ask("", Number(p.dataset.pick)); return; }
      if (e.target.closest("[data-fr-forget]")) {
        st.turn++; stopRec(); stopTalking(); st.card = null; st.links = []; paintCard(); st.pending = ""; turns = []; says(""); phase("idle"); paintLog();
        try { await post("/api/farol/forget", {}); } catch (err) { /* the list says what is left */ }
        loadLog();
        return;
      }
      if (e.target.closest("[data-retry]")) loadLog();
    });
    $j("fr-photo").addEventListener("change", async (e) => {
      const f = e.target.files?.[0]; e.target.value = "";
      if (!f) return;
      audio();
      const q = $j("fr-q"), text = q.value.trim(); q.value = "";
      phase("thinking", t("A olhar para a foto…"));
      let image;
      try { image = await photo(f); } catch (err) { phase("idle", t("Não consegui abrir essa foto.")); return; }
      ask(text || t("O que vês nesta foto?"), null, image);
    });
    $j("fr-type").addEventListener("submit", (e) => {
      e.preventDefault();
      const q = $j("fr-q"), text = q.value.trim();
      if (!text) return;
      audio(); q.value = ""; q.blur(); ask(text);
    });
    loadLog();
  };
})();
