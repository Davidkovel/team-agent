// Agente AMG: REST for data, WebSocket events as "something changed" hints.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const time = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");
const dayLabel = (iso) => {
  const d = new Date(iso), t = new Date(), y = new Date(Date.now() - 864e5);
  if (d.toDateString() === t.toDateString()) return "Hoje";
  if (d.toDateString() === y.toDateString()) return "Ontem";
  return d.toLocaleDateString("pt-PT", { weekday: "long", day: "numeric", month: "long" });
};
const size = (b) => (b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB");
const letter = (name) => esc((name || "?").trim()[0]?.toUpperCase());
const initial = (name) => letter(name) + githubPhoto(name); // the letter, with the GitHub picture over it

const ICONS = {
  home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
  building: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M9 7h2M13 7h2M9 11h2M13 11h2M9 15h2M13 15h2"/>',
  tasks: '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M8 12l3 3 5-6"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/><circle cx="17.5" cy="9" r="2.5"/><path d="M17 14c2.8.2 4.5 2 4.5 5"/>',
  history: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  tema: '<path d="M12 3a9 9 0 100 18c1.5 0 2-1 1.5-2-.6-1.2.2-2.5 1.6-2.5H17a4 4 0 004-4c0-5-4-9.5-9-9.5z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10" cy="7" r="1"/><circle cx="15" cy="7.5" r="1"/>',
  skills: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  plugins: '<path d="M10 4a2 2 0 114 0v2h4v4h-2a2 2 0 100 4h2v4h-4v-2a2 2 0 10-4 0v2H6v-4H4a2 2 0 110-4h2V6h4z"/>',
  videos: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>',
  fotos: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="1.8"/><path d="M21 16l-5-5-8 8"/>',
  docs: '<path d="M6 3h8l5 5v13H6z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  expand: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/>',
  wallet: '<rect x="3" y="6" width="18" height="14" rx="3"/><path d="M3 10h18M16 15h2"/>',
  code: '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="9" r="2.5"/><path d="M6 8.5v7M18 11.5c0 4-6 3-11.2 5"/>',
  sites: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z"/>',
};
const icon = (name) => `<svg class="i" viewBox="0 0 24 24">${ICONS[name] || ICONS.building}</svg>`;
const meterClass = (pct) => (pct >= 85 ? "bad" : pct >= 60 ? "warn" : "");
const meter = (title, pct, hint = "") => `
  <div class="meter"><div class="row"><span>${esc(title)}${hint ? ` · ${esc(hint)}` : ""}</span><b>${pct == null ? "—" : pct + "%"}</b></div>
  <div class="track"><i class="${meterClass(pct)}" style="width:${pct ?? 0}%"></i></div></div>`;

// ?mini=1: the cave alone, in the mini window the widget or the browser opens over everything (crew.js openMini)
if (/[?&]mini=1(&|$)/.test(location.search)) document.documentElement.classList.add("is-mini");
// ?app=1: one page as an app of its own in a small window of the widget (3 Nov: the Mensagens app), the phone look without its bars
if (/[?&]app=1(&|$)/.test(location.search)) document.documentElement.classList.add("is-app");
const handoff = location.hash.match(/^#login=([^&]+)(?:&to=(\/.+))?$/); // opened from the widget: already signed in, maybe on a given page
if (handoff) {
  sessionStorage.setItem("token", handoff[1]);
  history.replaceState(null, "", location.pathname + location.search + "#" + (handoff[2] || "/home"));   // ?mini=1 and ?phone=1 stay: a reload keeps them
}
let token = sessionStorage.getItem("token");
let me = null;
let companies = [];
let openTask = null;
let historyFilter = "";
let teamNames = {}; // login -> name people see (kovel, marco, david)
const nameOf = (u) => teamNames[u] || u;
const STATUS_PT = { ONLINE: "online", WORKING: "a trabalhar", IDLE: "livre", WAITING: "à espera", PAUSED: "em pausa", ERROR: "erro", OFFLINE: "offline" };
const TASK_PT = { ASSIGNED: "por começar", IN_PROGRESS: "em curso", WAITING_APPROVAL: "à espera de aprovação", PAUSED: "em pausa", NEEDS_HELP: "precisa de ajuda", COMPLETED: "concluída", FAILED: "falhou", STOPPED: "parada" };

// Reads are shared for a moment and never asked twice at once: over the VPN each request costs 0.15-0.9 s.
// Any write, and any live event, clears it, so nothing shown is stale after a change.
const readCache = new Map(); // path -> { at, promise }
async function api(path, options = {}) {
  if (options.method && options.method !== "GET") { readCache.clear(); return request(path, options); }
  const hit = readCache.get(path);
  if (hit && Date.now() - hit.at < 3000) return hit.promise;
  const promise = request(path, options).catch((e) => { readCache.delete(path); throw e; });
  readCache.set(path, { at: Date.now(), promise });
  return promise;
}

// Rebuilding the page every few seconds stutters; only touch the DOM when what it shows changed.
function paint(el, html) {
  if (el && el._html !== html) { el._html = html; el.innerHTML = html; }
}

// A sign-in lasts 24 h (jwt_ttl_hours) but the widget keeps the Hub open for days: when it runs out, this computer gets a
// new one the way it got the first (/api/auth/auto) and the request is made again. Before 11 Oct the page fell to the
// sign-in form and stayed there until something reloaded it (Marco: "porque está sempre a aparecer a página do login").
let renewing = null;
function renewToken() {
  renewing ||= fetch("/api/auth/auto", { method: "POST" })
    .then(async (r) => { if (!r.ok) return false; token = (await r.json()).token; sessionStorage.setItem("token", token); return true; })
    .catch(() => false)
    .finally(() => setTimeout(() => { renewing = null; }, 5000));   // many requests at once share one renewal
  return renewing;
}

// The phone app with the PC off (3 Nov, David: «quero mexer no meu widget mesmo com o PC desligado»). sw.js answers every read
// with the last copy it kept and marks it (X-AMG-Offline); then the app shows «Sem PC» and each write goes into a queue kept on the
// phone (localStorage), answered at once as done. The first live answer of the PC sends the queue, oldest first; what the Hub
// refuses (4xx) is dropped, a Hub error or no network stops and tries again later. Only where sw.js runs the app (the phone).
const OUTBOX = "amg-outbox";
let offlineSince = null, flushing = false;
const swApp = () => !!navigator.serviceWorker?.controller;
function outbox() { try { return JSON.parse(localStorage.getItem(OUTBOX) || "[]"); } catch { return []; } }
function saveOutbox(list) { try { localStorage.setItem(OUTBOX, JSON.stringify(list)); } catch { /* private mode: lost on close */ } drawOffline(); }
function queueWrite(path, options) {
  saveOutbox([...outbox(), { path, method: options.method, body: options.body ?? null, at: Date.now() }]);
  return { ok: true, queued: true };
}
function setOffline(at) {
  if (offlineSince === null && $("live")) { $("live").textContent = "sem PC"; $("live").classList.remove("live"); }
  offlineSince = at || "";
  drawOffline();
}
function setOnline() {
  if (offlineSince === null && !outbox().length) return;
  offlineSince = null;
  drawOffline();
  flushOutbox();
}
async function flushOutbox() {
  if (flushing) return;
  flushing = true;
  try {
    let list = outbox(), sent = 0;
    while (list.length) {
      const job = list[0];
      const send = () => fetch(job.path, { method: job.method, headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: job.body == null ? undefined : JSON.stringify(job.body) });
      let res = await send().catch(() => null);
      if (res?.status === 401 && await renewToken()) res = await send().catch(() => null);
      if (!res || res.status >= 500) break;   // the PC went away again: the rest waits
      list = outbox().slice(1);
      saveOutbox(list);
      sent++;
    }
    if (sent) { readCache.clear(); refresh("tick"); }
  } finally { flushing = false; drawOffline(); }
}
function drawOffline() {
  const waiting = outbox().length;
  let bar = document.getElementById("amg-off");
  if (offlineSince === null && !waiting) { bar?.remove(); return; }
  if (!bar) { bar = Object.assign(document.createElement("div"), { id: "amg-off", className: "amg-off" }); document.body.append(bar); }
  const kept = offlineSince ? new Date(offlineSince) : null;
  const today = kept && kept.toDateString() === new Date().toDateString();
  const when = kept && !isNaN(kept) ? kept.toLocaleString("pt-PT", today ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
  const queued = waiting ? ` · ${waiting} por enviar` : "";
  bar.textContent = offlineSince !== null
    ? `Sem PC · dados ${today ? "das" : "de"} ${when || "antes"}${queued}`
    : `A enviar ${waiting} ${waiting === 1 ? "alteração" : "alterações"} para o PC…`;
}

async function request(path, options = {}, again = false) {
  const write = options.method && options.method !== "GET";
  if (write && offlineSince !== null && swApp()) return queueWrite(path, options);
  let res;
  try {
    res = await fetch(path, {
      ...options,
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
  } catch (e) {
    if (write && swApp()) { setOffline(""); return queueWrite(path, options); }
    throw e;
  }
  const kept = res.headers.get("X-AMG-Offline");
  if (kept !== null) setOffline(kept); else setOnline();
  if (res.status === 401) {
    if (!again && await renewToken()) return request(path, options, true);
    logout(); throw new Error("unauthorized");
  }
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === "string" ? detail : res.statusText);
  }
  return res.json();
}

function logout() {
  sessionStorage.removeItem("token");
  token = null;
  $("app").hidden = true;
  $("login").hidden = false;
}

$("login-form").onsubmit = async (e) => {
  e.preventDefault();
  const res = await fetch("/api/auth/login", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: $("username").value, password: $("password").value }),
  });
  if (!res.ok) { $("login-error").textContent = "Utilizador ou palavra-passe errados"; return; }
  token = (await res.json()).token;
  sessionStorage.setItem("token", token);
  start();
};
$("maximize").onclick = () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen());

/* ---------- modal ---------- */
function openModal(html) { $("modal-box").innerHTML = html; $("modal").hidden = false; }
function closeModal() { $("modal").hidden = true; $("modal-box").innerHTML = ""; $("modal-box").className = "modal-box"; $("modal-box").onkeydown = null; if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); }
$("modal").onclick = (e) => { if (e.target === $("modal") || e.target.closest("[data-close]")) closeModal(); };
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });

