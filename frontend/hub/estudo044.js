// Estudo 044 (#/estudo044): read-only reference examples from the 044 publications.
// Source observations are not classified as Sala model setups.
(function () {
  let seq = 0;
  const list = (v) => Array.isArray(v) ? v : [];
  const num = (v) => Number.isFinite(v) ? new Intl.NumberFormat("pt-PT", { maximumFractionDigits: 2 }).format(v) : null;
  const date = (v) => Number.isFinite(Date.parse(v)) ? new Intl.DateTimeFormat("pt-PT", { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Lisbon" }).format(new Date(v)) : "";
  const sourceLink = (v) => {
    try {
      const u = new URL(v);
      return u.protocol === "https:" && u.hostname === "t.me" && !u.username && !u.password ? u.href : "";
    } catch { return ""; }
  };
  // The reader's resumo is a source summary. Quick parses prices only. Do not
  // turn a side, a list of levels, or a generic verdict into an author's rule.
  const reading = (read) => {
    if (typeof read?.resumo !== "string") return "";
    const text = read.resumo.replace(/\s+/gu, " ").trim();
    const sentences = typeof Intl.Segmenter === "function"
      ? [...new Intl.Segmenter("pt-PT", { granularity: "sentence" }).segment(text)].map((s) => s.segment.trim())
      : text.split(/(?<=[.!?])\s+/u);
    const price = /\d{3,}|\d+[.,]\d+|\d+\s*(?:[$€%]|pontos?\b)/iu;
    const cue = /\b(?:espera(?:va|r|m|ndo)?|aguarda(?:va|r|m|ndo)?|s[oó] se|se (?:o|a|os|as|houver|existir|romper)|depois d[eaou]|antes d[eaou]|at[eé] (?:o|a|que|haver)|(?:explica|define|distingue) (?:que|como|o que|a diferen[cç]a)|porque|desde que|quando)\b/iu;
    const context = /\b(?:pre[cç]o|mercado|sess[aã]o|londres|nova iorque|zona|n[ií]vel|vela|abertura|fecho|estrutura|liquidez|reteste|retrocesso|recuo|retra[cç][aã]o|rejei[cç][aã]o|revers[aã]o|rompimento|quebra|regresso|retorno|sweep|pullback|retest|gap|confirma[cç][aã]o|resist[eê]ncia|suporte|tend[eê]ncia|volume|desequil[ií]brio|mitiga[cç][aã]o|fvg|msnr|bos|choch|vwap|ema|order block)\b/iu;
    return sentences.find((sentence) => sentence.length >= 24 && sentence.length <= 240
      && cue.test(sentence) && context.test(sentence) && !price.test(sentence)
      && !/\b(?:n[aã]o (?:h[aá]|explica|diz|indica|menciona|especifica)|sem (?:explica[cç][aã]o|detalhes|condi[cç][aã]o)|por confirmar)\b/iu.test(sentence)) || "";
  };
  const studyPosts = (data) => {
    const source044 = new Set(list(data.sources).filter((s) => s?.trader === "044").map((s) => s.id));
    return list(data.posts).filter((p) => p && (p.trader === "044" || source044.has(p.src))).flatMap((p) => {
      const read = p.read?.nao_lido ? null : p.read;
      const parsed = read || p.quick;
      if (!parsed) return [];
      const note = ["trade", "plano", "contexto"].includes(read?.tipo) ? reading(read) : "";
      const levels = parsed.tipo === "plano" ? list(parsed.niveis).map((n) => num(n?.preco)).filter(Boolean) : [];
      const targets = parsed.tipo === "trade" ? list(parsed.alvos).map(num).filter(Boolean) : [];
      const entry = parsed.tipo === "trade" ? num(parsed.entrada) : null;
      const stop = parsed.tipo === "trade" ? num(parsed.stop) : null;
      const hasLevels = Boolean(entry && stop) || levels.length > 0;
      if (!hasLevels && !note) return [];
      return [{ link: sourceLink(p.link), at: date(p.at), sourceAt: Date.parse(p.at),
        original: typeof p.text === "string" ? p.text.slice(0, 4000) : "",
        asset: typeof parsed.ativo === "string" ? parsed.ativo.trim().slice(0, 20) : "",
        entry, stop, targets, levels, note }];
    }).sort((a, b) => (b.sourceAt || 0) - (a.sourceAt || 0));
  };
  const example = (item) => {
    const tags = item.entry && item.stop ? [
      t("Entrada · {v}", { v: item.entry }), t("Stop · {v}", { v: item.stop }),
      ...(item.targets.length ? [t("Alvos · {v}", { v: item.targets.join(" / ") })] : []),
    ] : item.levels.length ? [t("Níveis · {v}", { v: item.levels.slice(0, 6).join(" / ") })] : [];
    return `<article class="panel s44-post">
      <header><span class="s44-c">${esc(t("Leitura da publicação"))}</span><small>044${item.asset ? " · " + esc(item.asset) : ""}${item.at ? " · " + esc(item.at) : ""}</small>
        ${item.link ? `<a href="${esc(item.link)}" target="_blank" rel="noopener noreferrer" aria-label="${esc(t("Abrir publicação no Telegram"))}" title="${esc(t("Abrir publicação no Telegram"))}">${icon("link")}</a>` : ""}</header>
      <p class="s44-sum">${esc(item.note || t("A leitura não encontrou uma regra clara."))}</p>
      ${item.original ? `<details class="s44-orig"><summary>${esc(t("Texto original"))}</summary>
        <p dir="auto">${esc(item.original)}</p></details>` : ""}
      ${tags.length ? `<details class="s44-orig"><summary>${esc(t("Ver níveis"))}</summary>
        <div class="s44-nums">${tags.map((x) => `<span>${esc(x)}</span>`).join("")}</div></details>` : ""}
    </article>`;
  };

  const deskMetrics = (labels) => `<dl class="s44-desk-metrics">${labels.map((label) =>
    `<div><dt>${esc(t(label))}</dt><dd class="num" aria-label="${esc(t("Sem dados"))}">—</dd></div>`).join("")}</dl>`;
  const panel = (id, title, caption, body) => `<section class="panel pad s44-desk-panel" id="s44-desk-${id}" hidden>
    <div><h2>${esc(t(title))}</h2><p>${esc(t(caption))}</p></div>${body}</section>`;
  const workflow = () => `<nav class="s44-desk-tabs" aria-label="${esc(t("Vistas do estudo"))}">
      ${[["calls","Calls 044"],["backtest","Backtest"],["accounts","Contas"]].map(([id,label], i) =>
        `<button class="btn" type="button" aria-pressed="${i===0}" aria-controls="s44-desk-${id}" data-s44-desk="${id}">${esc(t(label))}</button>`).join("")}
    </nav>
    <section id="s44-desk-calls">
      <section id="s44-status" role="status" hidden></section>
      <div id="s44-study">${ui.skeleton(2)}</div>
    </section>
    ${panel("backtest", "Backtest", "Ainda sem resultado validado.", deskMetrics(["Setups testados","Resultado líquido","Queda máxima"])
      + `<section class="s44-desk-pilot"><h3>Piloto AMG · não é a estratégia do 044</h3><p>Futuros GC, 10 sessões de novembro, com custos simulados de 6 ticks por operação.</p><dl class="s44-desk-metrics"><div><dt>Rompimento · 10 operações</dt><dd class="num">+6,88 R</dd></div><div><dt>Reteste · 8 operações</dt><dd class="num">+6,48 R</dd></div></dl><p>R é a unidade de risco por operação, não euros. Amostra pequena, sem prova de rentabilidade.</p></section><h3>Próximos passos</h3><ol><li>Confirmar publicações do 044 feitas antes da entrada, com hora, ativo, entrada, stop e saída.</li><li>Testar no gráfico do mesmo ativo, com custos, e verificar num período separado.</li><li>Só depois avaliar em demo. Sem ligação a contas nem ordens.</li></ol>`
      + `<details class="s44-orig"><summary>${esc(t("Como vamos medir"))}</summary><p>${esc(t("Só após a publicação. Contamos entradas não ativadas, ganhos, perdas e custos. Mapa de níveis não é um trade."))}</p></details>`)}
    ${panel("accounts", "Contas", "Não há conta ligada neste painel.", deskMetrics(["Saldo confirmado","Resultado líquido","Última atualização"])
      + `<details class="s44-orig"><summary>${esc(t("O que aparece aqui"))}</summary><p>${esc(t("Simulação, avaliação de prop firm e dinheiro real aparecem separados. Resultados de conta exigem extrato ou reconciliação verificada."))}</p></details>`)}`;
  HUB_VIEWS.estudo044 = async function () {
    page(`<div class="s44" id="s44">
      ${ui.head("Trading", t("Estudo 044"), t("Publicações, resultados do teste e contas em separado."),
        `<a class="btn quiet" href="#/trading">${icon("trend")}${esc(t("Sala de Trading"))}</a>`)}
      <div class="s44-desk-safety"><span class="s44-c">${esc(t("Só estudo"))}</span><small>${esc(t("Sem envio de ordens"))}</small></div>
      ${workflow()}
    </div>`);
    const root = $("s44");
    root.addEventListener("click", (e) => {
      if (e.target.closest("[data-setup-retry]")) load();
      const selected = e.target.closest("[data-s44-desk]");
      if (!selected) return;
      for (const button of root.querySelectorAll("[data-s44-desk]")) {
        const active = selected === button;
        button.setAttribute("aria-pressed", String(active));
        const section = root.querySelector("#" + button.getAttribute("aria-controls"));
        section.hidden = !active;
      }
    });
    await load();
  };

  async function load() {
    const id = ++seq, root = $("s44");
    if (!root) return;
    const dest = $("s44-study"), status = $("s44-status");
    try {
      const data = await request("/api/copy");
      if (root !== $("s44") || id !== seq) return;
      const rows = studyPosts(data || {});
      // request() marks the native shell offline when an API response is cached.
      status.hidden = true;
      dest.dataset.loaded = "1";
      if (!rows.length) {
        paint(dest, `<div class="panel pad s44-desk-empty">${ui.empty("target", "Sem exemplos para estudar", "O Hub ainda não tem publicações com dados suficientes.")}</div>`);
        return;
      }
      paint(dest, `${example(rows[0])}${rows.length > 1 ? `<details class="panel pad">
        <summary>${esc(t("Mais exemplos"))}</summary><section class="s44-feed">${rows.slice(1, 13).map(example).join("")}</section>
      </details>` : ""}`);

    } catch {
      if (root !== $("s44") || id !== seq) return;
      status.hidden = false;
      paint(status, `<div class="panel pad"><small>${esc(t(dest.dataset.loaded
        ? "Sem atualização. A mostrar os últimos exemplos recebidos."
        : "Não foi possível carregar os exemplos."))}</small>
        <button class="btn quiet" type="button" data-setup-retry>${esc(t("Tentar de novo"))}</button></div>`);
      if (!dest.dataset.loaded) paint(dest, "");
    }
  }

  onLive(["copytrade"], () => ($("s44") ? load() : Promise.resolve()));
})();
