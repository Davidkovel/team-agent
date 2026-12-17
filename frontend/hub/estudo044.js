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
  const method = () => `<section class="panel pad s44-lesson" aria-labelledby="s44-method">
    <h2 id="s44-method">Como o 044 monta uma operação</h2>
    <p>Leitura de três exemplos originais de ouro. São operações explicadas depois da entrada, não sinais ao vivo nem regras completas do indicador.</p>
    <ol class="s44-sequence">
      <li><b>Define o contexto</b><span>Começa pelo gráfico maior: procura direção e um alvo que faça sentido. Nos três exemplos abaixo, o contexto era de venda.</span></li>
      <li><b>Marca o nível e espera</b><span>O preço tem de chegar a uma zona que interessa. Um nível tocado, por si só, não valida uma venda. Repara também na sessão.</span></li>
      <li><b>Procura reação</b><span>Nos exemplos usa reteste no M15, uma formação QM no M15 ou uma reação num nível ainda não testado no M1. São confirmações diferentes, não uma única regra.</span></li>
      <li><b>Marca onde a ideia falha</b><span>Compara entrada, stop e alvo. Se a reação não aparece ou o preço já fugiu da zona, a alternativa é esperar, não perseguir o movimento.</span></li>
    </ol>
    <div class="s44-casegrid">
      <details class="s44-orig" open><summary>19 nov · Falso movimento da Ásia → QM</summary>
        <p>O ouro passou os 3.750 sem continuar a subir. Ele esperou uma formação QM de reversão no M15 e executou no M1, com o stop atrás da formação.</p>
        <dl class="s44-desk-metrics"><div><dt>Entrada</dt><dd class="num">3.740,1</dd></div><div><dt>Stop</dt><dd class="num">3.744,7</dd></div><div><dt>Alvo</dt><dd class="num">3.700</dd></div></dl>
        <p><b>No Replay:</b> pausa na passagem dos 3.750. A quebra por si só não é o gatilho. Marca primeiro a reação e a formação no M15, depois inspeciona o M1.</p>
        <p class="s44-links"><a href="https://t.me/livetrading044/186" target="_blank" rel="noopener noreferrer">Publicação original</a><a href="https://www.tradingview.com/x/dEXz5urx/" target="_blank" rel="noopener noreferrer">Gráfico do autor</a></p>
      </details>
      <details class="s44-orig"><summary>16 nov · Reteste de nível no M15</summary>
        <p>A abertura asiática subiu até perto de 3.900 e reagiu em baixa. Cerca de duas horas depois, o autor descreve um reteste e nova reação no M15. Ele próprio diz que normalmente não negoceia a Ásia à segunda: este caso foi exceção.</p>
        <dl class="s44-desk-metrics"><div><dt>Entrada</dt><dd class="num">3.890,6</dd></div><div><dt>Stop</dt><dd class="num">3.899,3</dd></div><div><dt>Alvo</dt><dd class="num">3.839,5</dd></div></dl>
        <p class="s44-links"><a href="https://t.me/livetrading044/167" target="_blank" rel="noopener noreferrer">Publicação original</a></p>
      </details>
      <details class="s44-orig"><summary>18 nov · Sem perseguir a queda</summary>
        <p>A queda começou sem testar os níveis que ele esperava. Em vez de entrar atrás do preço, esperou a correção até um nível ainda não testado no M1 e a reação. Os 3.800 eram o alvo que associava à concentração de opções, não o gatilho de entrada.</p>
        <dl class="s44-desk-metrics"><div><dt>Entrada</dt><dd class="num">3.825,9</dd></div><div><dt>Stop</dt><dd class="num">3.832,9</dd></div><div><dt>Alvo</dt><dd class="num">3.800</dd></div></dl>
        <p class="s44-links"><a href="https://t.me/livetrading044/180" target="_blank" rel="noopener noreferrer">Publicação original</a></p>
      </details>
    </div>
    <p class="s44-evidence"><b>O que ainda não sabemos:</b> definição objetiva da vela de reação, janela exata por sessão e regras completas do indicador. Sem isso não dá para automatizar nem deduzir a taxa de acerto. Para testar, fixa uma variante, confirma o ticker e conta também os casos em que não houve entrada.</p>
  </section>`;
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
      ${method()}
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