/* ---------- routing ---------- */
// sidebar: [label, icon, [id, label, hidden]..., section]. Five numbered sections (Marco, 21 Oct: «muito organizada,
// como uma aplicação»), one link per entry; an entry with several pages shows them as tabs on top of the page, so the
// sidebar stays short. A hidden page still opens by its address (links, Ctrl+K) but has no tab. The Ctrl+K palette and
// the phone's «Mais» read this same list, and every page's eyebrow says its section (ui.head). docs/hub-paginas.md.
const SECTIONS = { comando: ["01", "Comando"], agentes: ["02", "Agentes"], negocios: ["03", "Negócios"], trading: ["04", "Trading"], sistema: ["05", "Sistema"], arquivo: ["06", "Arquivo"] };
const NAV = [
  ["Cérebro", "cerebro", [["cerebro", "Cérebro"]], "comando"],   // 24 nov, Marco: «o widget é o cérebro principal, tipo um Farol»: tudo o que as IAs fazem, e o pedido que vai para a melhor
  ["Farol", "farol", [["farol", "Farol"]], "comando"],   // 14 dez, David: «falar com o Farol num clique», no Mac (⌥J) e aqui no telemóvel
  ["Hoje", "home", [["home", "Hoje"]], "comando"],   // 27 dez 2026: o Início passa a chamar-se Hoje (vista de ação do dia)
  ["Consola", "lever", [["arquivo", "Consola"]], "comando"],   // 19 dez, David: uma alavanca P/D para cada coisa que corre sozinha
  ["Tarefas", "tasks", [["tarefas", "Tarefas"], ["aprovacoes", "Aprovações"], ["semana", "Semana"]], "comando"],
  ["E-mails", "mail", [["emails", "E-mails"]], "comando"],   // 13 nov, David: «nem consigo abrir o gmail no hub»: entrada própria, já não escondida no Radar
  ["Claude", "chat", [["claude", "Claude"]], "comando"],
  ["Novidades", "spark", [["novidades", "Novidades"]], "comando"],
  ["Escritório", "bot", [["escritorio", "Escritório"]], "agentes"],
  ["Empresa AMG", "grid", [["empresa", "Empresa AMG"]], "agentes"],
  ["Skills", "layers", [["skills", "Skills"], ["galeria", "Galeria"]], "agentes"],
  ["Equipa", "users", [["equipa", "Equipa"], ["aovivo", "Ao vivo"], ["agentes", "Agentes"], ["historico", "Histórico"]], "agentes"],
  ["Ten Fold", "spark", [["tenfold", "Ten Fold"]], "negocios"],
  ["Trabalho", "building", [["empresas", "Empresas"], ["projetos", "Projetos"], ["codigo", "Código"], ["entregas", "Entregas"], ["baredesk", "BareDesk"], ["kit", "Kit do Claude"]], "negocios"],
  ["Radar", "target", [["radar", "Radar"], ["crm", "CRM"]], "negocios"],   // E-mails (3 nov): do Radar à resposta; CRM (2 nov): o seguimento do Radar até ao negócio
  ["Fábrica Etsy", "bag", [["etsy", "Fábrica Etsy"]], "negocios"],
  ["Sala de Trading", "trend", [["trading", "Sala de Trading"], ["fundednext", "FundedNext"], ["robos", "Robôs"], ["sinal", "Sinal na notícia"], ["reforco", "Reforço na notícia", true], ["gap", "Gap da manhã", true], ["mprofile", "Market Profile", true]], "trading"],   // 2 dez: menos separadores; os três últimos abrem pela «Mais ferramentas» da sala
  ["Estudo 044", "target", [["estudo044", "Estudo 044"]], "trading"],   // Marco (farol-rebrand): o estudo das trades do 044, só leitura
  ["Análise", "chart", [["analise", "Análise"], ["uso", "Uso de IA"], ["despesas", "Despesas"]], "sistema"],
  ["Sistema", "gear", [["memoria", "Memória"], ["saude", "Saúde"], ["definicoes", "Definições"]], "sistema"],
];
// 19 dez, David: «o que não usamos, tira por completo»: nem na barra, nem no Ctrl+K, nem nas Salas do telemóvel. As páginas
// continuam a abrir pelo endereço (#/copy, #/mensagens…) e o que corre por trás liga-se na Consola, #/arquivo (backend/app/modulos.py).
// Para voltar a mostrar uma, passa a linha dela para o NAV.
const FORA = [
  ["Copy Trading", "target", [["copy", "Copy Trading"]], "arquivo"],   // 19 dez, David: fora da barra, estorvava; 2 dez, Marco: as trades do 044 (Telegram) no momento em que saem, com os níveis dele e o livro em papel
  ["Chat", "chat", [["mensagens", "Chat"]], "arquivo"],
  ["Fotos", "fotos", [["fotos", "Fotos"]], "arquivo"],   // the Ten Fold's photo library (30 Oct, Marco: «uma livraria... para fotos») // the main work (Marco, 27 Oct): its own entry, first in Negócios
  ["Afiliados", "link", [["afiliados", "Afiliados"]], "arquivo"],   // 3 nov, Marco: affiliate marketing, aprender e registar
  ["Vinted", "bag", [["vinted", "Vinted Radar"]], "arquivo"],   // 11 nov, David: artigos do Vinted abaixo do preço de mercado
  ["Anúncios", "target", [["anuncios", "Anúncios em alta"]], "arquivo"],   // 25 nov, David: anúncios da Meta que começaram há pouco e aguentam 2+ dias (UZ, PT, UA)
  ["Memecoins", "bolt", [["meme-cerebro", "Cérebro"], ["memes", "Quem acerta"], ["meme-calls", "Calls"], ["meme-moedas", "Moedas"], ["meme-agentes", "Agentes"], ["aovivo", "Ao vivo", true]], "arquivo"],   // 16 nov, Marco: «o maior cérebro de memecoins», os agentes que vigiam DEX e redes (+ gmgn-tracker)
  ["Mercados", "candles", [["mercados", "Mercados"]], "arquivo"],
];
// 27 dez 2026 (auditoria AMG): a barra mostra primeiro o que dá trabalho diário (Hoje, Tarefas, Radar/CRM, Sala de Trading,
// Skills); o resto fica dobrado em «Mais», fechado por omissão. Nenhuma rota sai: o Ctrl+K, o telemóvel e os endereços continuam iguais.
// 27 dez 2026, mais tarde (Marco: «podes tirar esse chat, aquela página enorme... esse chat fica desnecessário»): o chat do
// Cérebro sai da barra principal e fica recolhido em «Mais». O comando rápido é o Farol no entalhe + ⌘K. A rota #/cerebro fica.
const SIDE_DIA = ["home", "tarefas", "radar", "trading", "skills"];
const sideId = (e) => e[2][0][0];
function sideHtml(r) {
  const link = ([label, ic, pages, sec], i, extra) =>
    `<a class="side-link ${extra} ${pages.some(([id]) => id === r.tab) ? "active" : ""} ${pages.filter(([, , hidden]) => !hidden).length > 1 ? "is-folder" : ""}" href="#/${pages[0][0]}" data-nav="${i}">${icon(ic)}<span>${t(label)}</span>${badgeHtml(pages[0][0])}</a>`;
  const idx = NAV.map((e, i) => [e, i]);
  const dia = SIDE_DIA.map((id) => idx.find(([e]) => sideId(e) === id)).filter(Boolean);
  const resto = idx.filter(([e]) => !SIDE_DIA.includes(sideId(e)));
  const restoAtivo = resto.some(([e]) => e[2].some(([id]) => id === r.tab));
  return `<div class="side-group"><i>01</i>${t("Dia")}</div>`
    + dia.map(([e, i]) => link(e, i, "")).join("")
    + `<div class="side-group side-more" data-more role="button"><i>02</i>${t("Mais")}<small>${resto.length}</small></div>`
    + resto.map(([e, i], k) => (k === 0 || e[3] !== resto[k - 1][0][3] ? `<div class="side-sub more-item">${t(SECTIONS[e[3]][1])}</div>` : "") + link(e, i, "more-item")).join("")
    + `<span hidden data-more-active="${restoAtivo ? 1 : 0}"></span>`;
}
const TABS = [...NAV, ...FORA].flatMap(([, , pages]) => pages);
// the icon of a page inside its entry's folder (the Finder card of the sidebar); a page not here takes its entry's icon
const PAGE_ICON = { crm: "users", vinted: "bag", aprovacoes: "check", semana: "calendar", galeria: "grid", aovivo: "bolt", agentes: "bot",
  historico: "history", codigo: "code", entregas: "check", kit: "layers", projetos: "folder", sinal: "news", fundednext: "wallet",
  robos: "bot", gap: "chart", uso: "chart", despesas: "wallet", memoria: "layers", saude: "spark", definicoes: "gear" };
// the entry and the section a page belongs to: {entry, section: ["04", "Trading"]}
function navOf(tab) {
  const entry = [...NAV, ...FORA].find(([, , pages]) => pages.some(([id]) => id === tab));
  return entry ? { entry, section: SECTIONS[entry[3]] } : null;
}
const badgeCount = {}; // page id -> number, kept so tabs drawn later show it too
const badgeHtml = (id) => `<i class="badge ${badgeHot[id] ? "hot" : ""}" data-badge="${id}" ${badgeCount[id] ? "" : "hidden"}>${badgeCount[id] || ""}</i>`;
const badgeHot = {};   // page id -> true: the number is something new for this person, lit (the Tarefas of the sidebar)
function setBadge(id, n, hot = false, title = "") {
  badgeCount[id] = n; badgeHot[id] = hot;
  document.querySelectorAll(`[data-badge="${id}"]`).forEach((b) => { b.textContent = n; b.hidden = !n; b.classList.toggle("hot", hot); b.title = title; });
}

