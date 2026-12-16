// O Jarvis no telemóvel (14 dez 2026, David: «tudo interligado: o meu PC, o meu telemóvel e tudo o que eu pedir ao Jarvis»).
// The same Jarvis as the pill on the Mac (mac/jarvis.swift, routers/jarvis.py), the same brain and the same history: the
// big button records, Whisper on the Mac writes it down (/api/cerebro/voice), the brain answers (/api/jarvis/ask with
// device "phone") and Duarte reads it (/api/jarvis/voice). What only the Mac can do (music, volume, timers, reminders) waits
// in the Mac's queue; a link, a search, a page of the Hub or a WhatsApp ready to send become a button here, one tap away.
// The glass is the widget's (window.py clear_glass): dark tint, white gradient, the top sheen and the bright top rim.
(function () {
  const st = { phase: "idle", rec: null, ctx: null, src: null, card: null, links: [], said: "", heard: "", turn: 0, raf: 0 };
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
  const svg = (name, cls = "") => `<svg class="jv-g ${cls}" viewBox="0 0 24 24">${GLYPH[name] || ""}</svg>`;

  /* ---------- talking to the Hub: never through the offline outbox (a «sim» replayed later would send a message) ---------- */
  async function post(path, body, raw = false, again = true) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": raw ? body.type : "application/json", Authorization: `Bearer ${token}` },
                                  body: raw ? body : JSON.stringify(body) });
    if (r.status === 401 && again && await renewToken()) return post(path, body, raw, false);
    return r;
  }

  /* ---------- the page ---------- */
  function shell() {
    return `${ui.head("", t("Jarvis"), t("Carrega e fala. Ele faz o que pedes e pergunta quando tiver dúvidas."),
      `<button class="btn quiet sm" data-jv-forget>${esc(t("Nova conversa"))}</button>`)}
      <section class="jv-stage jv-glass" id="jv-stage" data-phase="idle">
        <div class="jv-face"><i></i><i></i></div>
        <div class="jv-said" id="jv-said"></div>
        <p class="jv-say" id="jv-say" aria-live="polite">${esc(t(PHASE.idle))}</p>
        <div class="jv-card" id="jv-card"></div>
        <button class="jv-talk" id="jv-talk" type="button" aria-label="${esc(t("Falar com o Jarvis"))}">${svg("mic")}</button>
        <form class="jv-type jv-glass" id="jv-type" autocomplete="off">
          <input id="jv-q" type="text" enterkeyhint="send" placeholder="${esc(t("Ou escreve aqui…"))}" aria-label="${esc(t("Pedido ao Jarvis"))}">
          <label class="jv-cam" id="jv-cam" aria-label="${esc(t("Mostrar uma foto ao Jarvis"))}">${svg("camera")}<input id="jv-photo" type="file" accept="image/*" capture="environment" hidden></label>
          <button type="submit" aria-label="${esc(t("Enviar"))}">${svg("send")}</button>
        </form>
      </section>
      ${ui.sec("Conversa", `<span class="jv-note">${esc(t("Mac e telemóvel, a mesma"))}</span>`)}
      <div class="jv-log" id="jv-log">${ui.skeleton(3)}</div>`;
  }

  function phase(p, text) {
    st.phase = p;
    const stage = $j("jv-stage"); if (!stage) return;
    stage.dataset.phase = p;
    $j("jv-talk").innerHTML = svg(p === "listening" || p === "speaking" ? "stop" : "mic");
    if (text != null || PHASE[p]) paint($j("jv-say"), esc(text != null ? text : t(PHASE[p])));
  }

  function paintCard() {
    const c = st.card, el = $j("jv-card"); if (!el) return;
    const links = st.links.map((l) => `<a class="jv-link jv-glass" href="${esc(l.href)}" ${/^https?:/.test(l.href) ? 'target="_blank" rel="noopener"' : ""}>${svg(l.icon || "link")}<span>${esc(l.label)}</span></a>`).join("");
    if (!c) { paint(el, links); return; }
    const face = (p) => p.photo ? `<img src="${esc(p.photo)}" alt="">` : p.icon ? `<b>${svg(SYMBOL[p.icon] || "chat")}</b>` : `<b>${esc((p.name || "?").slice(0, 1))}</b>`;
    const who = (p) => `<span class="jv-who">${face(p)}<span><strong>${esc(p.name || "")}</strong>${p.sub ? `<small>${esc(p.sub)}</small>` : ""}</span></span>`;
    const head = (title) => `<div class="jv-ch">${svg(c.kind === "weather" ? "place" : c.app === "call" ? "phone" : c.app === "ask" ? "ask" : "chat", "jv-app")}<span>${esc(title || "")}</span></div>`;
    let html = "";
    if (c.kind === "weather") {
      const sky = c.code >= 51 ? "rain" : SKY[c.code] || "cloud";
      html = `${head(c.title)}<div class="jv-wx">${svg(sky, "jv-sky")}<div><b>${esc(c.now ?? "–")}°</b><small>${esc(c.sky || "")}</small></div>
        <div class="jv-wx-r"><span>↑ ${esc(c.max)}°  ↓ ${esc(c.min)}°</span><em>${esc(t("chuva"))} ${esc(c.rain)}%</em></div></div>`;
    } else if (c.kind === "choose") {
      html = `${head(c.title)}${c.contact ? who(c.contact) : ""}${(c.options || []).map((o, i) => `<button class="jv-row jv-glass" data-pick="${i}">${who(o)}<span class="jv-chev">›</span></button>`).join("")}`;
    } else if (c.kind === "compose") {
      html = `${head(c.title)}${c.contact ? who(c.contact) : ""}<p class="jv-hint">${esc(t("Diz a mensagem e eu escrevo-a bem."))}</p>`;
    } else if (c.kind === "confirm") {
      html = `${head(c.title)}${c.contact ? who(c.contact) : c.sub ? `<strong class="jv-sub">${esc(c.sub)}</strong>` : ""}
        ${c.text ? `<blockquote>${esc(c.text)}</blockquote>` : ""}
        <div class="jv-yn"><button class="jv-no jv-glass" data-pick="0">${esc(t("Não"))}</button><button class="jv-yes" data-pick="1">${esc(t("Sim"))}</button></div>`;
    } else if (c.kind === "sent") {
      html = `${head(c.title)}<p class="jv-done ${c.ok === false ? "bad" : "ok"}">${esc(c.text || "")}${c.sub ? ` · ${esc(c.sub)}` : ""}</p>`;
    }
    paint(el, html ? `<div class="jv-box jv-glass">${html}</div>${links}` : links);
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
    paint($j("jv-said"), st.heard ? `“${esc(st.heard)}”` : "");
    if (pick == null && !["choose", "compose", "confirm"].includes(st.card?.kind)) st.card = null;
    st.links = []; paintCard();
    phase("thinking");
    let out;
    try {
      const r = await post("/api/jarvis/ask", pick == null ? { text, device: "phone", ...(image ? { image } : {}) } : { text: "", pick, device: "phone" });
      out = await r.json();
      if (!r.ok) throw new Error(out.detail || r.status);
    } catch (e) {
      if (mine !== st.turn) return;
      phase("idle", t("Não chego ao Mac agora. O Hub está ligado?"));
      return;
    }
    if (mine !== st.turn) return;
    st.card = out.card || (["choose", "compose", "confirm"].includes(st.card?.kind) ? null : st.card);
    st.links = phoneActions(out.actions || []);
    $j("jv-cam")?.classList.toggle("want", (out.actions || []).some((a) => a.type === "look"));   // «mostra-me»: the camera lights up
    paintCard();
    phase("speaking", out.say || t("Feito."));
    loadLog();
    await speak(out.say || "", mine);
    if (mine !== st.turn) return;
    if (out.listen) startRec().catch(() => phase("idle", out.say)); else phase("idle", out.say || t("Feito."));
  }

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
      const r = await post("/api/jarvis/voice", { text });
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
    const buf = new Uint8Array(an.fftSize), stage = $j("jv-stage");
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
      if (blob.size < 1500 || heard < 3) { phase("idle"); return; }
      phase("writing");
      try {
        const r = await post("/api/cerebro/voice", blob, true);
        const j = await r.json();
        if (!r.ok) throw new Error(j.detail || r.status);
        const text = (j.text || "").trim();
        if (text) ask(text); else phase("idle", t("Não ouvi nada. Carrega e fala outra vez."));
      } catch (e) { phase("idle", t("Não percebi. Tenta outra vez ou escreve.")); }
    };
    rec.start(250);
    phase("listening");
    paint($j("jv-said"), "");
    eyes(an, () => st.rec === rec);
    const watch = () => {
      if (st.rec !== rec) return;
      an.getByteTimeDomainData(buf);
      let sum = 0; for (const v of buf) sum += ((v - 128) / 128) ** 2;
      const loud = Math.sqrt(sum / buf.length) > 0.035, now = performance.now();
      if (loud) { heard++; quietSince = 0; } else if (heard > 6 && !quietSince) quietSince = now;
      if ((quietSince && now - quietSince > 1300) || now - started > 30000 || (!heard && now - started > 8000)) { stopRec(); return; }
      setTimeout(watch, 60);
    };
    watch();
  }
  function stopRec() { const r = st.rec; st.rec = null; if (r && r.state !== "inactive") r.stop(); }

  /* ---------- the thread, the same on the Mac and here ---------- */
  async function loadLog() {
    const el = $j("jv-log"); if (!el) return;
    try {
      const d = await api("/api/jarvis/history");
      const rows = (d.turns || []).slice(-16).reverse();   // the newest right under the button
      paint(el, rows.length ? rows.map((r) => `<div class="jv-turn ${r.who === "eu" ? "me" : "him"}">
          <div class="jv-turn-h"><b>${esc(r.who === "eu" ? t("Tu") : "Jarvis")}</b><span>${esc(r.device === "phone" ? t("telemóvel") : "Mac")} · ${esc(new Date((r.at || 0) * 1000).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" }))}</span></div>
          <p>${esc(r.text || "")}</p></div>`).join("")
        : ui.empty("jarvis", "Ainda sem conversa", "O que disseres ao Jarvis aqui ou no Mac (⌥J) aparece nesta lista."));
    } catch (e) { paint(el, ui.error(e.message)); }
  }

  HUB_VIEWS.jarvis = async function () {
    $("view").innerHTML = `<div class="page jv-page">${shell()}</div>`;
    st.card = null; st.links = []; st.turn++;
    const root = $("view").querySelector(".jv-page");
    root.addEventListener("click", async (e) => {
      if (e.target.closest("#jv-talk")) {
        audio();   // the tap unlocks the sound on iOS for the answer that comes later
        if (st.rec) { stopRec(); return; }
        if (st.phase === "speaking") { st.turn++; stopTalking(); phase("idle"); return; }
        startRec();
        return;
      }
      const p = e.target.closest("[data-pick]");
      if (p) { audio(); ask("", Number(p.dataset.pick)); return; }
      if (e.target.closest("[data-jv-forget]")) {
        st.turn++; stopRec(); stopTalking(); st.card = null; st.links = []; paintCard(); paint($j("jv-said"), ""); phase("idle");
        try { await post("/api/jarvis/forget", {}); } catch (err) { /* the list says what is left */ }
        loadLog();
        return;
      }
      if (e.target.closest("[data-retry]")) loadLog();
    });
    $j("jv-photo").addEventListener("change", async (e) => {
      const f = e.target.files?.[0]; e.target.value = "";
      if (!f) return;
      audio();
      const q = $j("jv-q"), text = q.value.trim(); q.value = "";
      phase("thinking", t("A olhar para a foto…"));
      let image;
      try { image = await photo(f); } catch (err) { phase("idle", t("Não consegui abrir essa foto.")); return; }
      ask(text || t("O que vês nesta foto?"), null, image);
    });
    $j("jv-type").addEventListener("submit", (e) => {
      e.preventDefault();
      const q = $j("jv-q"), text = q.value.trim();
      if (!text) return;
      audio(); q.value = ""; q.blur(); ask(text);
    });
    loadLog();
  };
})();
