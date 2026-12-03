// Copy Trading (#/copy, 2 Dec 2026, Marco: «fique sempre a copiar as tradings que saem, a avisar com antecedência... mete
// isso bonito, uma máquina de operar dinheiro»). The traders we follow (the 044 first: t.me/livetrading044 and t.me/traderO44),
// read every 20 s by the Hub of this PC (backend/app/copytrade.py): what he posts, in Portuguese, with his charts; the trade
// in play with his prices and the broker's; the levels he waits for against gold live; and his paper book.
// One screen: Agora (the trade or the wait) and the ladder of levels side by side, then what he said, the book, the sources.
(function () {
  let S = null, timer = 0, feedAll = false;
  const TIPO = { trade: ["Trade", "ok"], plano: ["Plano", "ai"], gestao: ["Gestão", "warn"], resultado: ["Resultado", "ok"],
    contexto: ["Contexto", ""], conversa: ["Conversa", "dim"], erro: ["Não lido", "dim"] };
  const ESTADO = { pendente: ["À espera da entrada", "warn"], aberta: ["Em jogo", "ok"], alvo: ["Alvo", "ok"], stop: ["Stop", "bad"],
    entrada: ["Saiu na entrada", ""], fechada: ["Fechada por ele", ""], tempo: ["Fechada ao fim de 7 dias", ""], expirou: ["Não entrou", "dim"],
    cancelada: ["Cancelada", "dim"], dita: ["Só o que ele disse", "dim"], fora: ["Outro mercado", "dim"], invalida: ["Inválida", "dim"] };
  const n1 = (v) => (v == null ? "—" : Number(v).toLocaleString("pt-PT", { minimumFractionDigits: 1, maximumFractionDigits: 1 }));
  const r2 = (v) => (v == null ? "—" : `${v > 0 ? "+" : ""}${Number(v).toLocaleString("pt-PT", { maximumFractionDigits: 2 })} R`);
  const ago = (iso) => {
    const s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 60) return t("agora");
    if (s < 3600) return t("há {n} min", { n: Math.round(s / 60) });
    if (s < 86400) return t("há {n} h", { n: Math.round(s / 3600) });
    return new Date(iso).toLocaleDateString("pt-PT", { day: "numeric", month: "short" }) + " " + new Date(iso).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" });
  };
  const img = (key, n) => `/api/copy/img/${encodeURIComponent(key)}/${n}?token=${encodeURIComponent(token)}`;
  const side = (l) => (l === "compra" ? "COMPRA" : "VENDA");

  HUB_VIEWS.copy = async function () {
    page(`<div class="cp" id="cp">
      ${ui.head("Trading", t("Copy Trading"), t("As trades do 044 no momento em que saem: avisa quando ele entra, quando mexe na posição e quando o ouro chega aos níveis que ele espera."),
        `<span class="cp-live" id="cp-live"></span><button type="button" class="btn quiet" data-cp="fontes">${icon("gear")}${esc(t("Fontes e regras"))}</button>`)}
      <div id="cp-kpis"></div>
      <section class="panel pad cp-brief" id="cp-brief"></section>
      <section class="panel pad cp-msnr" id="cp-msnr"></section>
      <div class="pn-split cp-heart">
        <section class="panel pad cp-now" id="cp-now"></section>
        <section class="panel pad cp-lad" id="cp-lad"></section>
      </div>
      ${ui.sec("O que ele disse", `<div class="segx" id="cp-feedf"><button type="button" data-f="imp" class="on">${esc(t("O que conta"))}</button><button type="button" data-f="all">${esc(t("Tudo"))}</button></div>`)}
      <section class="cp-feed" id="cp-feed"></section>
      ${ui.sec("Livro em papel", `<em class="cp-note">${esc(t("cada trade dele seguida vela a vela no ouro futuros · R = múltiplos do risco"))}</em>`)}
      <section class="panel cp-book" id="cp-book"></section>
      <div id="cp-fontes-w" hidden>${ui.sec("Fontes e regras")}<section class="panel pad cp-src" id="cp-src"></section></div>
      <div class="cp-zoom" id="cp-zoom" hidden><img alt=""><button type="button" class="btn" data-cp="zoomx">${esc(t("Fechar"))}</button></div>
    </div>`);
    bind();
    loadMsnr();
    await load().catch((e) => paint($("cp-now"), ui.error(e.message)));
  };

  async function load() {
    clearTimeout(timer);
    try {
      S = await request("/api/copy");
      paintAll();
    } finally {
      if ($("cp")) timer = setTimeout(() => load().catch(() => {}), document.hidden ? 60000 : 15000);
    }
  }
  onLive(["copytrade"], () => ($("cp") ? load() : Promise.resolve()));

  // MSNR mentor (David): the knowledge base on 044 / Billy / options and the morning read the Claude writes from it
  let M = { kb: [], brief: null, here: false, open: "" };
  async function loadMsnr() {
    $("cp-msnr")?.addEventListener("submit", async (e) => {
      if (e.target.id !== "cp-ask") return;
      e.preventDefault();
      const q = e.target.q.value.trim(); if ((!q && !M.img) || M.asking) return;
      M.asking = true; M.q = q; paintMsnr();
      try { M.qa = (await request("/api/copy/msnr/ask", { method: "POST", body: { q, img: M.img || "", mode: M.mode || "short" } })).qa; M.img = ""; M.q = ""; }
      catch (err) { M.qa = [{ q, a: "Ошибка: " + err.message, at: new Date().toISOString() }, ...(M.qa || [])]; }
      M.asking = false; paintMsnr();
    });
    const pick = (file) => { if (!file || !/^image\//.test(file.type)) return; const r = new FileReader(); r.onload = () => { M.img = r.result; M.q = $("cp-ask")?.q.value || ""; paintMsnr(); }; r.readAsDataURL(file); };
    $("cp-msnr")?.addEventListener("change", (e) => { if (e.target.id === "cp-img") pick(e.target.files[0]); if (e.target.name === "mode") M.mode = e.target.value; });
    $("cp-msnr")?.addEventListener("paste", (e) => { const f = [...(e.clipboardData?.files || [])].find((x) => /^image\//.test(x.type)); if (f) { e.preventDefault(); pick(f); } });
    $("cp-msnr")?.addEventListener("click", (e) => { if (e.target.id === "cp-img-x") { M.img = ""; paintMsnr(); } });
    try { M = { ...M, ...(await request("/api/copy/msnr")) }; } catch (e) { M.err = e.message; }
    paintMsnr();
  }
  function mdInline(s) {
    return esc(s).replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/(https?:\/\/[^\s<)]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
  }
  function md(text) {
    const out = []; let list = false, table = [];
    const flushT = () => {
      if (!table.length) return;
      const rows = table.filter((r) => !/^\s*\|?\s*:?-{2,}/.test(r)).map((r) => r.replace(/^\s*\||\|\s*$/g, "").split("|"));
      out.push(`<div class="cp-mtw"><table class="cp-mt">${rows.map((c, i) => `<tr>${c.map((x) => (i ? `<td>${mdInline(x.trim())}</td>` : `<th>${mdInline(x.trim())}</th>`)).join("")}</tr>`).join("")}</table></div>`);
      table = [];
    };
    for (const raw of String(text || "").split(/\r?\n/)) {
      const l = raw.trimEnd();
      if (/^\s*\|/.test(l)) { if (list) { out.push("</ul>"); list = false; } table.push(l); continue; }
      flushT();
      const h = l.match(/^(#{1,4})\s+(.*)/);
      const li = l.match(/^\s*(?:[-*]|\d+\.)\s+(.*)/);
      if (li) { if (!list) { out.push("<ul>"); list = true; } out.push(`<li>${mdInline(li[1])}</li>`); continue; }
      if (list) { out.push("</ul>"); list = false; }
      if (h) out.push(`<h${Math.min(h[1].length + 2, 6)}>${mdInline(h[2])}</h${Math.min(h[1].length + 2, 6)}>`);
      else if (/^>\s?/.test(l)) out.push(`<blockquote>${mdInline(l.replace(/^>\s?/, ""))}</blockquote>`);
      else if (l.trim()) out.push(`<p>${mdInline(l)}</p>`);
    }
    flushT(); if (list) out.push("</ul>");
    return out.join("");
  }
  function paintMsnr() {
    const el = $("cp-msnr"); if (!el) return;
    if (!M.here && !M.kb.length) { el.hidden = true; return; }
    el.hidden = false;
    const B = M.brief;
    const kb = M.kb.filter((k) => k.file !== "README.md");
    el.innerHTML = `<div class="cp-bh"><b>Ментор MSNR · 044 + Billy</b><small>${B ? "разбор " + esc(ago(B.at)) : "разбора ещё не было"}</small>
        <button type="button" class="btn quiet" data-cp="msnr">${B ? "Новый разбор" : "Сделать разбор"}</button></div>
      <p class="cp-note">Разбор пишется сам каждый день в ${esc(String(M.hour ?? 7))}:00 (и звонит в виджет). Уровни и ожидание по логике 044, Billy и общей. Решение о позиции — твоё.</p>
      ${B ? `<div class="cp-md">${md(B.md)}</div>` : ""}
      <form class="cp-ask" id="cp-ask"><input name="q" autocomplete="off" value="${esc(M.q || "")}" placeholder="Спроси ментора или вставь скрин графика (Ctrl+V): что такое HVL? / мой разбор — что скажешь?" ${M.asking ? "disabled" : ""}>
        <label class="btn quiet" title="Скрин графика или разбора">📷<input type="file" id="cp-img" accept="image/*" hidden></label>
        <span class="cp-mode"><label><input type="radio" name="mode" value="short"${M.mode !== "full" ? " checked" : ""}> кратко</label> <label><input type="radio" name="mode" value="full"${M.mode === "full" ? " checked" : ""}> полностью</label></span>
        <button type="submit" class="btn quiet"${M.asking ? " disabled" : ""}>${M.asking ? "Думаю…" : "Спросить"}</button></form>
      ${M.img ? `<div class="cp-imgprev"><img src="${M.img}" alt="" style="max-height:120px;border-radius:8px"> <button type="button" class="btn quiet" id="cp-img-x">убрать</button></div>` : ""}
      ${(M.qa || []).slice(0, 6).map((x, i) => `<details class="cp-qa"${i === 0 ? " open" : ""}><summary><b>${esc(x.q)}</b> <small>${esc(ago(x.at))}</small></summary><div class="cp-md">${md(x.a)}</div></details>`).join("")}
      <div class="cp-kb">${kb.map((k) => `<button type="button" class="chip${M.open === k.file ? " on" : ""}" data-cp="msnrkb" data-f="${esc(k.file)}">${esc(k.title.replace(/\s+—.*$/, ""))}</button>`).join("")}</div>
      ${M.open ? `<div class="cp-md cp-kbdoc">${md((M.kb.find((k) => k.file === M.open) || {}).md)}</div>` : ""}`;
  }

  function paintAll() {
    paintLive(); paintKpis(); paintBrief(); if (!$("cp-prev") || $("cp-prev").hidden) paintNow(); paintLadder(); paintFeed(); paintBook(); paintSrc();
  }

  function paintLive() {
    const src = S.sources.filter((s) => s.on && s.kind === "telegram");
    const bad = src.filter((s) => s.erro);
    const last = src.map((s) => s.lido).filter(Boolean).sort().pop();
    paint($("cp-live"), bad.length ? `<span class="cp-c bad">${esc(t("Sem ler: {c}", { c: bad.map((s) => s.handle).join(", ") }))}</span>`
      : `<span class="cp-c ok"><i class="cp-dot"></i>${esc(last ? t("A ler · {a}", { a: ago(last) }) : t("A arrancar"))}</span>${S.busy ? `<span class="cp-c">${esc(t("O Claude está a ler"))}</span>` : ""}`);
  }

  // «Acordei, o que é que ele pensa?»: the Claude's morning brief of his last 48 h (text, charts, videos)
  function paintBrief() {
    const B = S.brief, busy = S.busy === "resumo do dia";
    const btn = `<button type="button" class="btn quiet" data-cp="brief"${busy ? " disabled" : ""}>${esc(busy ? t("A preparar…") : t("Fazer agora"))}</button>`;
    if (!B || !B.titulo) {
      paint($("cp-brief"), `<div class="cp-bh"><b>${esc(t("O dia dele"))}</b>${btn}</div><p class="cp-note">${esc(B && B.erro ? B.erro
        : t("Todas as manhãs o Claude lê o que ele publicou nas últimas 48 h, incluindo o que diz nos vídeos, e conta-te a ideia dele, os níveis e o que fazer."))}</p>`);
      return;
    }
    const V = { compra: ["COMPRA", "ok"], venda: ["VENDA", "bad"], neutro: ["NEUTRO", ""], espera: ["À ESPERA", "warn"] }[B.vies] || ["—", ""];
    const lv = (B.niveis || []).map((n) => `<li><b>${n1(n.preco)}</b>${n.xau != null ? `<small>${esc(t("corretora ≈ {p}", { p: n1(n.xau) }))}</small>` : ""}
      ${n.lado ? `<span class="cp-c ${n.lado === "compra" ? "ok" : "bad"}">${esc(side(n.lado))}</span>` : ""}<span>${esc(n.o_que || "")}</span></li>`).join("");
    const cen = (B.cenarios || []).map((c) => `<li><b>${esc(t("Se"))}</b> ${esc(c.se || "")} → ${esc(c.entao || "")}</li>`).join("");
    paint($("cp-brief"), `<div class="cp-bh"><span class="cp-c ${V[1]}">${esc(t(V[0]))}</span><b>${esc(B.titulo)}</b>
        <small>${esc(t("feito {a} · {n} publicações", { a: ago(B.at), n: B.posts || 0 }))}</small>${btn}</div>
      <p class="cp-bi">${esc(B.ideia || "")}</p>
      <div class="cp-bg">
        ${lv ? `<div><h4>${esc(t("Níveis dele"))}</h4><ul class="cp-bl">${lv}</ul></div>` : ""}
        ${cen ? `<div><h4>${esc(t("Cenários"))}</h4><ul class="cp-bc">${cen}</ul></div>` : ""}
      </div>
      ${B.como_copiar ? `<p class="cp-bx"><b>${esc(t("Para copiar hoje"))}</b> ${esc(B.como_copiar)}</p>` : ""}
      ${B.em_jogo ? `<p class="cp-bm"><b>${esc(t("Em jogo"))}</b> ${esc(B.em_jogo)}</p>` : ""}
      ${B.do_video ? `<p class="cp-bm"><b>${esc(t("Dos vídeos"))}</b> ${esc(B.do_video)}</p>` : ""}
      ${B.atencao ? `<p class="cp-bm warn"><b>${esc(t("Atenção"))}</b> ${esc(B.atencao)}</p>` : ""}`);
  }

  function paintKpis() {
    const P = S.price || {}, st = (S.stats || {})["044"] || {};
    const next = S.levels.filter((l) => l.ativo && l.dist != null).sort((a, b) => Math.abs(a.dist) - Math.abs(b.dist))[0];
    const live = S.trades.filter((x) => x.status === "aberta" || x.status === "pendente");
    paint($("cp-kpis"), ui.kpis([
      ui.kpi({ label: "Ouro agora (XAUUSD)", value: P.xau != null ? n1(P.xau) : null,
        sub: P.basis != null ? t("Futuros ≈ {g} · diferença {b} $", { g: n1(P.gc_now), b: (P.basis > 0 ? "+" : "") + n1(P.basis) }) : "", src: P.xau != null ? "live" : "" }),
      ui.kpi({ label: "Nível mais perto", value: next ? n1(next.preco) : null, cls: "pn-plain",
        sub: next ? t("a {d} $ · na corretora ≈ {x}", { d: n1(Math.abs(next.dist)), x: n1(next.xau) }) : t("Sem níveis nas últimas 72 h") }),
      ui.kpi({ label: "Acerto do 044", value: st.acerto != null ? `${st.acerto}%` : null, cls: "pn-plain",
        viz: st.curva && st.curva.length > 1 ? ui.spark(st.curva, { area: false }) : "",
        sub: st.n ? t("{n} trades seguidas · {r}", { n: st.n, r: r2(st.r) }) : t("Ainda nenhuma trade fechada no livro"), src: st.n ? "calculated" : "" }),
      ui.kpi({ label: "Em jogo", value: String(live.length), cls: live.length ? "" : "pn-plain",
        sub: live.length ? live.map((x) => `${side(x.lado)} ${n1(x.entrada)}`).join(" · ") : t("Nenhuma trade aberta dele") }),
    ]));
  }

  // the trade in play (or the one just closed), big, with his prices and the broker's
  function paintNow() {
    const live = S.trades.filter((x) => x.status === "aberta" || x.status === "pendente");
    const tr = live[0] || S.trades.find((x) => x.done && Date.now() - new Date(x.at).getTime() < 86400000);
    if (!tr) {
      const plan = S.posts.find((p) => p.read && p.read.tipo === "plano" && Date.now() - new Date(p.at).getTime() < 86400000);
      paint($("cp-now"), `<div class="pn-card-h"><b>${esc(t("Agora"))}</b><small>${esc(t("sem trade aberta"))}</small></div>
        <div class="cp-wait"><div class="cp-word dim">${esc(t("À espera"))}</div>
        ${plan ? `<p class="cp-plan">${esc(plan.read.resumo)}</p><small class="cp-when">${esc(t("Plano de {a}", { a: ago(plan.at) }))} · <a href="${esc(plan.link)}" target="_blank" rel="noopener">${esc(t("ver no Telegram"))}</a></small>`
          : `<p class="cp-plan">${esc(t("Quando ele publicar uma entrada ou os níveis que espera, aparece aqui e no canto de qualquer página, e o telemóvel toca."))}</p>`}</div>`);
      return;
    }
    const E = ESTADO[tr.status] || [tr.status, ""];
    const X = tr.xau || {};
    const row = (l, g, x, cls = "") => `<div class="cp-px ${cls}"><small>${esc(t(l))}</small><b>${n1(g)}</b><em>${x != null ? `${esc(t("corretora"))} ${n1(x)}` : ""}</em></div>`;
    const mg = (tr.mgmt || []).map((m) => `<li><span>${esc(ago(m.at))}</span>${esc(t({ parcial: "Fechou uma parte", stop_entrada: "Stop na entrada", mover_stop: "Mexeu no stop", fechar: "Fechou", cancelar: "Cancelou" }[m.acao] || m.acao))}${m.pct ? ` ${m.pct}%` : ""}${m.preco ? ` · ${n1(m.preco)}` : ""}</li>`).join("");
    paint($("cp-now"), `<div class="pn-card-h"><b>${esc(t("Agora"))}</b><small>${esc(t("trade de {a}", { a: ago(tr.at) }))}${tr.do_grafico ? ` · ${esc(t("preços lidos do gráfico"))}` : ""}</small></div>
      <div class="cp-trade">
        <div class="cp-top"><div class="cp-word ${tr.lado === "compra" ? "buy" : "sell"}">${side(tr.lado)}</div>
          <div class="cp-st"><span class="cp-c ${E[1]}">${esc(t(E[0]))}</span><b class="cp-r ${tr.r > 0 ? "ok" : tr.r < 0 ? "bad" : ""}">${r2(tr.r)}</b></div></div>
        <div class="cp-pxs">${row("Entrada", tr.entrada, X.entrada)}${row("Stop", tr.sl_now || tr.stop, X.stop, "bad")}${(tr.alvos || []).map((a, i) => row(tr.alvos.length > 1 ? `Alvo ${i + 1}` : "Alvo", a, (X.alvos || [])[i], "ok")).join("") || row("Alvo", null, null)}</div>
        ${mg ? `<ul class="cp-mg">${mg}</ul>` : ""}
        <p class="cp-fine">${esc(t("Preços dele em ouro futuros (COMEX). «corretora» = o mesmo nível no XAUUSD, com a diferença de agora."))}
          <a href="${esc(postLink(tr.post))}" target="_blank" rel="noopener">${esc(t("Ver o post"))}</a></p>
        ${tr.status === "aberta" || tr.status === "pendente" ? `<div class="cp-copy" id="cp-copy" data-trade="${tr.id}">
          <label>${esc(t("Risco"))} <input class="inp" type="number" min="0.1" max="2" step="0.05" value="${S.cfg.risk}" id="cp-risk"> %</label>
          <button type="button" class="btn primary" data-cp="ver">${esc(t("Copiar para a conta"))}</button>
          <div class="cp-prev" id="cp-prev" hidden></div></div>` : ""}
        ${(tr.copias || []).length ? `<p class="cp-fine">${esc(t("Copiada {n}× para a conta · última {a}", { n: tr.copias.length, a: ago(tr.copias[tr.copias.length - 1].at) }))}</p>` : ""}
      </div>`);
  }

  // the order that would go to the account, then a second click sends it (the FundedNext ticket checks the prop's limits)
  async function copy(send) {
    const box = $("cp-copy"), prev = $("cp-prev");
    if (!box) return;
    const body = { trade: Number(box.dataset.trade), risk: Number($("cp-risk").value), send };
    box.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    try {
      const r = await api("/api/copy/order", { method: "POST", body });
      const P = r.preview, K = { market: "a mercado", limit: "ordem limite", stop: "ordem stop" };
      prev.hidden = false;
      if (r.sent) {
        paint(prev, `<b class="ok">${esc(t("Enviada"))}</b> ${esc(t("{v} lotes de XAUUSD", { v: r.sent.volume }))} · ${esc(t("risco"))} ${esc(String((r.sent.risk || 0).toFixed ? r.sent.risk.toFixed(2) : r.sent.risk))}`);
        load();
        return;
      }
      if (!P.ok) { paint(prev, `<b class="bad">${esc(t("Não dá para copiar"))}</b> ${esc(P.why)}`); return; }
      paint(prev, `<div class="cp-pv"><span>${esc(P.dir === "buy" ? t("Compra") : t("Venda"))} ${esc(t(K[P.kind]))}</span>
          <span>${esc(t("Entrada"))} <b>${n1(P.kind === "market" ? (P.dir === "buy" ? P.ask : P.bid) : P.entry)}</b></span><span>${esc(t("Stop"))} <b>${n1(P.sl)}</b></span>
          <span>${esc(t("Alvo"))} <b>${P.tp ? n1(P.tp) : "—"}</b></span><span>${esc(t("Risco"))} <b>${P.risk}%</b></span></div>
        <small>${esc(t("Preços da tua corretora: futuros − {b} $ (diferença para o ouro à vista) {g} $ (corretora vs. OANDA).", { b: n1(P.basis), g: (P.gap >= 0 ? "+ " : "− ") + n1(Math.abs(P.gap)) }))}${P.note ? " " + esc(P.note) : ""}</small>
        <button type="button" class="btn primary" data-cp="enviar">${esc(t("Enviar para a conta"))}</button>`);
    } catch (e) {
      prev.hidden = false;
      paint(prev, `<b class="bad">${esc(t("Não enviada"))}</b> ${esc(e.message)}${/conta/i.test(e.message) ? ` <a href="#/fundednext">${esc(t("Abrir o painel FundedNext"))}</a>` : ""}`);
    } finally {
      box.querySelectorAll("button").forEach((b) => { b.disabled = false; });
    }
  }
  const postLink = (key) => { const p = S.posts.find((x) => x.key === key); return p ? p.link : "#"; };

  // the ladder: his levels of the last 72 h around the price now
  function paintLadder() {
    const P = S.price || {}, g = P.gc_now;
    const lv = S.levels.filter((l) => l.ativo);
    if (!lv.length) {
      paint($("cp-lad"), `<div class="pn-card-h"><b>${esc(t("Níveis que ele espera"))}</b></div>${ui.empty("target", "Sem níveis", "Os preços que ele marca nos planos e nos gráficos aparecem aqui, com a distância ao ouro de agora.")}`);
      return;
    }
    const rows = lv.map((l) => ({ ...l, k: "lv" }));
    if (g != null) rows.push({ preco: g, k: "now" });
    rows.sort((a, b) => b.preco - a.preco);
    paint($("cp-lad"), `<div class="pn-card-h"><b>${esc(t("Níveis que ele espera"))}</b><small>${esc(t("aviso a {d} $ de cada um", { d: n1(S.cfg.near) }))}</small></div>
      <ol class="cp-ladder">${rows.map((r) => r.k === "now"
        ? `<li class="now"><span class="cp-lp">${n1(r.preco)}</span><span class="cp-ln">${esc(t("Ouro agora"))}</span><span class="cp-lx">${esc(t("corretora"))} ${n1(P.xau)}</span></li>`
        : `<li class="${Math.abs(r.dist) <= S.cfg.near ? "near" : ""} ${r.tocado ? "hit" : ""}"><span class="cp-lp">${n1(r.preco)}</span>
            <span class="cp-ln">${esc(r.nota || t("nível citado"))}${r.tocado ? ` · <i>${esc(t("tocado"))}</i>` : ""}</span>
            <span class="cp-lx">${r.dist != null ? `${r.dist > 0 ? "↑" : "↓"} ${n1(Math.abs(r.dist))} $` : ""}<br>${esc(t("corretora"))} ${n1(r.xau)}</span></li>`).join("")}</ol>`);
  }

  function paintFeed() {
    const imp = ["trade", "plano", "gestao", "resultado"];
    const list = S.posts.filter((p) => feedAll || !p.read || (imp.includes(p.read.tipo) && !p.read.nao_lido)).slice(0, feedAll ? 80 : 30);
    if (!list.length) { paint($("cp-feed"), ui.empty("chat", "Ainda nada", "Assim que os canais forem lidos, as publicações aparecem aqui em português.")); return; }
    paint($("cp-feed"), list.map((p) => {
      const r = p.read, T = r && r.nao_lido ? ["Antigo", "dim"] : TIPO[r ? r.tipo : ""] || [S.cfg.claude ? "A ler…" : "Por ler", "dim"];
      const nImg = (p.tv || []).length + (p.photos || []).length;
      const src = S.sources.find((s) => s.id === p.src);
      const nums = r && r.tipo === "trade" && r.entrada ? `<div class="cp-nums"><span>${side(r.lado)}</span><span>${esc(t("Entrada"))} ${n1(r.entrada)}</span><span>${esc(t("Stop"))} ${n1(r.stop)}</span>${(r.alvos || []).map((a) => `<span>${esc(t("Alvo"))} ${n1(a)}</span>`).join("")}</div>`
        : r && r.niveis && r.niveis.length ? `<div class="cp-nums">${r.niveis.map((l) => `<span>${n1(l.preco)}</span>`).join("")}</div>` : "";
      return `<article class="panel cp-post ${r ? r.tipo : "unread"}">
        <header><span class="cp-c ${T[1]}">${esc(t(T[0]))}</span><small>${esc(src ? src.title || src.name : p.src)} · ${esc(ago(p.at))}</small>
          <a href="${esc(p.link)}" target="_blank" rel="noopener" title="${esc(t("Abrir no Telegram"))}">${icon("link")}</a></header>
        ${r && r.resumo ? `<p class="cp-sum">${esc(r.resumo)}</p>` : ""}
        ${nums}
        ${p.text ? `<details class="cp-orig"${r && r.resumo ? "" : " open"}><summary>${esc(t("Original"))}</summary><p>${esc(p.text)}</p></details>` : ""}
        ${nImg ? `<div class="cp-imgs">${Array.from({ length: Math.min(nImg, 3) }, (_, i) => `<img loading="lazy" src="${img(p.key, i)}" data-zoom="${img(p.key, i)}" alt="${esc(t("Gráfico"))}">`).join("")}</div>` : ""}
        ${p.heard && p.heard.text ? `<details class="cp-heard"><summary>${esc(t("O que ele diz no vídeo"))}</summary><p>${esc(p.heard.text)}</p></details>`
          : p.video ? `<small class="cp-vid">${esc(p.heard && p.heard.note ? p.heard.note : t("Vídeo: a ouvir quando o Claude ler"))}</small>` : ""}
      </article>`;
    }).join(""));
  }

  function paintBook() {
    const st = (S.stats || {})["044"] || {};
    const rows = S.trades;
    if (!rows.length) { paint($("cp-book"), ui.empty("chart", "Livro vazio", "Cada trade que ele publicar entra aqui e é seguida vela a vela até ao alvo, ao stop ou ao fecho que ele anunciar.")); return; }
    paint($("cp-book"), `<div class="cp-bsum"><span>${esc(t("Seguidas"))} <b>${st.n || 0}</b></span><span>${esc(t("Acerto"))} <b>${st.acerto != null ? st.acerto + "%" : "—"}</b></span>
        <span>${esc(t("Total"))} <b>${r2(st.r)}</b></span><span>${esc(t("Média"))} <b>${r2(st.media)}</b></span><span>${esc(t("Pior sequência"))} <b>${st.dd != null ? "−" + n1(st.dd) + " R" : "—"}</b></span>
        ${st.ditas ? `<span title="${esc(t("Trades que só conhecemos pelo resultado que ele publicou: não entram no acerto"))}">${esc(t("Só ditas"))} <b>${st.ditas} · ${r2(st.ditas_r)}</b></span>` : ""}</div>
      <div class="cp-tw"><table class="cp-t"><thead><tr><th>${esc(t("Quando"))}</th><th>${esc(t("Lado"))}</th><th>${esc(t("Entrada"))}</th><th>${esc(t("Stop"))}</th><th>${esc(t("Alvo"))}</th><th>${esc(t("Estado"))}</th><th>${esc(t("Resultado"))}</th><th>${esc(t("Melhor"))}</th></tr></thead>
      <tbody>${rows.map((x) => { const E = ESTADO[x.status] || [x.status, ""]; return `<tr>
        <td><a href="${esc(postLink(x.post))}" target="_blank" rel="noopener">${esc(ago(x.at))}</a></td><td class="${x.lado === "compra" ? "buy" : "sell"}">${side(x.lado)}</td>
        <td>${n1(x.entrada)}</td><td>${n1(x.stop)}</td><td>${(x.alvos || []).map(n1).join(" / ") || "—"}</td>
        <td><span class="cp-c ${E[1]}">${esc(t(E[0]))}</span></td><td class="${x.r > 0 ? "ok" : x.r < 0 ? "bad" : ""}">${r2(x.r)}</td><td>${x.best != null ? r2(x.best) : "—"}</td></tr>`; }).join("")}</tbody></table></div>`);
  }

  function paintSrc() {
    const C = S.cfg, cl = S.claude || {};
    paint($("cp-src"), `<div class="cp-srcs">${S.sources.map((s) => `<div class="cp-s">
        ${s.photo ? `<img src="${esc(s.photo)}" alt="">` : `<span class="cp-si">${icon("chat")}</span>`}
        <div><b>${esc(s.title || s.name)}</b><small>t.me/${esc(s.handle)} · ${esc(t(s.role === "trades" ? "trades ao vivo" : "canal do autor"))}${s.erro ? ` · <i class="bad">${esc(s.erro)}</i>` : ""}</small></div>
        <label class="cp-sw"><input type="checkbox" data-src="${esc(s.id)}" ${s.on ? "checked" : ""}><span>${esc(t(s.on ? "A ler" : "Parado"))}</span></label></div>`).join("")}
        <form class="cp-add" id="cp-add"><input class="inp" name="h" placeholder="${esc(t("Outro canal público: @nome ou link t.me"))}"><button class="btn">${esc(t("Juntar"))}</button></form>
        <div class="cp-s cp-dc"><span class="cp-si">${icon("chat")}</span><div><b>Discord · VART FAMILY</b><small>${esc(t("O Discord não deixa ler um servidor de fora sem uma conta de bot lá dentro. Caminho limpo: seguir o canal de anúncios deles para um servidor nosso, onde o nosso bot lê. Fica para o passo seguinte do plano."))}</small></div></div>
      </div>
      <div class="cp-cfg">
        <label>${esc(t("Avisar a"))} <input class="inp" type="number" min="0.5" max="50" step="0.5" value="${C.near}" data-cfg="near"> ${esc(t("$ de um nível"))}</label>
        <label class="cp-sw"><input type="checkbox" data-cfg="claude" ${C.claude ? "checked" : ""}><span>${esc(t("Claude lê os posts e os gráficos"))}</span></label>
        <label>${esc(t("Modelo"))} <select class="inp" data-cfg="model">${["haiku", "sonnet", "opus"].map((m) => `<option ${m === C.model ? "selected" : ""}>${m}</option>`).join("")}</select></label>
        <small>${esc(t("Hoje: {n} leituras de {c} · ≈ {d} $ do plano deste PC", { n: cl.today || 0, c: cl.cap || C.cap, d: (cl.cost || 0).toFixed(2) }))}${S.unread ? ` · ${esc(t("{n} por ler", { n: S.unread }))}` : ""}</small>
      </div>`);
  }

  function bind() {
    const root = $("cp");
    root.addEventListener("click", async (e) => {
      const f = e.target.closest("[data-f]");
      if (f) { feedAll = f.dataset.f === "all"; $("cp-feedf").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === f)); paintFeed(); return; }
      const z = e.target.closest("[data-zoom]");
      if (z) { const Z = $("cp-zoom"); Z.querySelector("img").src = z.dataset.zoom; Z.hidden = false; return; }
      const a = e.target.closest("[data-cp]");
      if (!a) return;
      if (a.dataset.cp === "zoomx") $("cp-zoom").hidden = true;
      if (a.dataset.cp === "msnr") {
        a.disabled = true; a.textContent = "Готовлю… (~2 мин)";
        try { M.brief = await request("/api/copy/msnr/brief", { method: "POST" }); paintMsnr(); }
        catch (err) { a.disabled = false; a.textContent = err.message.slice(0, 60); }
        return;
      }
      if (a.dataset.cp === "msnrkb") { M.open = M.open === a.dataset.f ? "" : a.dataset.f; paintMsnr(); return; }
      if (a.dataset.cp === "brief") {
        a.disabled = true; a.textContent = t("A preparar…");
        try { S.brief = await request("/api/copy/brief", { method: "POST" }); paintBrief(); }
        catch (err) { a.disabled = false; a.textContent = err.message.slice(0, 60); }
        return;
      }
      if (a.dataset.cp === "ver") copy(false);
      if (a.dataset.cp === "enviar") copy(true);
      if (a.dataset.cp === "fontes") { const w = $("cp-fontes-w"); w.hidden = !w.hidden; if (!w.hidden) w.scrollIntoView({ behavior: "smooth" }); }
    });
    $("cp-zoom").addEventListener("click", (e) => { if (e.target.id === "cp-zoom") e.currentTarget.hidden = true; });
    document.addEventListener("keydown", function esc(e) { if (!$("cp")) { document.removeEventListener("keydown", esc); return; } if (e.key === "Escape") $("cp-zoom").hidden = true; });
    root.addEventListener("change", async (e) => {
      const s = e.target.closest("[data-src]"), c = e.target.closest("[data-cfg]");
      try {
        if (s) await api(`/api/copy/source/${encodeURIComponent(s.dataset.src)}`, { method: "POST", body: { on: s.checked } });
        if (c) await api("/api/copy/cfg", { method: "POST", body: { [c.dataset.cfg]: c.type === "checkbox" ? c.checked : c.type === "number" ? Number(c.value) : c.value } });
        await load();
      } catch (err) { flash(err.message); }
    });
    root.addEventListener("submit", async (e) => {
      if (e.target.id !== "cp-add") return;
      e.preventDefault();
      try { await api("/api/copy/source", { method: "POST", body: { handle: e.target.h.value } }); e.target.reset(); await load(); } catch (err) { flash(err.message); }
    });
  }
})();