function route() {
  const hash = location.hash;
  const linked = hash.match(/^#task-(\d+)$/); // "Open Task" from the widget
  if (linked) { openTask = Number(linked[1]); return { tab: "tarefas" }; }
  let [, tab = "home", company, section] = hash.replace(/^#/, "").split("/");
  tab = { niggaz: "empresa" }[tab] || tab; // the old name of the agents' page: old links still open it
  return { tab: TABS.some(([id]) => id === tab) ? tab : "home", company, section };
}

function render() {
  const r = route();
  $("tabs").innerHTML = sideHtml(r);
  // 06 · Arquivo: folded unless asked for (or a page of it is open); the group's title opens and closes it
  $("tabs").classList.toggle("arch-open", localStorage.getItem("amg-arch") === "1" || navOf(r.tab)?.entry[3] === "arquivo");
  $("tabs").classList.toggle("more-open", localStorage.getItem("amg-more") === "1" || $("tabs").querySelector("[data-more-active]")?.dataset.moreActive === "1");
  $("side-fly").hidden = true;
  $("view").scrollTop = 0;
  $("view").onclick = null; // a page's own click handling ends with the page
  // the pages of the Team AI Hub (frontend/hub/*.js) take the place of the older ones with the same name
  const views = { home: viewHome, semana: viewWeek, tarefas: viewTasks, aprovacoes: viewApprovals, empresas: viewCompanies, codigo: viewCode,
    historico: viewHistory, equipa: viewTeam, ...HUB_VIEWS };
  loadStats().catch(() => {}); // the sidebar was redrawn: put the counters back
  // a slow page that fails after somebody already moved on must not write its error over the next page
  views[r.tab](r).catch((e) => { if (e.message !== "unauthorized" && route().tab === r.tab) $("view").innerHTML = `<p class="error">${esc(e.message)}</p>`; });
}
window.addEventListener("hashchange", render);

// Finder (16 nov, David: «como se fosse um finder... quando metemos o rato no radar aparece em pequeno a Vinted e o CRM»):
// each entry of the sidebar is a folder, and the mouse on one shows its pages in a small card beside it, each opening on
// its own. With the sidebar folded to icons (the widget's window) every entry shows its card, so the name is there too.
let flyTimer = 0;
function sideFly(link) {
  clearTimeout(flyTimer);
  const fly = $("side-fly"), entry = link && NAV[Number(link.dataset.nav)], tab = route().tab;
  const pages = entry ? entry[2].filter(([id, , hidden]) => !hidden || id === tab) : [];
  if (!pages.length || (pages.length < 2 && !$("app").classList.contains("collapsed"))) { fly.hidden = true; return; }
  fly.innerHTML = `<div class="fly-h">${icon(pages.length > 1 ? "folder" : entry[1])}<b>${esc(t(entry[0]))}</b>${pages.length > 1 ? `<small>${pages.length} ${t("páginas")}</small>` : ""}</div>`
    + (pages.length > 1 ? pages.map(([id, label]) => `<a class="fly-i ${id === tab ? "on" : ""}" href="#/${id}">${icon(PAGE_ICON[id] || entry[1])}<span>${esc(t(label))}</span>${badgeHtml(id)}</a>`).join("") : "");
  fly.hidden = false;
  const r = link.getBoundingClientRect();
  fly.style.left = `${Math.round(r.right + 10)}px`;
  fly.style.top = `${Math.round(Math.max(8, Math.min(r.top - 8, innerHeight - fly.offsetHeight - 8)))}px`;
}
const flyLater = () => { clearTimeout(flyTimer); flyTimer = setTimeout(() => { $("side-fly").hidden = true; }, 220); };
if (matchMedia("(hover: hover)").matches) {
  $("tabs").onmouseover = (e) => { const link = e.target.closest(".side-link"); if (link) sideFly(link); };
  $("tabs").onmouseleave = flyLater;
  $("side-fly").onmouseenter = () => clearTimeout(flyTimer);
  $("side-fly").onmouseleave = flyLater;
}
$("tabs").addEventListener("click", (e) => {
  if (e.target.closest("[data-more]")) {
    const open = !$("tabs").classList.contains("more-open");
    localStorage.setItem("amg-more", open ? "1" : "0");
    $("tabs").classList.toggle("more-open", open);
    return;
  }
  if (!e.target.closest("[data-arch]")) return;
  const open = !$("tabs").classList.contains("arch-open");
  localStorage.setItem("amg-arch", open ? "1" : "0");
  $("tabs").classList.toggle("arch-open", open);
});
$("side-fly").onclick = (e) => { if (e.target.closest("a")) $("side-fly").hidden = true; };

// On top of every page, like a Finder window: where the page is (section › folder › page) on the left and the search on
// the right, which opens the Ctrl+K search under it. Then the tabs of the folder. A page redraws #view whenever it likes,
// so they are put back each time its content changes. The phone has its own bar and search (mobile.js).
function drawSubtabs() {
  const view = $("view"), tab = route().tab, where = navOf(tab);
  if (!view.firstElementChild || view.querySelector(":scope > .fbar, :scope > .subtabs")) return;
  const pages = ((where || {}).entry?.[2] || []).filter(([id, , hidden]) => !hidden || id === tab);
  if (pages.length > 1) view.insertAdjacentHTML("afterbegin", `<nav class="subtabs">${pages.map(([id, label]) =>
    `<a class="${id === tab ? "on" : ""}" href="#/${id}">${t(label)}${badgeHtml(id)}</a>`).join("")}</nav>`);
  if (!where || document.documentElement.classList.contains("is-phone")) return;
  const [entry, ic, list] = where.entry, page = list.find(([id]) => id === tab);
  view.insertAdjacentHTML("afterbegin", `<div class="fbar"><nav class="fpath"><span>${esc(t(where.section[1]))}</span>${icon("chevron")}
    <a href="#/${list[0][0]}">${icon(list.length > 1 ? "folder" : ic)}${esc(t(entry))}</a>${page[1] !== entry ? `${icon("chevron")}<b>${icon(PAGE_ICON[tab] || ic)}${esc(t(page[1]))}</b>` : ""}</nav>
    <button class="fsearch" type="button" data-fsearch>${icon("search")}<span>${t("Procurar no Hub")}</span><kbd>${/Mac|iP/.test(navigator.platform) ? "⌘" : "Ctrl "}K</kbd></button></div>`);
  view.querySelector("[data-fsearch]").onclick = (e) => togglePalette(true, e.currentTarget.getBoundingClientRect());
}
new MutationObserver(drawSubtabs).observe($("view"), { childList: true });

/* ---------- shared loaders (each only runs if its element is on screen) ---------- */
async function loadStats() {
  const [team, tasks, approvals] = await Promise.all([api("/api/team"), api("/api/tasks"), api("/api/approvals")]);
  teamNames = Object.fromEntries(team.map((m) => [m.user, m.display_name]));
  const active = tasks.filter((t) => ["IN_PROGRESS", "WAITING_APPROVAL", "PAUSED", "NEEDS_HELP"].includes(t.status)).length;
  const pending = approvals.filter((a) => a.status === "PENDING").length;
  const week = team.reduce((sum, m) => sum + (Number(m.week_cost_usd) || 0), 0);
  drawHud(team, active, pending, week);
  setBadge("aprovacoes", pending);   // the Tarefas number is the new tasks for this person (shell.js, taskNews)
  if (!$("tiles")) return;
  paint($("tiles"), [[active, "Em curso"], [pending, "Aprovações", pending ? "orange" : ""],
    [`$${week.toFixed(2)}`, "Gasto esta semana"]]
    .map(([n, label, tone = ""]) => `<div class="tile ${tone}"><span>${label}</span><b>${n}</b></div>`).join(""));
}

/* HUD: always-visible strip, so everybody is in the loop on every tab */
let hudData = null;
function drawHud(team, active, pending, week) {
  if (team) hudData = { team, active, pending, week };
  document.querySelectorAll("[data-pn-live]").forEach((el) => { el.outerHTML = ui.live(); });   // the «N de 3 online» beside every title
  if (!hudData || !$("hud")) return;
  const { team: t, active: a, pending: p, week: w } = hudData;
  paint($("hud"), `
    <div class="hud-agents">${t.map((m) => `<a class="hud-agent" href="#/home" title="${esc(m.display_name)}: ${esc(STATUS_PT[m.status] || m.status)}${m.task ? " · " + esc(m.task) : ""}">
      <span class="dot ${m.status === "ERROR" ? "err" : m.status !== "OFFLINE" ? "on" : "off"}"></span>${esc(m.display_name)}</a>`).join("")}</div>
    <div class="hud-stats">
      <span><b>${a}</b> em curso</span>
      <span class="${p ? "warn" : ""}"><b>${p}</b> aprovaç${p === 1 ? "ão" : "ões"}</span>
      <span><b>$${w.toFixed(2)}</b> esta semana</span>
      <span class="clock">${new Date().toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" })}</span>
    </div>`);
}

async function loadAgents() {
  if (!$("agents") && !$("presence")) return;
  const team = await api("/api/team");
  teamNames = Object.fromEntries(team.map((m) => [m.user, m.display_name]));
  if ($("presence")) {
    paint($("presence"), team.map((m) => {
      const on = m.status !== "OFFLINE", label = STATUS_PT[m.status] || m.status;
      return `<a class="who ${on ? "on" : "off"}" href="#/equipa" title="${esc(m.display_name)}: ${esc(label)}${m.task ? " · " + esc(m.task) : ""}">
        <span class="who-ava">${letter(m.display_name)}<i class="dot ${m.status === "ERROR" ? "err" : on ? "on" : "off"}"></i></span>
        <b>${esc(m.display_name)}</b><small>${esc(label)}</small></a>`;
    }).join(""));
  }
  if (!$("agents")) return;
  paint($("agents"), team.map((m) => {
    const on = m.status !== "OFFLINE", pct = Number(m.progress) || 0;
    return `<div class="agent ${on ? "on" : "off"}">
      <div class="agent-top"><span class="dot ${m.status === "ERROR" ? "err" : on ? "on" : "off"}" title="${esc(STATUS_PT[m.status] || m.status)}"></span>
        <b>${esc(m.display_name)}</b><span class="agent-state">${esc(STATUS_PT[m.status] || m.status)}</span></div>
      <div class="agent-task">${m.task ? esc(m.task) : '<span class="muted">Sem tarefa agora</span>'}</div>
      <div class="bar"><i style="width:${pct}%"></i></div>
      <div class="muted small">${pct}%${m.last_seen ? " · visto às " + time(m.last_seen) : ""}</div>
      ${m.current_action ? `<div class="small"><span class="muted">Agora:</span> ${esc(m.current_action)}</div>` : ""}
      ${m.next_action ? `<div class="small"><span class="muted">A seguir:</span> ${esc(m.next_action)}</div>` : ""}
      ${m.error ? `<div class="error small">${esc(m.error)}</div>` : ""}
    </div>`;
  }).join(""));
}

async function loadToday() {
  if (!$("today")) return;
  const tasks = (await api("/api/tasks")).filter((t) => !["COMPLETED", "FAILED", "STOPPED"].includes(t.status));
  paint($("today"), tasks.length ? tasks.slice(0, 8).map((t) => `
    <a class="plan-row" href="#task-${t.id}">
      <span class="avatar">${initial(nameOf(t.assignee))}</span>
      <div class="plan-main"><b>${esc(t.title)}</b><div class="muted small">${esc(nameOf(t.assignee))} · ${esc(TASK_PT[t.status] || t.status)}${t.next_action ? " · a seguir: " + esc(t.next_action) : ""}</div></div>
      <div class="plan-pct"><div class="bar"><i style="width:${Number(t.progress) || 0}%"></i></div><span class="muted small">${Number(t.progress) || 0}%</span></div>
    </a>`).join("") : '<div class="empty">Sem tarefas por fazer. Cria uma em Tarefas.</div>');
}

/* ---------- notifications: toasts, bell, and a summary when you open the site ---------- */
let seenTasks = null, seenApprovals = null; // null until the first look, so opening the site is not a flood of toasts
const inbox = [];
function notify(text, href) {
  inbox.unshift({ text, href, at: new Date().toISOString() });
  inbox.length = Math.min(inbox.length, 30);
  updateBell(true);
  const el = document.createElement("a");
  el.className = "toast"; el.href = href || "#/home";
  el.innerHTML = `<b>${esc(text)}</b><span class="muted small">agora</span>`;
  $("toasts").append(el);
  setTimeout(() => el.classList.add("out"), 6000);
  setTimeout(() => el.remove(), 6600);
}
let unread = 0;
function updateBell(add = false) {
  if (window.hubBell) return; // the Hub counts unread notifications on the server
  if (add) unread++;
  $("bell-n").textContent = unread; $("bell-n").hidden = !unread;
}
async function checkNews() {
  if (window.hubNews) return hubNews(); // notifications come from the server: they survive a reload and are per person
  const [tasks, approvals] = await Promise.all([api("/api/tasks"), api("/api/approvals")]);
  const pend = approvals.filter((a) => a.status === "PENDING");
  if (seenTasks === null) {
    seenTasks = new Set(tasks.map((t) => t.id)); seenApprovals = new Set(pend.map((a) => a.id));
    const mine = tasks.filter((t) => t.assignee === me.username && !["COMPLETED", "FAILED", "STOPPED"].includes(t.status)).length;
    const live = tasks.filter((t) => ["IN_PROGRESS", "WAITING_APPROVAL", "PAUSED", "NEEDS_HELP"].includes(t.status)).length;
    if (mine || live || pend.length) notify(`Olá ${me.display_name}: ${mine} tarefa${mine === 1 ? "" : "s"} tua${mine === 1 ? "" : "s"}, ${live} em curso na equipa, ${pend.length} aprovaç${pend.length === 1 ? "ão" : "ões"} pendente${pend.length === 1 ? "" : "s"}.`, "#/home");
    return;
  }
  for (const t of tasks) if (!seenTasks.has(t.id)) { seenTasks.add(t.id); notify(`Nova tarefa para ${nameOf(t.assignee)}: ${t.title}`, `#task-${t.id}`); }
  for (const a of pend) if (!seenApprovals.has(a.id)) { seenApprovals.add(a.id); notify(`${nameOf(a.user)} pede aprovação: ${a.action}`, "#/home"); }
}
function openInbox() {
  unread = 0; updateBell();
  openModal(`<h3>Notificações</h3>${inbox.length ? inbox.map((n) => `<a class="plan-row" href="${esc(n.href || "#/home")}" data-close><div class="plan-main"><b>${esc(n.text)}</b><div class="muted small">${time(n.at)}</div></div></a>`).join("") : '<p class="muted">Nada de novo.</p>'}
    <p><button class="ghost" data-close>Fechar</button></p>`);
}

async function loadMeters() {
  if (!$("meters")) return;
  const team = await api("/api/team");
  paint($("meters"), team.map((m) => `
    <div class="card">
      <div class="person"><span class="avatar">${initial(m.display_name)}</span><div><b>${esc(m.display_name)}</b><div class="muted">${esc(m.role)}</div></div></div>
      ${meter("Claude esta semana", m.week_pct, `$${m.week_cost_usd} de $${m.week_budget_usd}`)}
      ${meter("Higgsfield", m.higgsfield_pct, m.higgsfield_pct == null ? "por definir" : "")}
    </div>`).join(""));
}

async function loadTeam() {
  if (!$("team")) return;
  const team = await api("/api/team");
  paint($("team"), team.map((m) => `
    <div class="card">
      <b>${esc(m.display_name)}</b> <span class="tag">${esc(m.role)}</span>
      <div class="status s-${esc(m.status)}">● ${esc(m.status)}</div>
      <div>${m.task ? esc(m.task) : '<span class="muted">Sem tarefa agora</span>'}</div>
      <div class="bar"><i style="width:${Number(m.progress) || 0}%"></i></div>
      <div class="muted">${Number(m.progress) || 0}%${m.last_seen ? " · visto às " + time(m.last_seen) : ""}</div>
      ${m.current_action ? `<div class="muted">Agora: ${esc(m.current_action)}</div>` : ""}
      ${m.last_action ? `<div class="muted">Antes: ${esc(m.last_action)}</div>` : ""}
      ${m.next_action ? `<div class="muted">A seguir: ${esc(m.next_action)}</div>` : ""}
      ${m.error ? `<div class="error">${esc(m.error)}</div>` : ""}
    </div>`).join(""));
}

function eventHtml(a, relative = false) {
  return `<div class="event"><span class="avatar">${initial(a.name || a.user)}</span>
    <div><b>${esc(a.name || a.user)}</b> <span class="muted">${esc(a.message.replace(a.name || "\u0000", "").trim())}</span></div>
    <span class="when" title="${esc(dayLabel(a.created_at))} ${time(a.created_at)}">${relative ? ago(a.created_at) : time(a.created_at)}</span></div>`;
}

async function loadRecent() {
  if (!$("recent")) return;
  const NOISE = ["login", "hub_online", "hub_offline", "agent_online", "agent_offline"]; // who is online lives in the icons above; this is what people DID
  const items = (await api("/api/history?limit=80")).filter((a) => !NOISE.includes(a.kind)).slice(0, 10);
  paint($("recent"), items.length ? items.map((a) => eventHtml(a, true)).join("") : '<p class="muted">Ainda sem atividade. Assim que alguém fizer alguma coisa, aparece aqui.</p>');
}

async function loadTimeline() {
  if (!$("timeline")) return;
  const all = await api("/api/history?limit=300");
  const names = [...new Map(all.map((a) => [a.user, a.name])).entries()];
  paint($("who-chips"), [["", "Todos"], ...names].map(([u, n]) => `<span class="chip ${u === historyFilter ? "active" : ""}" data-u="${esc(u)}">${esc(n)}</span>`).join(""));
  const items = historyFilter ? all.filter((a) => a.user === historyFilter) : all;
  let last = "";
  paint($("timeline"), items.length ? items.map((a) => {
    const d = dayLabel(a.created_at);
    const head = d !== last ? `<div class="day">${esc(d)}</div>` : "";
    last = d;
    return head + eventHtml(a);
  }).join("") : '<div class="empty">Nada por aqui ainda.</div>');
}

const AREA_LABELS = {
  sections: "Secções", layout: "Layout", snippets: "Snippets", templates: "Templates", assets: "Assets", config: "Config",
  locales: "Idiomas", docs: "Documentos", backend: "Servidor", frontend: "Site", widget: "Widget", agent: "Agente",
  scripts: "Scripts", library: "Biblioteca", tests: "Testes", ads: "Anúncios", "(raiz)": "Raiz do projeto",
};
const areaLabel = (name) => AREA_LABELS[name] || name;
const ago = (iso) => {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 1 ? "agora" : m < 60 ? `há ${m} min` : m < 1440 ? `há ${Math.round(m / 60)} h` : `há ${Math.round(m / 1440)} d`;
};
const diffStat = (a, d) => `<span class="add">+${a}</span> <span class="del">−${d}</span>`;

function commitHtml(c, full = true) {
  const link = (inner) => (c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener" title="Abrir no GitHub">${inner}</a>` : inner);
  const stats = c.stats ? `<span class="muted">${c.stats.files} ficheiro${c.stats.files === 1 ? "" : "s"}</span> ${diffStat(c.stats.added, c.stats.deleted)}` : "";
  const areas = c.areas.map((a) => `<span class="area" title="${esc(a.name)}">${esc(areaLabel(a.name))} <i>${a.files}</i></span>`).join("");
  const files = c.files?.length ? `
    <details class="files"><summary>Ver os ${c.stats.files} ficheiros alterados</summary>
      ${c.files.map((f) => `<div class="file"><code>${esc(f.path)}</code><span>${f.binary ? '<span class="muted">binário</span>' : diffStat(f.added, f.deleted)}</span></div>`).join("")}
      ${c.stats.files > c.files.length ? `<div class="muted">… e mais ${c.stats.files - c.files.length}</div>` : ""}
    </details>` : "";
  return `<article class="commit">
    <span class="avatar">${initial(c.author)}</span>
    <div class="commit-main">
      <div class="commit-head"><b>${esc(c.author)}</b><span class="muted">${ago(c.date)} · ${time(c.date)}</span>
        <span class="tag">${esc(c.repo)}</span>${link(`<code>${esc(c.sha.slice(0, 7))}</code>`)}</div>
      <div class="commit-msg">${esc(c.message)}</div>
      ${full && c.body ? `<div class="commit-body">${esc(c.body)}</div>` : ""}
      ${full ? `<div class="commit-where">${areas}${stats ? `<span class="spacer"></span>${stats}` : ""}</div>${files}` : ""}
    </div></article>`;
}

let commitRepo = "", commitAuthor = "", commitLimit = 100;
async function loadCommits() {
  if ($("commit-list")) {
    const all = await api(`/api/commits?limit=${commitLimit}`);
    const sig = all.map((c) => c.sha).join() + commitRepo + commitAuthor;
    if ($("commit-list").dataset.sig === sig) return; // nothing new: keep open file lists and scroll as they are
    $("commit-list").dataset.sig = sig;
    if ($("commit-count")) { $("commit-count").textContent = `A mostrar ${all.length} commits`; $("more-commits").hidden = all.length < commitLimit; }
    const repos = [...new Set(all.map((c) => c.repo))], authors = [...new Set(all.map((c) => c.author))];
    $("repo-chips").innerHTML = '<span class="chip-label">Onde</span>' + ["", ...repos].map((r) => `<span class="chip ${r === commitRepo ? "active" : ""}" data-r="${esc(r)}">${esc(r || "Todos")}</span>`).join("");
    $("author-chips").innerHTML = '<span class="chip-label">Quem</span>' + ["", ...authors].map((a) => `<span class="chip ${a === commitAuthor ? "active" : ""}" data-a="${esc(a)}">${esc(a || "Todos")}</span>`).join("");
    const items = all.filter((c) => (!commitRepo || c.repo === commitRepo) && (!commitAuthor || c.author === commitAuthor));

    const per = new Map();
    for (const c of items) {
      const p = per.get(c.author) || { n: 0, files: 0, add: 0, del: 0, areas: new Set(), last: c.date };
      p.n++; p.files += c.stats?.files || 0; p.add += c.stats?.added || 0; p.del += c.stats?.deleted || 0;
      c.areas.forEach((a) => p.areas.add(areaLabel(a.name)));
      per.set(c.author, p);
    }
    $("who-summary").innerHTML = [...per].map(([name, p]) => `
      <div class="card"><div class="person"><span class="avatar">${initial(name)}</span><div><b>${esc(name)}</b><div class="muted">último ${ago(p.last)}</div></div></div>
        <div class="summary-nums"><div><b>${p.n}</b><span>commits</span></div><div><b>${p.files}</b><span>ficheiros</span></div><div>${diffStat(p.add, p.del)}<span>linhas</span></div></div>
        <div class="muted small">Mexeu em: ${[...p.areas].map(esc).join(", ") || "—"}</div></div>`).join("");

    let last = "";
    $("commit-list").innerHTML = items.length ? items.map((c) => {
      const d = dayLabel(c.date);
      const head = d !== last ? `<div class="day">${esc(d)}</div>` : "";
      last = d;
      return head + commitHtml(c);
    }).join("") : '<div class="empty">Sem commits para mostrar. Confirma o repositório em library/repos.json.</div>';
  }
  if ($("recent-commits")) {
    const recent = await api("/api/commits?limit=5");
    $("recent-commits").innerHTML = recent.length ? recent.map((c) => commitHtml(c, false)).join("") : '<p class="muted">Sem commits para mostrar.</p>';
  }
}

async function viewCode() {
  $("view").innerHTML = `
    <div class="page-head"><div><h2>Código</h2><p>Quem mexeu, onde e quanto, em cada commit do GitHub. Atualiza sozinho.</p></div></div>
    <div id="worktree"></div>
    <div class="chips" id="author-chips"></div><div class="chips" id="repo-chips"></div>
    <div class="grid" id="who-summary"></div>
    <div class="section-title">Commits</div>
    <div class="timeline" id="commit-list"><p class="muted">A carregar…</p></div>
    <p class="more"><span class="muted" id="commit-count"></span> <button class="ghost" id="more-commits">Ver mais commits</button></p>`;
  $("more-commits").onclick = async () => { commitLimit += 100; await Promise.all([loadWorktree(), loadCommits()]); };
  $("repo-chips").onclick = (e) => { if (e.target.dataset.r !== undefined) { commitRepo = e.target.dataset.r; loadCommits(); } };
  $("author-chips").onclick = (e) => { if (e.target.dataset.a !== undefined) { commitAuthor = e.target.dataset.a; loadCommits(); } };
  await loadCommits();
}

async function loadApprovals() {
  if (!$("approvals")) return;
  const pending = (await api("/api/approvals")).filter((a) => a.status === "PENDING");
  paint($("approvals"), pending.length ? pending.map((a) => `
    <div class="card approval">
      <span>🟡 O agente de <b>${esc(nameOf(a.user))}</b> pede aprovação: <b>${esc(a.action)}</b>
        ${a.task_id ? `(TASK-${a.task_id})` : ""}<br><span class="muted">${esc(a.detail)}</span></span>
      <span>${me.lead
        ? `<button class="primary" data-ap="${a.id}" data-ok="1">Aprovar</button> <button class="danger" data-ap="${a.id}">Recusar</button>`
        : '<span class="muted">À espera do Owner</span>'}</span>
    </div>`).join("") : '<p class="muted">Nada à espera de aprovação.</p>');
}

async function loadTasks() {
  if (!$("tasks")) return;
  const tasks = await api("/api/tasks");
  const live = ["IN_PROGRESS", "WAITING_APPROVAL", "PAUSED", "NEEDS_HELP"];
  paint($("tasks"), "<tr><th>#</th><th>Título</th><th>Quem</th><th>Estado</th><th>Progresso</th><th>Última ação</th><th></th></tr>" +
    tasks.map((t) => `
      <tr class="clickable" data-id="${t.id}">
        <td>${t.id}</td><td>${esc(t.title)}</td><td>${esc(nameOf(t.assignee))}</td><td>${esc(TASK_PT[t.status] || t.status)}</td>
        <td>${t.progress}%</td><td>${esc(t.last_action)}</td>
        <td>${["IN_PROGRESS", "WAITING_APPROVAL"].includes(t.status) ? `<button class="ghost" data-act="pause" data-id="${t.id}">Pausar</button>` : ""}
            ${["PAUSED", "NEEDS_HELP"].includes(t.status) ? `<button class="ghost" data-act="resume" data-id="${t.id}">Retomar</button>` : ""}
            ${live.includes(t.status) ? `<button class="danger" data-act="stop" data-id="${t.id}">Parar</button>` : ""}</td>
      </tr>`).join(""));
  if (openTask) showTask(openTask);
}

async function loadUsage() {
  if (!$("usage")) return;
  const rows = await api("/api/usage");
  $("usage").innerHTML = "<tr><th>Quem</th><th>Execuções</th><th>Input</th><th>Output</th><th>Cache</th><th>Custo estimado</th></tr>" +
    rows.map((u) => `<tr><td>${esc(u.user)}</td><td>${u.runs}</td><td>${u.input_tokens}</td><td>${u.output_tokens}</td><td>${u.cache_read_tokens}</td><td>$${u.cost_usd.toFixed(4)}</td></tr>`).join("");
}

/* ---------- views ---------- */

const MONTHS = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"];
const shortDate = (iso) => { const d = new Date(iso + "T12:00:00"); return `${String(d.getDate()).padStart(2, "0")} ${MONTHS[d.getMonth()]}`; };


// Work in progress: files edited since the last commit. Shown the moment someone touches something, no commit or push needed.
const wtAgo = (epoch) => (epoch ? ago(new Date(epoch * 1000).toISOString()) : "—");
const WT_STATUS = { alterado: "ALTERADO", novo: "NOVO", apagado: "APAGADO" };

function pendingBlock(pending) {
  if (!pending?.length) return '<div class="pending none"><span class="pending-title">A mexer agora, sem commit</span><span class="muted small">Nada por guardar: tudo o que foi feito já tem commit.</span></div>';
  return `<div class="pending"><div class="pending-title">A mexer agora, sem commit</div>${pending.map((r) => `
    <div class="pending-row"><b>${esc(r.repo)}</b><span>${r.count} ficheiro${r.count === 1 ? "" : "s"}</span>
      <span><span class="add">+${r.added}</span> <span class="del">−${r.deleted}</span></span><span class="muted">${wtAgo(r.newest)}</span><span class="muted">no PC de ${esc(r.user || "?")}</span></div>
    <div class="pending-files">${r.files.slice(0, 3).map((f) => `<span><i>${WT_STATUS[f.status] || f.status}</i> ${esc(f.path)}</span>`).join("")}${r.count > 3 ? `<span class="muted">… e mais ${r.count - 3}</span>` : ""}</div>`).join("")}</div>`;
}

let worktreeSig = "";
async function loadWorktree() {
  if (!$("worktree")) return;
  const data = await api("/api/worktree");
  const sig = JSON.stringify(data.map((r) => [r.repo, r.count, r.newest, r.added, r.deleted]));
  if (sig === worktreeSig && $("worktree").dataset.ready) return; // nothing changed: keep open file lists as they are
  worktreeSig = sig;
  $("worktree").dataset.ready = "1";
  $("worktree").innerHTML = `<div class="section-title">A mexer agora · sem commit</div>` + (data.length ? data.map((r) => `
    <div class="card wt-card">
      <div class="wt-head"><b>${esc(r.repo)}</b><span class="tag">${esc(r.branch)}</span><span class="muted">no PC de ${esc(r.user || "?")}</span><span class="spacer"></span>
        <span>${r.count} ficheiro${r.count === 1 ? "" : "s"}</span> <span><span class="add">+${r.added}</span> <span class="del">−${r.deleted}</span></span><span class="muted">último ${wtAgo(r.newest)}</span></div>
      <details class="files" open><summary>Ficheiros ainda por guardar</summary>
        ${r.files.map((f) => `<div class="file"><span><i class="wt-status ${f.status}">${WT_STATUS[f.status] || f.status}</i> <code>${esc(f.path)}</code></span><span class="muted">${wtAgo(f.mtime)} ${f.status === "apagado" ? "" : `<span class="add">+${f.added}</span> <span class="del">−${f.deleted}</span>`}</span></div>`).join("")}
      </details></div>`).join("") : '<div class="empty">Nada por guardar: tudo o que foi feito já tem commit.</div>');
}

// The week: pick a day, see what each person did that day, newest first. Names are the team's, or Git's for anyone else.
const KEY_LABEL = { ponto: "Ponto", task_done: "Feito", commit: "Commit", task_created: "Nova", library_edit: "Edição" };
const keyText = (f) => f.what === "commit" ? (f.message || f.text.replace(/^commit em [^:]+: /, "")) : f.what === "ponto" ? "Bateu o ponto" : f.text;
const keyRow = (f) => `<div class="wr-item"><span class="wr-tag ${f.what}">${KEY_LABEL[f.what]}</span><b>${esc(f.who)}</b><span>${esc(keyText(f))}</span><span class="t">${time(f.when)}</span></div>`;
let weekData = null, weekDay = null; // weekDay: the day shown in Semana (null = today)

function weekRow(f) {
  const sha = f.sha ? (f.url ? `<a class="wk-sha" href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.sha)}</a>` : `<span class="wk-sha">${esc(f.sha)}</span>`) : "";
  return `<div class="wk-row"><span class="wk-time">${time(f.when)}</span><span class="wk-tag ${f.what}">${KEY_LABEL[f.what]}</span>
    <span class="wk-text">${esc(keyText(f))}</span>${f.repo ? `<span class="wk-repo">${esc(f.repo)}</span>` : ""}${sha}</div>`;
}

function weekReportHtml(w) {
  const day = Math.min(weekDay ?? w.today, w.today);
  const dateOf = (i) => { const d = new Date(w.from + "T12:00:00"); d.setDate(d.getDate() + i); return d; };
  const seg = w.days.map((d, i) => `<button class="${i === day ? "on" : ""} ${i === w.today ? "today" : ""}" data-day="${i}" ${i > w.today ? "disabled" : ""}>
      <span>${esc(d)}</span><b>${dateOf(i).getDate()}</b><i>${(w.by_day[i] || []).length || ""}</i></button>`).join("");

  // one block per person, the busiest first; inside, newest first
  const people = new Map();
  for (const f of w.by_day[day] || []) {
    const key = f.user || "git:" + f.who;
    if (!people.has(key)) people.set(key, { name: f.who, git: f.author && f.author !== f.who ? f.author : "", items: [] });
    people.get(key).items.push(f);
  }
  const blocks = [...people.values()].sort((a, b) => b.items.length - a.items.length).map((p) => {
    const n = (k) => p.items.filter((f) => f.what === k).length;
    const clockIn = p.items.find((f) => f.what === "ponto");
    const sums = [n("commit") && `${n("commit")} commit${n("commit") === 1 ? "" : "s"}`, n("task_done") && `${n("task_done")} feita${n("task_done") === 1 ? "" : "s"}`,
      clockIn && `ponto às ${time(clockIn.when)}`].filter(Boolean).join(" · ");
    return `<section class="wk-person"><header><span class="avatar">${initial(p.name)}</span>
        <div><b>${esc(p.name)}</b>${p.git ? `<small>no Git: ${esc(p.git)}</small>` : ""}</div><span class="wk-sum">${esc(sums)}</span></header>
      ${p.items.map(weekRow).join("")}</section>`;
  }).join("");
  const label = dateOf(day).toLocaleDateString("pt-PT", { weekday: "long", day: "numeric", month: "long" });
  return `
    <div class="wk-head"><span>Semana ${w.week} · ${shortDate(w.from)} – ${shortDate(w.to)}</span>${w.demo ? '<span class="demo-tag">Dados de exemplo</span>' : ""}</div>
    <div class="wk-days">${seg}</div>
    <div class="group-title">${esc(label)}</div>
    ${blocks || '<div class="empty">Nada registado neste dia.</div>'}
    ${pendingBlock(w.pending)}`;
}

async function loadWeek() {
  if (!$("week")) return;
  weekData = await api("/api/week");
  paint($("week"), weekReportHtml(weekData));
  $("week").onclick = (e) => {
    const b = e.target.closest("[data-day]");
    if (!b || b.disabled) return;
    weekDay = Number(b.dataset.day);
    paint($("week"), weekReportHtml(weekData));
  };
}

const pageHead = (title, sub = "") => `<header class="large-title">${sub ? `<small>${esc(sub)}</small>` : ""}<h1>${esc(title)}</h1></header>`;
const widget = (title, href, body) => `<section class="widget"><div class="widget-head"><b>${esc(title)}</b>${href ? `<a href="${href}">Ver tudo ›</a>` : ""}</div>${body}</section>`;

async function loadTodayKey() {
  if (!$("today-key")) return;
  const w = await api("/api/week");
  const items = w.by_day[w.today] || [];
  $("today-key").innerHTML = items.length ? items.slice(0, 6).map(keyRow).join("") : '<p class="muted pad">Ainda nada hoje.</p>';
}

/* ---------- the daily clock-in: a dotted clock as the Home logo, one dot per person at the time they clocked in ---------- */
let pontoBoard = null; // last /api/ponto seen, to tell who is new
const CLOCK_R = 132;   // dial radius in the 360×360 SVG
const polar = (deg, r) => [180 + r * Math.sin((deg * Math.PI) / 180), 180 - r * Math.cos((deg * Math.PI) / 180)];
const clockDeg = (d) => ((d.getHours() % 12) + d.getMinutes() / 60) * 30;

function clockSvg() {
  const dots = Array.from({ length: 60 }, (_, i) => {
    const [x, y] = polar(i * 6, CLOCK_R), hour = i % 5 === 0;
    return `<circle cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="${hour ? 3.4 : 1.5}" class="${hour ? "dial-h" : "dial-m"}"/>`;
  }).join("");
  return `<svg class="clock" viewBox="0 0 360 360" role="img" aria-label="Relógio de ponto">
    <circle cx="180" cy="180" r="${CLOCK_R + 26}" class="dial-rim"/>${dots}
    <g id="clock-punches"></g>
    <line id="h-hour" x1="180" y1="180" x2="180" y2="112" class="hand hour"/>
    <line id="h-min" x1="180" y1="180" x2="180" y2="70" class="hand min"/>
    <line id="h-sec" x1="180" y1="196" x2="180" y2="58" class="hand sec"/>
    <circle cx="180" cy="180" r="6.5" class="hub"/></svg>`;
}

let clockLoop = false;
function startClock() { if (!clockLoop) { clockLoop = true; tickClock(); } }
function tickClock() {
  if (!$("h-hour")) { clockLoop = false; return; }
  const d = new Date(), s = d.getSeconds() + d.getMilliseconds() / 1000, m = d.getMinutes() + s / 60;
  $("h-sec").setAttribute("transform", `rotate(${s * 6} 180 180)`);   // sweeps, like a good watch
  $("h-min").setAttribute("transform", `rotate(${m * 6} 180 180)`);
  $("h-hour").setAttribute("transform", `rotate(${((d.getHours() % 12) + m / 60) * 30} 180 180)`);
  const hm = d.toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" });
  if ($("lock-time").textContent !== hm) {  // text only changes once a minute; the hands move every frame
    $("lock-time").textContent = hm;
    $("lock-date").textContent = d.toLocaleDateString("pt-PT", { weekday: "long", day: "numeric", month: "long" });
  }
  requestAnimationFrame(tickClock);
}

// 3h 25 worked today: the stretches the clock already ran plus the one running now.
const pontoWorked = (p) => {
  const s = (p?.worked_s || 0) + (p?.running && p.since ? Math.max(0, (Date.now() - new Date(p.since)) / 1000) : 0);
  return `${Math.floor(s / 3600)}h ${String(Math.floor(s % 3600 / 60)).padStart(2, "0")}`;
};

function drawPonto(board) {
  const mine = board.people.find((p) => p.user === me.username);
  const done = board.people.filter((p) => p.at);
  if ($("clock-punches")) {
    // each clock-in sits outside the dial at its time; two at the same time stack outwards
    const used = {};
    paint($("clock-punches"), done.map((p) => {
      const deg = clockDeg(new Date(p.at)), slot = Math.round(deg / 6);
      const r = CLOCK_R + 26 + 22 * (used[slot] = (used[slot] ?? -1) + 1);
      const [x, y] = polar(deg, r);
      return `<g class="punch ${p.user === me.username ? "me" : ""}"><title>${esc(p.name)} · ${time(p.at)}</title>
        <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="12"/><text x="${x.toFixed(1)}" y="${(y + 4.5).toFixed(1)}">${letter(p.name)}</text></g>`;
    }).join(""));
  }
  if (!$("ponto-people")) return;
  $("ponto-btn").disabled = false;   // the same button starts the clock, stops it and starts it again
  $("ponto-btn").dataset.stop = mine?.running ? "1" : "";
  $("ponto-btn").innerHTML = mine?.running ? `${icon("pause")}Parar o ponto · ${pontoWorked(mine)} hoje`
    : mine?.at ? `${icon("play")}Retomar o ponto · ${pontoWorked(mine)} hoje` : "Bater o ponto";
  $("ponto-count").textContent = `${done.length} de ${board.people.length}`;
  paint($("ponto-people"), board.people.map((p) => `
    <div class="ponto-person ${p.at ? "done" : ""}"><span class="avatar">${initial(p.name)}</span>
      <b>${esc(p.name)}</b><span>${p.at ? time(p.at) : "por bater"}</span></div>`).join(""));
}

async function loadPonto() {
  const board = await api("/api/ponto");
  // tell everyone, on every page, the moment somebody clocks in (not on the first look)
  if (pontoBoard && pontoBoard.day === board.day) {
    for (const p of board.people) {
      const before = pontoBoard.people.find((o) => o.user === p.user);
      if (p.at && !before?.at && p.user !== me.username) {
        const text = `${p.name} bateu o ponto às ${time(p.at)}`;
        notify(text, "#/home");
        if (window.Notification?.permission === "granted") new Notification("Agente AMG", { body: text, icon: "logo.png" });
      }
    }
  }
  pontoBoard = board;
  drawPonto(board);
}

async function punch() {
  window.Notification?.permission === "default" && Notification.requestPermission().catch(() => {});
  $("ponto-btn").disabled = true;
  try {
    const stop = !!$("ponto-btn").dataset.stop;
    await api(stop ? "/api/ponto/stop" : "/api/ponto", { method: "POST" }); await loadPonto();
    flash(stop ? "Ponto parado: as horas deixaram de contar." : "Ponto a contar. A equipa já sabe.");
  }
  catch (e) { $("ponto-btn").disabled = false; flash(e.message); }
}

async function viewHome() {
  // Entry: the clock as the logo, today's clock-in, three numbers and the companies. The details live in the tabs.
  $("view").innerHTML = `
    <section class="lock">
      <img class="lock-mark" src="assets/amg-wordmark.png" alt="Agente AMG">
      <div class="lock-dial">${clockSvg()}</div>
      <div class="lock-time" id="lock-time"></div>
      <div class="lock-date" id="lock-date"></div>
      <button class="ponto-btn" id="ponto-btn">Bater o ponto</button>
    </section>
    <div class="group-title">Ponto de hoje <span id="ponto-count"></span></div>
    <div class="ponto-people" id="ponto-people"></div>
    <div class="tiles" id="tiles"></div>
    <div class="group-title">Empresas</div>
    <div class="grid" id="home-companies"></div>`;
  $("home-companies").innerHTML = companies.length ? companies.map((c) => `
    <a class="card click big-card" href="#/empresas/${esc(c.id)}">
      <span class="co-logo">${esc(c.short)}</span>
      <div><h3>${esc(c.name)}</h3><p>${esc(c.tagline)}</p></div>
    </a>`).join("") : '<div class="empty">Ainda não há empresas.</div>';
  $("ponto-btn").onclick = punch;
  startClock();
  if (pontoBoard) drawPonto(pontoBoard);
  await Promise.all([loadStats(), loadPonto()]);
}

async function viewWeek() {
  $("view").innerHTML = `${pageHead("Semana", "Quem fez o quê, dia a dia")}<div id="week"></div>`;
  await loadWeek();
}

async function viewApprovals() {
  $("view").innerHTML = `${pageHead("Aprovações", "O que os agentes pedem para fazer")}<div class="group" id="approvals"></div>`;
  await loadApprovals();
}

async function viewSpend() {
  $("view").innerHTML = `${pageHead("Gastos", "Quanto cada um já gastou esta semana")}<div class="grid" id="meters"></div>`;
  await loadMeters();
}

async function viewCompanies(r) {
  if (!companies.length) { $("view").innerHTML = '<div class="empty">Ainda não há empresas.</div>'; return; }
  const company = companies.find((c) => c.id === r.company) || companies[0];
  const section = company.sections.find((s) => s.id === r.section) || company.sections[0];
  const base = r.base || `#/empresas/${esc(company.id)}`; // a company with a page of its own (#/tenfold) keeps its links there
  $("view").innerHTML = `
    ${r.base ? "" : `<div class="chips">${companies.map((c) => `<a class="chip ${c.id === company.id ? "active" : ""}" href="#/empresas/${esc(c.id)}">${esc(c.short)} · ${esc(c.name)}</a>`).join("")}</div>`}
    ${r.base ? "" : '<div id="work"></div>'}
    <div class="split ${r.base ? "flat" : ""}">
      ${r.base ? "" : `<nav class="side">${company.sections.map((s) => `
        <a class="${s.id === section.id ? "active" : ""}" href="${base}/${esc(s.id)}">${icon(s.id)}${esc(s.label)}<span class="n">${s.count}</span></a>`).join("")}</nav>`}
      <section><div class="page-head"><div><h2>${esc(section.label)}</h2><p>${esc(section.description)}</p></div></div><div id="section-body"><p class="muted">A carregar…</p></div></section>
    </div>`;
  // a company with a page of its own (Ten Fold, 30 Oct: «super desorganizado») has its sections as tabs on top already, and
  // the long list of who worked on it stays on the plain company page only
  if (!r.base) api(`/api/work/${company.id}`).then((w) => {
    if (!$("work")) return;
    $("work").innerHTML = `<div class="section-title">Quem trabalhou em ${esc(company.name)}</div><div class="card">
      ${w.people.length
        ? `<div class="chips">${w.people.map((p) => `<span class="chip">${esc(p.name)} · ${p.count}</span>`).join("")}</div>${w.items.map(eventHtml).join("")}`
        : '<p class="muted">Ainda ninguém. Cria uma tarefa para esta empresa ou edita um ficheiro dela e aparece aqui.</p>'}</div>`;
  }).catch(() => {});
  const data = await api(`/api/hub/${company.id}/${section.id}`);
  const body = $("section-body");
  if (!body) return;
  const note = data.missing?.length ? `<p class="muted">Pasta não encontrada neste servidor: ${data.missing.map(esc).join(", ")}</p>` : "";
  const ctx = { company, section, data };
  const render = { cards: renderCards, static: renderCards, files: renderFiles, videos: renderMedia, photos: renderMedia, sites: renderSites }[data.kind];
  body.innerHTML = note + (data.items.length ? "" : '<div class="empty">Ainda não há nada aqui.</div>');
  if (data.items.length) render(body, ctx);
}

/* Sites (kind "sites"): a test of the shop or a proposal for a client, a folder with an index.html in a repo of the
   company. A card with its picture, and a viewer inside the Hub, as on a computer or as on a phone. The page comes
   sandboxed from the Hub (routers/hub.py, site_file), so it runs like the real site but never sees the sign-in. */
function siteUrl({ company, section }, it) {
  return `/api/hub/${company.id}/${section.id}/site/${encodeURIComponent(token)}/${encodeURIComponent(it.sid)}/`;
}

function renderSites(body, ctx) {
  const mb = (n) => (n / 1e6).toFixed(n < 1e7 ? 1 : 0).replace(".", ",") + " MB";
  const when = (s) => new Date(s * 1000).toLocaleString("pt-PT", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  body.insertAdjacentHTML("beforeend", `<div class="sv-grid">${ctx.data.items.map((it, i) => `
    <article class="sv-card">
      <button class="sv-shot" data-site="${i}" aria-label="Ver ${esc(it.name)}">${it.poster ? `<img src="${siteUrl(ctx, it)}${esc(it.poster)}" alt="" loading="lazy" decoding="async">` : icon("sites")}
        <span class="sv-play">${icon("expand")}Ver o site</span></button>
      <div class="sv-info">
        <span class="sv-tag">${esc(it.group || "Site")}</span>
        <h3>${esc(it.title || it.name)}</h3>
        ${it.about ? `<p>${esc(it.about)}</p>` : ""}
        <div class="sv-facts"><span>${it.files} ficheiros · ${mb(it.size)}</span><span>Atualizado a ${esc(when(it.mtime))}</span></div>
        <div class="sv-acts"><button class="primary" data-site="${i}">Ver aqui</button>
          <button class="ghost" data-site="${i}" data-as="phone">Como no telemóvel</button>
          <a class="ghost sv-tab" href="${siteUrl(ctx, it)}" target="_blank" rel="noopener">Abrir num separador</a></div>
      </div>
    </article>`).join("")}</div>`);
  body.querySelectorAll("[data-site]").forEach((b) => {
    b.onclick = () => openSite(ctx, ctx.data.items[+b.dataset.site], b.dataset.as === "phone");
  });
}

function openSite(ctx, it, phone) {
  document.querySelector(".sv-view")?.remove();
  const view = document.createElement("div");
  view.className = "sv-view" + (phone ? " phone" : "");
  view.innerHTML = `<header class="sv-bar"><b>${esc(it.title || it.name)}</b>
      <div class="sv-seg"><button data-mode="pc" class="${phone ? "" : "on"}">PC</button><button data-mode="phone" class="${phone ? "on" : ""}">Telemóvel</button></div>
      <a class="ghost" href="${siteUrl(ctx, it)}" target="_blank" rel="noopener">Abrir num separador</a><button class="ghost" data-close-site>Fechar</button></header>
    <div class="sv-stage"><iframe src="${siteUrl(ctx, it)}" title="${esc(it.title || it.name)}" sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms"></iframe></div>`;
  document.body.append(view);
  const close = () => { view.remove(); removeEventListener("keydown", esc_); };
  const esc_ = (e) => { if (e.key === "Escape") close(); };
  addEventListener("keydown", esc_);
  view.querySelector("[data-close-site]").onclick = close;
  view.querySelector(".sv-seg").onclick = (e) => {
    const b = e.target.closest("[data-mode]");
    if (!b) return;
    if (b.classList.contains("on")) return;
    view.classList.toggle("phone", b.dataset.mode === "phone");
    view.querySelectorAll(".sv-seg button").forEach((x) => x.classList.toggle("on", x === b));
    const frame = view.querySelector("iframe");
    frame.src = frame.src;   // a site picks its phone or computer version when it loads (the phone film is vertical)
  };
}

function mediaUrl({ company, section }, id) {
  return `/api/hub/${company.id}/${section.id}/media?id=${encodeURIComponent(id)}&token=${encodeURIComponent(token)}`;
}

// A video's still frame (a JPEG made once by the server): galleries show these instead of opening every video.
function posterUrl({ company, section }, id) {
  return `/api/hub/${company.id}/${section.id}/poster?id=${encodeURIComponent(id)}&token=${encodeURIComponent(token)}`;
}
function posterImg(ctx, it) {
  return `<img loading="lazy" decoding="async" src="${posterUrl(ctx, it.id)}" alt="" data-video="${esc(mediaUrl(ctx, it.id))}" onerror="posterFailed(this)">`;
}
// No ffmpeg on this server: a browser can still show the first frame; the widget's engine cannot play MP4, so it keeps the dark tile.
window.posterFailed = (img) => {
  if (/QtWebEngine/.test(navigator.userAgent)) return img.remove();
  const v = document.createElement("video");
  v.preload = "metadata"; v.muted = true; v.src = img.dataset.video + "#t=0.1";
  img.replaceWith(v);
};

// Inside the Agente AMG widget videos play in its own player (GPU, H.264): the widget's web engine has no MP4 codec.
let amgNative = null;
if (window.qt?.webChannelTransport && window.QWebChannel) new QWebChannel(qt.webChannelTransport, (ch) => { amgNative = ch.objects.amg || null; });
window.amgLibraryChanged = () => render();   // the widget's player sent something to the Lixo

// Every section can send things to its Lixo and bring them back; only videos and photos can be deleted for good.
function popMenu(btn, entries, pick) {
  closeMenu();
  const menu = document.createElement("div");
  menu.className = "pop-menu";
  menu.innerHTML = entries.map(([act, label, tone = ""]) => `<button class="${tone}" data-act="${act}">${label}</button>`).join("");
  document.body.append(menu);
  const r = btn.getBoundingClientRect();
  menu.style.top = Math.min(r.bottom + 6, innerHeight - menu.offsetHeight - 8) + "px";
  menu.style.left = Math.max(8, Math.min(r.right - menu.offsetWidth, innerWidth - menu.offsetWidth - 8)) + "px";
  menu.onclick = (e) => { const act = e.target.closest("[data-act]")?.dataset.act; if (act) { closeMenu(); pick(act); } };
}

function libraryOps(ctx, reload) {
  const base = `/api/hub/${ctx.company.id}/${ctx.section.id}`;
  const post = async (action, id, extra = {}) => {
    try { await api(`${base}/item/${action}`, { method: "POST", body: { id, ...extra } }); closeModal(); await reload(); return true; }
    catch (err) { const box = $("op-error"); if (box) box.textContent = err.message; else flash(err.message); return false; }
  };
  const done = { trash: "Mandado para o Lixo. Podes restaurá-lo lá.", restore: "Restaurado", purge: "Apagado de vez" };
  return {
    base, post,
    async run(action, it) {
      if (action === "purge") return confirmPurge(`«${esc(it.name)}» vai ser apagado de vez. Isto não se desfaz.`, () => post("purge", it.id).then((ok) => ok && flash(done.purge)));
      if (await post(action, it.id)) flash(done[action]);
    },
    rename(it) {
      openModal(`<h3>Mudar o nome</h3><form id="op-form" class="form"><label class="wide">Novo nome<input id="op-name" value="${esc(it.name)}" required maxlength="120"></label>
        <p class="error wide" id="op-error"></p><div class="wide"><button class="primary">Guardar</button> <button type="button" class="ghost" data-close>Cancelar</button></div></form>`);
      const input = $("op-name"); input.focus(); input.setSelectionRange(0, it.name.lastIndexOf(".") > 0 ? it.name.lastIndexOf(".") : it.name.length);
      $("op-form").onsubmit = async (e) => { e.preventDefault(); if (await post("rename", it.id, { name: input.value })) flash("Nome alterado"); };
    },
    emptyTrash(count) {
      confirmPurge(`${count} ficheiro${count === 1 ? "" : "s"} do lixo ${count === 1 ? "vai" : "vão"} ser apagado${count === 1 ? "" : "s"} de vez. Isto não se desfaz.`, async () => {
        try { const r = await api(`${base}/trash/empty`, { method: "POST" }); closeModal(); await reload(); flash(`Lixo esvaziado (${r.deleted})`); }
        catch (err) { flash(err.message); }
      });
    },
  };
}

function confirmPurge(text, go) {
  openModal(`<h3>Apagar de vez?</h3><p>${text}</p>
    <div class="form"><div class="wide"><button class="primary danger-btn" id="purge-yes">Apagar de vez</button> <button type="button" class="ghost" data-close>Cancelar</button></div></div>`);
  $("purge-yes").onclick = go;
}

// The Lista / Lixo switch above a section's items, and the ⋯ menu of each item.
function manageBar(state, counts) {
  return `<div class="seg" id="lib-view"><button class="${state.view === "list" ? "on" : ""}" data-libview="list">Lista <i>${counts[0]}</i></button>` +
    `<button class="${state.view === "trash" ? "on" : ""}" data-libview="trash">Lixo <i>${counts[1]}</i></button></div>`;
}

function renderCards(body, ctx) {
  const clickable = ctx.data.kind === "cards", manage = !!ctx.data.manage;
  const state = { view: "list" };
  let trash = [];
  const reload = async () => {
    const [d, t] = await Promise.all([api(ops.base), manage ? api(`${ops.base}/trash`) : { items: [] }]);
    ctx.data = d; trash = t.items; draw();
  };
  const ops = libraryOps(ctx, reload);
  const list = () => (state.view === "trash" ? trash : ctx.data.items);
  body.insertAdjacentHTML("beforeend", `${manage ? '<div class="toolbar" id="lib-bar"></div>' : ""}<div class="grid" id="lib-cards"></div>`);
  const draw = () => {
    if (manage) $("lib-bar").innerHTML = manageBar(state, [ctx.data.items.length, trash.length]);
    const items = list();
    $("lib-cards").innerHTML = items.length ? items.map((it, i) => `
    <div class="card lib-card ${clickable && state.view === "list" ? "click" : ""} ${state.view === "trash" ? "in-trash" : ""}" data-i="${i}">
      ${manage ? `<button class="dots" data-menu="${i}" aria-label="Opções de ${esc(it.name)}" title="Opções">⋯</button>` : ""}
      <span class="ico">${icon(ctx.section.id)}</span>
      <h3>${esc(it.name)}</h3><p>${esc(it.description || "")}</p>${it.tag ? `<span class="tag">${esc(it.tag)}</span>` : ""}
    </div>`).join("") : `<div class="empty wide-empty">${state.view === "trash" ? "O lixo está vazio." : "Nada aqui."}</div>`;
  };
  body.onclick = (e) => {
    const t = e.target;
    if (t.closest("[data-libview]")) { state.view = t.closest("[data-libview]").dataset.libview; draw(); return; }
    const dots = t.closest(".dots");
    if (dots) {
      const it = list()[dots.dataset.menu];
      const entries = state.view === "trash" ? [["restore", "↩ Restaurar"]]
        : [...(clickable ? [["open", "👁 Abrir"]] : []), ["trash", "🗑 Mandar para o lixo", "danger"]];
      popMenu(dots, entries, (act) => (act === "open" ? openFile(ctx, it) : ops.run(act, it)));
      return;
    }
    const c = t.closest("[data-i]");
    if (c && clickable && state.view === "list") openFile(ctx, ctx.data.items[c.dataset.i]);
  };
  draw();
  if (manage) api(`${ops.base}/trash`).then((t) => { trash = t.items; draw(); }).catch(() => {});
}

function renderFiles(body, ctx) {
  const manage = !!ctx.data.manage, state = { view: "list" };
  let trash = [];
  const reload = async () => {
    const [d, t] = await Promise.all([api(ops.base), manage ? api(`${ops.base}/trash`) : { items: [] }]);
    ctx.data = d; trash = t.items; draw();
  };
  const ops = libraryOps(ctx, reload);
  const list = () => (state.view === "trash" ? trash : ctx.data.items);
  body.insertAdjacentHTML("beforeend", `<div class="toolbar">${manage ? '<span id="lib-bar"></span>' : ""}<input id="filter" placeholder="🔍 Procurar ficheiro…"></div><div class="rows" id="rows"></div>`);
  const draw = () => {
    if (manage) $("lib-bar").innerHTML = manageBar(state, [ctx.data.items.length, trash.length]);
    const q = $("filter").value.toLowerCase();
    $("rows").innerHTML = list().map((it, i) => [it, i]).filter(([it]) => (it.folder + "/" + it.name).toLowerCase().includes(q)).slice(0, 300)
      .map(([it, i]) => `<div class="row ${state.view === "trash" ? "in-trash" : ""}" data-i="${i}">${icon("docs")}<b>${esc(it.name)}</b><span class="tag">${esc(it.group)}</span><span class="path">${esc(it.folder)}</span><span class="muted">${size(it.size)}</span>${manage ? `<button class="dots row-dots" data-menu="${i}" aria-label="Opções de ${esc(it.name)}" title="Opções">⋯</button>` : ""}</div>`).join("")
      || `<div class="empty">${state.view === "trash" ? "O lixo está vazio." : "Nenhum ficheiro encontrado."}</div>`;
  };
  $("filter").oninput = draw;
  draw();
  body.onclick = (e) => {
    const t = e.target;
    if (t.closest("[data-libview]")) { state.view = t.closest("[data-libview]").dataset.libview; draw(); return; }
    const dots = t.closest(".dots");
    if (dots) {
      const it = list()[dots.dataset.menu];
      const entries = state.view === "trash" ? [["restore", "↩ Restaurar"]]
        : [["open", "👁 Abrir"], ["rename", "✎ Mudar o nome"], ["trash", "🗑 Mandar para o lixo", "danger"]];
      popMenu(dots, entries, (act) => (act === "open" ? openFile(ctx, it) : act === "rename" ? ops.rename(it) : ops.run(act, it)));
      return;
    }
    const r = t.closest("[data-i]");
    if (r && state.view === "list") openFile(ctx, ctx.data.items[r.dataset.i]);
  };
  if (manage) api(`${ops.base}/trash`).then((t) => { trash = t.items; draw(); }).catch(() => {});
}

function flash(text) {
  const el = document.createElement("div");
  el.className = "toast"; el.innerHTML = `<b>${esc(text)}</b>`;
  $("toasts").append(el);
  setTimeout(() => el.classList.add("out"), 3500);
  setTimeout(() => el.remove(), 4100);
}

function closeMenu() { document.querySelector(".pop-menu")?.remove(); }
document.addEventListener("click", (e) => { if (!e.target.closest(".pop-menu, .dots")) closeMenu(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });

// Video player with the whole library beside it, built like a small editor: a big timeline you can drag, jumps of 5 and
// 10 s, frame stepping, an in/out loop, speed, and two ways to enlarge it (maximize inside the page, or real fullscreen).
function openPlayer(ctx, items, current) {
  if (amgNative) {
    const abs = (u) => new URL(u, location.href).href;
    amgNative.playVideos(JSON.stringify({
      index: Math.max(0, items.findIndex((i) => i.id === current.id)),
      api: abs(`/api/hub/${ctx.company.id}/${ctx.section.id}`), token,
      items: items.map((it) => ({ id: it.id, name: it.name, url: abs(mediaUrl(ctx, it.id)), poster: abs(posterUrl(ctx, it.id)),
        meta: `${it.group} · ${size(it.size)}${it.folder ? " · " + it.folder : ""}` })),
    }));
    return;
  }
  let index = Math.max(0, items.findIndex((i) => i.id === current.id)), q = "", auto = true;
  let loopIn = null, loopOut = null, dragging = false;
  const FPS = 30;
  const url = (it) => mediaUrl(ctx, it.id);
  const tc = (s) => (isFinite(s) ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}.${Math.floor((s % 1) * 10)}` : "0:00.0");
  const where = (it) => `${it.group} · ${size(it.size)}${it.folder ? " · " + it.folder : ""}`;
  const box = $("modal-box");
  box.classList.add("player-box");
  openModal(`
    <div class="player" id="player">
      <div class="player-main">
        <div class="stage" id="pv-stage"><video id="pv" playsinline preload="auto"></video></div>
        <div class="timeline">
          <span class="tc" id="pv-cur">0:00.0</span>
          <div class="scrub" id="pv-scrub" title="Arrasta para andar no vídeo">
            <div class="buf" id="pv-buf"></div><div class="played" id="pv-played"></div><div class="loop-range" id="pv-loop"></div><div class="knob" id="pv-knob"></div>
          </div>
          <span class="tc" id="pv-dur">0:00.0</span>
        </div>
        <div class="controls">
          <div class="grp">
            <button id="b-prevv" title="Vídeo anterior (Shift + ←)">⏮</button>
            <button id="b-m10" title="Recuar 10 s (J)">−10 s</button>
            <button id="b-m5" title="Recuar 5 s (←)">−5 s</button>
            <button id="b-play" class="big" title="Reproduzir / pausar (Espaço)">▶</button>
            <button id="b-p5" title="Avançar 5 s (→)">+5 s</button>
            <button id="b-p10" title="Avançar 10 s (L)">+10 s</button>
            <button id="b-nextv" title="Vídeo seguinte (Shift + →)">⏭</button>
          </div>
          <div class="grp">
            <button id="b-fb" title="Uma imagem para trás ( , )">◂ imagem</button>
            <button id="b-ff" title="Uma imagem para a frente ( . )">imagem ▸</button>
            <button id="b-in" title="Marcar entrada (I)">[ Entrada</button>
            <button id="b-out" title="Marcar saída (O)">Saída ]</button>
            <button id="b-clr" title="Limpar trecho (X)">✕</button>
          </div>
          <div class="grp">
            <label class="inline">Velocidade <select id="pv-speed">${[0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 4].map((s) => `<option value="${s}" ${s === 1 ? "selected" : ""}>${s}×</option>`).join("")}</select></label>
            <label class="inline">Volume <input type="range" id="pv-vol" min="0" max="1" step="0.05" value="1"></label>
            <label class="inline"><input type="checkbox" id="pv-auto" checked> Seguinte</label>
          </div>
          <div class="grp end">
            <button id="b-theater" title="Maximizar dentro da página (T)">⤢ Maximizar</button>
            <button id="b-fs" title="Ecrã inteiro (F)">⛶ Ecrã inteiro</button>
            <button class="ghost" data-close>Fechar ✕</button>
          </div>
        </div>
        <div class="player-info"><b id="pv-name"></b><span class="muted small" id="pv-meta"></span><span class="muted small" id="pv-count"></span></div>
        <div class="muted small keys">Espaço ▶/⏸ · ←/→ ±5 s · J/L ±10 s · , . imagem a imagem · I/O trecho · X limpar · T maximizar · F ecrã inteiro · M som · 0–9 salta · Shift+←/→ outro vídeo</div>
      </div>
      <aside class="player-list">
        <div class="player-list-head"><b>Biblioteca</b><span class="muted small">${items.length} vídeos</span></div>
        <input id="pv-q" placeholder="Procurar vídeo…">
        <div id="pv-items"></div>
      </aside>
    </div>`);
  const video = $("pv"), player = $("player");
  const dur = () => (isFinite(video.duration) ? video.duration : 0);
  const clampT = (t) => Math.max(0, Math.min(dur() || t, t));
  const seek = (t) => { video.currentTime = clampT(t); paint(); };
  const skip = (d) => seek(video.currentTime + d);
  const pct = (t) => (dur() ? (100 * t) / dur() : 0);

  const paint = () => {
    const t = video.currentTime;
    $("pv-cur").textContent = tc(t);
    $("pv-dur").textContent = tc(dur());
    $("pv-played").style.width = pct(t) + "%";
    $("pv-knob").style.left = pct(t) + "%";
    const b = video.buffered;
    $("pv-buf").style.width = b.length ? pct(b.end(b.length - 1)) + "%" : "0%";
    const a = loopIn ?? 0, z = loopOut ?? dur();
    const l = $("pv-loop");
    l.style.display = loopIn !== null || loopOut !== null ? "block" : "none";
    l.style.left = pct(a) + "%";
    l.style.width = Math.max(0, pct(z) - pct(a)) + "%";
    $("b-play").textContent = video.paused ? "▶" : "⏸";
  };
  const toggle = () => (video.paused ? video.play().catch(() => {}) : video.pause());

  // timeline: click or drag anywhere on it
  const scrub = $("pv-scrub");
  const at = (e) => { const r = scrub.getBoundingClientRect(); seek(((e.clientX - r.left) / r.width) * dur()); };
  scrub.onpointerdown = (e) => { dragging = true; scrub.setPointerCapture(e.pointerId); at(e); };
  scrub.onpointermove = (e) => { if (dragging) at(e); };
  scrub.onpointerup = scrub.onpointercancel = () => { dragging = false; };

  const drawList = () => {
    const shown = items.map((it, i) => [it, i]).filter(([it]) => it.name.toLowerCase().includes(q));
    $("pv-items").innerHTML = shown.length ? shown.map(([it, i]) => `
      <button class="pl-item ${i === index ? "now" : ""}" data-i="${i}">
        <span class="pl-thumb">${posterImg(ctx, it)}</span>
        <span class="pl-text"><b>${esc(it.name)}</b><small>${esc(it.group)} · ${size(it.size)}</small></span>
        <span class="pl-no">${i === index ? "▶" : i + 1}</span>
      </button>`).join("") : '<div class="muted small" style="padding:12px">Nenhum vídeo com esse nome.</div>';
    $("pv-items").querySelector(".now")?.scrollIntoView({ block: "nearest" });
  };
  const play = (i) => {
    if (i < 0 || i >= items.length) return;
    index = i;
    loopIn = loopOut = null;
    const it = items[i];
    video.src = url(it);
    video.playbackRate = Number($("pv-speed").value);
    video.play().catch(() => {});
    $("pv-name").textContent = it.name;
    $("pv-meta").textContent = where(it);
    $("pv-count").textContent = `${i + 1} / ${items.length}`;
    $("b-prevv").disabled = i === 0;
    $("b-nextv").disabled = i === items.length - 1;
    drawList();
    paint();
  };

  video.onloadedmetadata = () => { $("pv-meta").textContent = `${video.videoWidth}×${video.videoHeight} · ${tc(video.duration)} · ${where(items[index])}`; paint(); };
  video.ontimeupdate = () => {
    if (loopOut !== null && video.currentTime >= loopOut) video.currentTime = loopIn ?? 0;
    paint();
  };
  video.onplay = video.onpause = video.onprogress = video.onseeked = paint;
  video.onended = () => { if (loopIn !== null) { video.currentTime = loopIn; video.play(); } else if (auto && index < items.length - 1) play(index + 1); };
  const ticker = setInterval(() => { if (!document.getElementById("pv")) clearInterval(ticker); else if (!video.paused) paint(); }, 100);

  $("pv-stage").onclick = toggle;
  $("pv-stage").ondblclick = () => $("b-fs").click();
  $("b-play").onclick = toggle;
  $("b-m10").onclick = () => skip(-10); $("b-m5").onclick = () => skip(-5);
  $("b-p5").onclick = () => skip(5); $("b-p10").onclick = () => skip(10);
  $("b-prevv").onclick = () => play(index - 1); $("b-nextv").onclick = () => play(index + 1);
  $("b-fb").onclick = () => { video.pause(); skip(-1 / FPS); };
  $("b-ff").onclick = () => { video.pause(); skip(1 / FPS); };
  $("b-in").onclick = () => { loopIn = video.currentTime; if (loopOut !== null && loopOut <= loopIn) loopOut = null; paint(); };
  $("b-out").onclick = () => { loopOut = video.currentTime; if (loopIn === null) loopIn = 0; paint(); };
  $("b-clr").onclick = () => { loopIn = loopOut = null; paint(); };
  $("pv-speed").onchange = () => { video.playbackRate = Number($("pv-speed").value); };
  $("pv-vol").oninput = () => { video.volume = Number($("pv-vol").value); video.muted = false; };
  $("pv-auto").onchange = (e) => { auto = e.target.checked; };
  $("pv-q").oninput = (e) => { q = e.target.value.trim().toLowerCase(); drawList(); };
  $("pv-items").onclick = (e) => { const b = e.target.closest(".pl-item"); if (b) play(Number(b.dataset.i)); };

  // two ways to make it big: fill the page, or the whole screen
  $("b-theater").onclick = () => {
    box.classList.toggle("theater");
    $("b-theater").textContent = box.classList.contains("theater") ? "⤡ Minimizar" : "⤢ Maximizar";
  };
  $("b-fs").onclick = () => (document.fullscreenElement ? document.exitFullscreen() : player.requestFullscreen?.().catch(() => {}));
  const fsChange = () => { $("b-fs") && ($("b-fs").textContent = document.fullscreenElement ? "⛶ Sair do ecrã inteiro" : "⛶ Ecrã inteiro"); };
  document.addEventListener("fullscreenchange", fsChange);

  box.onkeydown = (e) => {
    if (e.target.matches("input[type=text], input:not([type]), select")) return;
    const k = e.key.toLowerCase();
    const act = {
      " ": toggle, k: toggle, arrowleft: () => (e.shiftKey ? play(index - 1) : skip(-5)), arrowright: () => (e.shiftKey ? play(index + 1) : skip(5)),
      j: () => skip(-10), l: () => skip(10), ",": () => $("b-fb").click(), ".": () => $("b-ff").click(), i: () => $("b-in").click(), o: () => $("b-out").click(),
      x: () => $("b-clr").click(), t: () => $("b-theater").click(), f: () => $("b-fs").click(), m: () => { video.muted = !video.muted; },
      home: () => seek(0), end: () => seek(dur()),
    }[k];
    if (act) { e.preventDefault(); act(); }
    else if (/^[0-9]$/.test(k)) { e.preventDefault(); seek((dur() * Number(k)) / 10); }
  };
  box.tabIndex = -1;
  box.focus();
  play(index);
}

function renderMedia(body, ctx) {
  const isVideo = ctx.data.kind === "videos", manage = !!ctx.data.manage;
  const base = `/api/hub/${ctx.company.id}/${ctx.section.id}`;
  let items = ctx.data.items, trash = [], view = "gallery", group = "", folder = "", q = "", playlist = [];
  body.insertAdjacentHTML("beforeend", `
    <div class="gallery-bar">
      <div class="seg" id="g-view"></div>
      <input id="g-q" placeholder="🔍 Procurar pelo nome…">
    </div>
    <div class="chips" id="groups"></div><div class="chips" id="folders"></div>
    <div class="media-grid" id="media"></div>`);

  const list = () => (view === "trash" ? trash : items);
  const find = (id) => list().find((it) => it.id === id);
  const draw = () => {
    const all = list(), groups = [...new Set(all.map((i) => i.group))], folders = [...new Set(all.map((i) => i.folder).filter(Boolean))].sort();
    $("g-view").innerHTML = `<button class="${view === "gallery" ? "on" : ""}" data-view="gallery">Galeria <i>${items.length}</i></button>` +
      (manage ? `<button class="${view === "trash" ? "on" : ""}" data-view="trash">Lixo <i>${trash.length}</i></button>` : "") +
      (manage && view === "trash" && trash.length ? '<button class="seg-danger" data-empty="1">Esvaziar o lixo</button>' : "");
    $("groups").innerHTML = groups.length > 1 ? ["", ...groups].map((g) => `<span class="chip ${g === group ? "active" : ""}" data-g="${esc(g)}">${esc(g || "Tudo")}</span>`).join("") : "";
    $("folders").innerHTML = folders.length ? '<span class="chip-label">Pastas</span>' + ["", ...folders].map((f) => `<span class="chip ${f === folder ? "active" : ""}" data-f="${esc(f)}">${esc(f || "Todas")}</span>`).join("") : "";
    const shown = all.filter((it) => (!group || it.group === group) && (!folder || it.folder === folder) && it.name.toLowerCase().includes(q)).slice(0, 400);
    playlist = shown;
    $("media").innerHTML = shown.length ? shown.map((it, n) => {
      const url = mediaUrl(ctx, it.id);
      return `<div class="media ${view === "trash" ? "in-trash" : ""}" data-id="${esc(it.id)}" style="--i:${Math.min(n, 14)}">
        <div class="thumb">${isVideo ? `${posterImg(ctx, it)}<span class="play">▶</span>` : `<img loading="lazy" src="${url}" alt="${esc(it.name)}">`}</div>
        ${manage ? `<button class="dots" data-menu="${esc(it.id)}" aria-label="Opções de ${esc(it.name)}" title="Opções">⋯</button>` : ""}
        <div class="cap"><b title="${esc(it.name)}">${esc(it.name)}</b><span class="muted">${it.folder ? "📁 " + esc(it.folder) + " · " : ""}${esc(it.group)} · ${size(it.size)}</span></div></div>`;
    }).join("") : `<div class="empty wide-empty">${view === "trash" ? "O lixo está vazio. O que mandares para aqui pode sempre ser restaurado." : "Nada para mostrar com este filtro."}</div>`;
  };

  const reload = async () => {
    const [d, t] = await Promise.all([api(base), manage ? api(`${base}/trash`) : { items: [] }]);
    ctx.data = d; items = d.items; trash = t.items; draw();
  };
  const post = async (action, id, extra = {}) => {
    try { await api(`${base}/item/${action}`, { method: "POST", body: { id, ...extra } }); closeModal(); await reload(); return true; }
    catch (err) { const box = $("op-error"); if (box) box.textContent = err.message; else flash(err.message); return false; }
  };
  const view_ = (it) => (isVideo && view !== "trash" ? openPlayer(ctx, playlist.length ? playlist : list(), it)
    : openModal(`<div class="modal-head"><b>${esc(it.name)}</b><button class="ghost" data-close>Fechar ✕</button></div>${isVideo
      ? `<video controls autoplay src="${mediaUrl(ctx, it.id)}"></video>` : `<img src="${mediaUrl(ctx, it.id)}" alt="">`}`));

  const ask = {
    rename(it) {
      openModal(`<h3>Mudar o nome</h3><form id="op-form" class="form"><label class="wide">Novo nome<input id="op-name" value="${esc(it.name)}" required maxlength="120"></label>
        <p class="error wide" id="op-error"></p><div class="wide"><button class="primary">Guardar</button> <button type="button" class="ghost" data-close>Cancelar</button></div></form>`);
      const input = $("op-name"); input.focus(); input.setSelectionRange(0, it.name.lastIndexOf(".") > 0 ? it.name.lastIndexOf(".") : it.name.length);
      $("op-form").onsubmit = async (e) => { e.preventDefault(); if (await post("rename", it.id, { name: input.value })) flash("Nome alterado"); };
    },
    move(it) {
      const folders = [...new Set(items.map((i) => i.folder).filter(Boolean))].sort();
      openModal(`<h3>Mover para uma pasta</h3><form id="op-form" class="form">
        <label class="wide">Pasta existente<select id="op-folder"><option value="">(pasta principal)</option>${folders.map((f) => `<option ${f === it.folder ? "selected" : ""}>${esc(f)}</option>`).join("")}</select></label>
        <label class="wide">…ou cria uma nova<input id="op-new" placeholder="ex: Campanha Natal/Reels" maxlength="120"></label>
        <p class="error wide" id="op-error"></p><div class="wide"><button class="primary">Mover</button> <button type="button" class="ghost" data-close>Cancelar</button></div></form>`);
      $("op-form").onsubmit = async (e) => { e.preventDefault(); if (await post("move", it.id, { folder: $("op-new").value.trim() || $("op-folder").value })) flash("Movido"); };
    },
  };

  const openMenu = (btn, it) => {
    closeMenu();
    const entries = view === "trash"
      ? [["restore", "↩ Restaurar"], ["view", "👁 Ver em grande"], ["purge", "✖ Apagar de vez", "danger"]]
      : [["view", "👁 Ver em grande"], ["rename", "✎ Mudar o nome"], ["move", "📁 Mover / organizar"], ["trash", "🗑 Mandar para o lixo", "danger"]];
    const menu = document.createElement("div");
    menu.className = "pop-menu";
    menu.innerHTML = entries.map(([act, label, tone = ""]) => `<button class="${tone}" data-act="${act}">${label}</button>`).join("");
    document.body.append(menu);
    const r = btn.getBoundingClientRect();
    menu.style.top = Math.min(r.bottom + 6, innerHeight - menu.offsetHeight - 8) + "px";
    menu.style.left = Math.max(8, Math.min(r.right - menu.offsetWidth, innerWidth - menu.offsetWidth - 8)) + "px";
    menu.onclick = async (e) => {
      const act = e.target.closest("[data-act]")?.dataset.act;
      if (!act) return;
      closeMenu();
      if (act === "view") view_(it);
      else if (ask[act]) ask[act](it);
      else if (act === "purge") confirmPurge(`«${esc(it.name)}» vai ser apagado de vez. Isto não se desfaz.`, async () => { if (await post("purge", it.id)) flash("Apagado de vez"); });
      else {
        const card = body.querySelector(`.media[data-id="${CSS.escape(it.id)}"]`);
        card?.classList.add("leaving");
        await new Promise((ok) => setTimeout(ok, 220));
        if (await post(act, it.id)) flash(act === "trash" ? "Mandado para o Lixo. Podes restaurá-lo lá." : "Restaurado");
        else card?.classList.remove("leaving");
      }
    };
  };

  body.onclick = (e) => {
    const t = e.target;
    if (t.dataset.view) { view = t.dataset.view; group = folder = ""; draw(); return; }
    if (t.dataset.empty) { libraryOps(ctx, reload).emptyTrash(trash.length); return; }
    if (t.dataset.g !== undefined) { group = t.dataset.g; draw(); return; }
    if (t.dataset.f !== undefined) { folder = t.dataset.f; draw(); return; }
    const dots = t.closest(".dots");
    if (dots) { openMenu(dots, find(dots.dataset.menu)); return; }
    const card = t.closest(".media");
    if (card && find(card.dataset.id)) view_(find(card.dataset.id));
  };
  $("g-q").oninput = (e) => { q = e.target.value.trim().toLowerCase(); draw(); };
  draw();
  if (manage) api(`${base}/trash`).then((t) => { trash = t.items; draw(); }).catch(() => {});
}

async function openFile(ctx, item) {
  const { company, section } = ctx;
  const f = await api(`/api/hub/${company.id}/${section.id}/file?id=${encodeURIComponent(item.id)}`);
  openModal(`
    <div class="modal-head"><b>${esc(f.name)}</b><span><span id="save-msg" class="muted"></span>
      ${f.editable ? '<button class="primary" id="save-file">Guardar</button>' : '<span class="tag">só leitura</span>'}
      <button class="ghost" data-close>Fechar ✕</button></span></div>
    <textarea class="editor" id="editor" ${f.editable ? "" : "readonly"} spellcheck="false">${esc(f.content)}</textarea>`);
  if (f.editable) $("save-file").onclick = async () => {
    try {
      await api(`/api/hub/${company.id}/${section.id}/file?id=${encodeURIComponent(item.id)}`, { method: "PUT", body: { content: $("editor").value } });
      $("save-msg").textContent = "Guardado ✓ ";
    } catch (e) { $("save-msg").textContent = e.message; }
  };
}

async function viewTasks() {
  const users = await api("/api/users");
  $("view").innerHTML = `
    ${pageHead("Tarefas", "O que cada agente está a fazer")}
    <div class="section-title">Nova tarefa</div>
    <form id="task-form" class="card form">
      <input id="t-title" placeholder="Título" required>
      <input id="t-goal" placeholder="Objetivo">
      <select id="t-project"><option value="">Sem empresa</option>${companies.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("")}</select>
      <select id="t-assignee">${users.filter((u) => me.lead || u.username === me.username).map((u) => `<option value="${esc(u.username)}">${esc(u.display_name)}</option>`).join("")}</select>
      <textarea class="wide" id="t-description" placeholder="Descrição"></textarea>
      <textarea class="wide" id="t-requirements" placeholder="Requisitos, um por linha"></textarea>
      <button class="primary wide">Criar tarefa</button>
    </form>
    <div class="section-title">Todas</div>
    <div class="table-wrap card"><table id="tasks"></table></div>
    <div id="task-detail" class="card" hidden></div>`;
  $("task-form").onsubmit = async (e) => {
    e.preventDefault();
    await api("/api/tasks", { method: "POST", body: {
      title: $("t-title").value, goal: $("t-goal").value, project: $("t-project").value,
      description: $("t-description").value, assignee: $("t-assignee").value,
      requirements: $("t-requirements").value.split("\n").map((s) => s.trim()).filter(Boolean),
    } });
    e.target.reset();
  };
  $("tasks").onclick = async (e) => {
    const act = e.target.dataset.act;
    if (act) { await api(`/api/tasks/${e.target.dataset.id}/control`, { method: "POST", body: { action: act } }); return; }
    const row = e.target.closest("tr[data-id]");
    if (row) showTask(Number(row.dataset.id));
  };
  await Promise.all([loadApprovals(), loadTasks()]);
}

async function showTask(id) {
  openTask = id;
  const t = await api(`/api/tasks/${id}`);
  const box = $("task-detail");
  if (!box) return;
  box.hidden = false;
  box.innerHTML = `
    <b>TASK-${t.id}: ${esc(t.title)}</b> <span class="tag">${esc(t.status)}</span>
    <button class="ghost" id="close-task">Fechar</button>
    ${t.goal ? `<pre><b>Objetivo:</b> ${esc(t.goal)}</pre>` : ""}
    ${t.description ? `<pre>${esc(t.description)}</pre>` : ""}
    ${t.requirements.length ? `<pre><b>Requisitos:</b>\n${t.requirements.map((r) => "• " + esc(r)).join("\n")}</pre>` : ""}
    ${t.result ? `<pre><b>Resultado:</b> ${esc(t.result)}</pre>` : ""}
    <div class="timeline">${t.events.map((ev) => `<div class="event"><div><span class="muted">${esc(ev.kind)}</span> ${esc(ev.message)}</div><span class="when">${time(ev.created_at)}</span></div>`).join("")}</div>`;
  $("close-task").onclick = () => { openTask = null; box.hidden = true; };
}

async function viewTeam() {
  $("view").innerHTML = `
    <div class="page-head">${pageHead("Agentes", "Quem está ligado e o que está a fazer")}
      <button id="agent-token">${icon("key")}O meu token de agente</button></div>
    <p id="token-box" class="card" hidden></p>
    <form id="higgs-form" class="card" style="margin-top:16px">
      <b>O meu Higgsfield</b> <span class="muted">· quanto dos créditos já gastei (o Higgsfield não deixa ler isto sozinho)</span>
      <div class="range-row" style="margin-top:12px">
        <input id="higgs-range" type="range" min="0" max="100" value="0"><b id="higgs-val">0%</b>
        <button class="primary">Guardar</button>
      </div>
    </form>
    <div class="section-title">Agentes</div>
    <div class="grid" id="team"></div>
    ${me.lead ? `
    <div class="section-title">Criar utilizador</div>
    <form id="user-form" class="card form">
      <input id="u-name" placeholder="Nome (ex: David)" required>
      <input id="u-username" placeholder="Utilizador (ex: david)" required pattern="[a-zA-Z0-9_]{2,30}">
      <input id="u-password" type="password" placeholder="Palavra-passe (mín. 8)" minlength="8" required>
      <select id="u-role"><option value="member">Membro</option><option value="owner">Owner</option></select>
      <button class="primary">Criar</button>
      <p id="user-msg" class="wide muted"></p>
    </form>` : ""}
    <div class="section-title">Uso do Claude</div>
    <div class="table-wrap card"><table id="usage"></table></div>
    <p class="muted">Tokens e custo são estimativas do Claude Agent SDK, não faturação.</p>`;
  $("agent-token").onclick = async () => {
    const { agent_token } = await api(`/api/users/${me.username}/agent-token`, { method: "POST" });
    $("token-box").hidden = false;
    $("token-box").innerHTML = `Token do agente de <b>${esc(me.username)}</b> (aparece só uma vez e substitui o anterior). Põe-no no <code>.env</code> do agente como TEAM_AGENT_TOKEN:<br><code>${esc(agent_token)}</code>`;
  };
  if ($("user-form")) $("user-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const u = await api("/api/users", { method: "POST", body: {
        display_name: $("u-name").value, username: $("u-username").value, password: $("u-password").value, role: $("u-role").value } });
      $("user-msg").className = "wide ok";
      $("user-msg").textContent = `${u.display_name} criado. Já pode entrar com o utilizador "${u.username}".`;
      e.target.reset();
      loadTeam();
    } catch (err) { $("user-msg").className = "wide error"; $("user-msg").textContent = err.message; }
  };
  const mine = (await api("/api/team")).find((m) => m.user === me.username);
  $("higgs-range").value = mine?.higgsfield_pct ?? 0;
  $("higgs-val").textContent = $("higgs-range").value + "%";
  $("higgs-range").oninput = () => { $("higgs-val").textContent = $("higgs-range").value + "%"; };
  $("higgs-form").onsubmit = async (e) => {
    e.preventDefault();
    await api("/api/meters/higgsfield", { method: "PUT", body: { pct: Number($("higgs-range").value) } });
    loadMeters();
  };
  await Promise.all([loadMeters(), loadTeam(), loadUsage()]);
}

async function viewHistory() {
  $("view").innerHTML = `
    <div class="page-head"><div><h2>Histórico</h2><p>O que cada um fez, mesmo sem escrever nada.</p></div></div>
    <div id="week"></div>
    <div class="chips" id="who-chips"></div><div class="timeline" id="timeline"></div>`;
  $("who-chips").onclick = (e) => { if (e.target.dataset.u !== undefined) { historyFilter = e.target.dataset.u; loadTimeline(); } };
  await Promise.all([loadWeek(), loadTimeline()]);
}

/* ---------- live updates ---------- */
const loaders = {
  presence: [loadTeam, loadAgents, loadStats, loadMeters], task: [loadTasks, loadToday, loadAgents, loadStats, checkNews, loadWeek], approval: [loadApprovals, loadStats, checkNews],
  activity: [loadRecent, loadTimeline, loadWeek], usage: [loadUsage, loadMeters], ponto: [loadPonto, loadWeek],
};
const pending = new Set();
function refresh(type) {
  // Heartbeats arrive every few seconds; coalesce bursts into one fetch per kind.
  if (pending.has(type)) return;
  pending.add(type);
  setTimeout(() => { pending.delete(type); readCache.clear(); [...(loaders[type] || []), ...(HUB_LOADERS[type] || [])].forEach((fn) => fn().catch(() => {})); }, 300);
}

// An iPhone freezes the app in the background and its socket can come back "open" but dead, so nothing new arrives.
// Coming back after more than a few seconds away (or the page restored from memory) always opens a fresh socket.
let liveSocket = null, hiddenAt = 0;
function connect() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws?token=${token}`);
  liveSocket = ws;
  const ping = () => { if (ws.readyState === 1) ws.send("ping"); };
  let timer = null;
  ws.onopen = () => { $("live").textContent = "● ao vivo"; $("live").classList.add("live"); timer = setInterval(ping, 10000); };
  ws.onmessage = (e) => refresh(JSON.parse(e.data).type);
  ws.onclose = () => {
    clearInterval(timer);
    if (liveSocket !== ws) return;   // replaced on purpose: the new one is already connecting
    $("live").textContent = "a reconectar"; $("live").classList.remove("live");
    if (token) setTimeout(connect, 3000);
  };
}
function wakeUp() {
  if (window.hubCheckVersion) hubCheckVersion(); // first: a new version reloads the page, whatever state the socket is in
  if (!token || !liveSocket) return;
  const old = liveSocket;
  if (old.readyState !== 1 || Date.now() - hiddenAt > 5000) { liveSocket = null; try { old.close(); } catch { /* already gone */ } connect(); }
  Object.keys(loaders).forEach(refresh);
  refresh("tick");
  if (window.hubNews) hubNews().catch(() => {});
}
document.addEventListener("visibilitychange", () => { if (document.hidden) hiddenAt = Date.now(); else wakeUp(); });
window.addEventListener("pageshow", (e) => { if (e.persisted) { hiddenAt = 0; wakeUp(); } });
window.addEventListener("online", wakeUp);

// A git pull restarts the Hub and the page reloads itself: if it lands while the Hub is still starting, try again for a
// while instead of leaving the person on the password page (8 out). A token the Hub refuses: this PC signs in by itself.
let startTries = 0;
async function start() {
  try { me = await api("/api/me"); } catch (e) {
    if (e.message === "unauthorized") return autoLogin();
    if (++startTries < 60) setTimeout(start, 2000);
    return;
  }
  startTries = 0;
  $("login").hidden = true;
  $("app").hidden = false;
  $("whoami").textContent = me.team_mode ? me.display_name : `${me.display_name} · ${me.role}`;
  $("maximize").innerHTML = icon("expand");
  const query = new URLSearchParams(location.search);
  if (query.get("mini") === "1" && query.get("cb") === "1" && query.get("cbdock") === "1" && route().tab === "cerebro") {
    render(); // compact native overlay: no whole-workspace polling or socket
    return;
  }
  companies = await api("/api/hub/companies").catch(() => []);
  $("bell").onclick = openInbox;
  hubStart(); // sidebar tools, notifications, the command palette and the Team AI
  const every = (ms, fn) => setInterval(() => { if (!document.hidden) fn(); }, ms);
  every(30000, () => drawHud()); // keeps the clock honest
  await loadStats().catch(() => {}); // names first, so every view shows Kovel/Marco/David
  render();
  checkNews().catch(() => {});
  loadPonto().catch(() => {}); // so a clock-in is announced on whatever page is open
  every(8000, () => { loadWorktree().catch(() => {}); loadWeek().catch(() => {}); loadTodayKey().catch(() => {}); }); // uncommitted work shows up within seconds
  every(30000, () => loadCommits().catch(() => {})); // new commits from teammates show up by themselves
  every(15000, () => { refresh("tick"); loadTeam().catch(() => {}); loadAgents().catch(() => {}); loadStats().catch(() => {}); checkNews().catch(() => {}); loadRecent().catch(() => {}); loadToday().catch(() => {}); loadApprovals().catch(() => {}); loadPonto().catch(() => {}); }); // catches OFFLINE and new activity even if the socket dropped
  connect();
}

async function autoLogin() {
  const res = await fetch("/api/auth/auto", { method: "POST" }).catch(() => null);
  if (res?.ok) { token = (await res.json()).token; sessionStorage.setItem("token", token); return start(); }
  if (!res && swApp() && !startTries++) return start();   // PC off: the phone opens on what sw.js kept (a sign-in comes when it is back)
  if ((!res || res.status >= 500) && ++startTries < 60) { setTimeout(autoLogin, 2000); return; }  // the Hub is restarting
  const ip = res ? (await res.json().catch(() => ({}))).detail?.ip : "";
  logout();
  if (ip) $("login-error").textContent = `Este computador (${ip}) ainda não está associado a ninguém. Entra como admin ou adiciona-o em IP_USERS.`;
}

// On the phone sw.js always runs, not only for the notifications: it is what keeps the app open with the PC off. Once per version
// it also fetches every page's files, so a page never opened before still opens without the PC (its data only once it was seen).
if (document.documentElement.classList.contains("is-phone") && "serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
  setTimeout(() => {
    if (offlineSince !== null || !navigator.serviceWorker.controller) return;
    try { if (localStorage.getItem("amg-warm") === HUB_VERSION) return; localStorage.setItem("amg-warm", HUB_VERSION); } catch { return; }
    for (const file of new Set(LAZY_FILES)) fetch(`${file}?v=${HUB_VERSION}`).catch(() => {});
  }, 8000);
}
drawOffline();
token ? start() : autoLogin();
