// Team AI Hub: what is on every page. The sidebar's tools, notifications, the command palette (Ctrl+K) and the Team AI.

/* ---------- notifications: kept by the server, per person; the counter survives a reload ---------- */
window.hubBell = true;
let lastNotification = null; // newest id already seen in this window: only later ones raise a banner
// The widget's own window (QtWebEngine) and its mini window: the widget already draws its cards on the screen, so the page
// stays quiet there instead of showing the same thing twice.
const inWidget = /QtWebEngine/.test(navigator.userAgent) || document.documentElement.classList.contains("is-mini");
// One look at a time: the live event, waking the phone and opening the bell all ask for news, and two looks running together
// both saw the same new ids and showed each banner twice. A look asked while one runs waits for it and then runs once more.
let newsRun = null, newsAgain = false;
function hubNews() {
  if (newsRun) { newsAgain = true; return newsRun; }
  newsRun = lookNews().finally(() => { newsRun = null; if (newsAgain) { newsAgain = false; hubNews().catch(() => {}); } });
  return newsRun;
}
async function lookNews() {
  const inbox = await request("/api/notifications?limit=100");
  $("bell-n").textContent = inbox.unread;
  $("bell-n").hidden = !inbox.unread;
  const newest = Math.max(lastNotification || 0, ...inbox.items.map((x) => x.id));
  if (lastNotification !== null) {
    const fresh = inbox.items.filter((x) => x.id > lastNotification && !x.read).reverse();
    // a task sent to me and a message have their own card (taskNews, msgNews), which says more than a banner
    const pops = !document.documentElement.classList.contains("is-mini") && $("modal").hidden;
    const show = fresh.filter((n) => !(pops && ((n.kind === "task_new" && n.directed) || n.kind === "message")));
    if (!inWidget && show.length) hubBanners(show);
    if (!onPhone() && !inWidget && document.hidden && fresh.length && window.Notification?.permission === "granted") {
      const n = fresh.at(-1);   // the PC's browser in the background: one system notification, the newest, replacing the last
      new Notification(fresh.length > 1 ? t("{n} notificações novas", { n: fresh.length }) : n.title, { body: fresh.length > 1 ? n.title : n.body || "", icon: "assets/icon-192.png", tag: "amg-news" });
    }
  }
  lastNotification = newest;
  if (!$("notif-panel").hidden) drawNotifications(inbox);
  taskNews(inbox);
  kitNudge().catch(() => {});
  msgNews(inbox);
  return inbox;
}
/* A task somebody sent me: the Tarefas of the sidebar (and of the phone's tabs) says how many are new, lit, and the
   first time the Hub is open after one arrives a card says so on any page, with one touch to open it or to send it to
   the office (Marco, 9 out: «mal abro o Hub tem que me aparecer "Tarefa para ti, Marco"»). It stays on the sidebar until
   the task is opened; «Mais tarde» only puts the card away for this window. Since 13 Nov it is also the Início's only
   notice (Marco: in the top right corner, with who sent it and an X, never a block in the middle of the page). */
const taskPopSeen = new Set((() => { try { return JSON.parse(sessionStorage.getItem("tpop.seen") || "[]"); } catch { return []; } })());
const taskIdOf = (n) => Number(String(n.href || "").split("/").pop()) || 0;
function taskNews(inbox) {
  const fresh = inbox.items.filter((n) => n.kind === "task_new" && !n.read && n.directed && taskIdOf(n));
  if (window.setBadge) setBadge("tarefas", fresh.length, fresh.length > 0, fresh.length ? t(fresh.length === 1 ? "1 tarefa nova para ti" : "{n} tarefas novas para ti", { n: fresh.length }) : "");
  const show = fresh.filter((n) => !taskPopSeen.has(n.id));
  if (!show.length) { closeTaskPop(); return; }
  if (document.documentElement.classList.contains("is-mini") || !$("modal").hidden) return;
  drawTaskPop(show);
}
function closeTaskPop() { const el = $("tpop"); if (el) el.remove(); }

/* A message somebody wrote me (Mensagens, mensagens.js): the number on the sidebar's Mensagens, and a card on any page with
   who wrote, what, and a box to answer there without leaving the page (Marco, 21 out: «quando quiser passar contas,
   comandos e tal, o pop-up ali pode abrir»). Not while that conversation is open: the page itself reads it. */
const msgPopSeen = new Set((() => { try { return JSON.parse(sessionStorage.getItem("mpop.seen") || "[]"); } catch { return []; } })());
function msgNews(inbox) {
  const fresh = inbox.items.filter((n) => n.kind === "message" && !n.read);
  if (window.setBadge) setBadge("mensagens", fresh.length, fresh.length > 0, fresh.length ? t(fresh.length === 1 ? "1 mensagem por ler" : "{n} mensagens por ler", { n: fresh.length }) : "");
  const open = location.hash.startsWith("#/mensagens/") ? location.hash : "";
  const show = fresh.filter((n) => !msgPopSeen.has(n.id) && n.href !== open);
  if (!show.length) { if (!fresh.some((n) => !msgPopSeen.has(n.id))) closeMsgPop(); return; }
  if (document.documentElement.classList.contains("is-mini") || !$("modal").hidden) return;
  if ($("mpop") && $("mpop").dataset.top === String(show[0].id) && $("mpop").contains(document.activeElement)) return;   // answering: leave it be
  drawMsgPop(show);
}
function closeMsgPop() { const el = $("mpop"); if (el) el.remove(); }
function seenMsgs(list) {
  list.forEach((x) => msgPopSeen.add(x.id));
  try { sessionStorage.setItem("mpop.seen", JSON.stringify([...msgPopSeen])); } catch { /* private window */ }
}
function drawMsgPop(show) {
  const n = show[0], same = show.filter((x) => x.href === n.href), peer = (n.href.split("/")[2] || "team");
  const who = n.title.replace(/^Mensagem de /, "").replace(/ na Equipa$/, "");
  let el = $("mpop");
  if (!el) { el = Object.assign(document.createElement("div"), { id: "mpop", className: "tpop mpop" }); el.setAttribute("role", "dialog"); document.body.append(el); }
  el.dataset.top = n.id;
  el.classList.toggle("low", !!$("tpop"));
  el.innerHTML = `<i class="tpop-light" aria-hidden="true"></i>
    <header><i class="tpop-dot mpop-dot"></i><b>${esc(peer === "team" ? t("Mensagem para a equipa") : t("Mensagem para ti"))}</b>${same.length > 1 ? `<em>${esc(t("+{n} novas", { n: same.length - 1 }))}</em>` : ""}
      <button type="button" class="tpop-x" data-mpop-later aria-label="${esc(t("Fechar"))}">${icon("x")}</button></header>
    <div class="tpop-from">${ui.avatar(who || "?", "sm")}<span><b>${esc(who)}</b> · ${esc(fmt.ago(n.created_at))}</span></div>
    <p class="mpop-text">${esc(n.body || n.title)}</p>
    <form class="mpop-reply" data-mpop-form><input class="inp" name="reply" placeholder="${esc(peer === "team" ? t("Responder à equipa…") : t("Responder a {p}…", { p: who }))}" autocomplete="off">
      <button class="btn primary">${esc(t("Enviar"))}</button></form>
    <div class="tpop-acts"><button type="button" class="btn" data-mpop-open>${icon("chat")}${esc(t("Abrir a conversa"))}</button>
      <button type="button" class="btn quiet" data-mpop-later>${esc(t("Mais tarde"))}</button></div>`;
  el.onclick = (e) => {
    if (e.target.closest("[data-mpop-later]")) { seenMsgs(show); closeMsgPop(); }
    else if (e.target.closest("[data-mpop-open]")) { seenMsgs(show); closeMsgPop(); location.hash = n.href; }
  };
  el.querySelector("[data-mpop-form]").onsubmit = async (e) => {
    e.preventDefault();
    const input = e.target.reply, text = input.value.trim();
    if (!text) return input.focus();
    input.disabled = true;
    try {
      await api(`/api/messages/${encodeURIComponent(peer)}`, { method: "POST", body: ({ body: text }) });
      await api("/api/notifications/read", { method: "POST", body: ({ ids: same.map((x) => x.id) }) });
      seenMsgs(show); closeMsgPop();
      flash(t("Resposta enviada"));
      hubNews().catch(() => {});
    } catch (err) { flash(err.message); input.disabled = false; }
  };
}
function drawTaskPop(show) {
  const n = show[0], { who, title } = notifParts(n), id = taskIdOf(n), first = (me.display_name || "").split(" ")[0];
  let el = $("tpop");
  if (!el) { el = Object.assign(document.createElement("div"), { id: "tpop", className: "tpop" }); el.setAttribute("role", "status"); el.setAttribute("aria-live", "polite"); document.body.append(el); }
  el.innerHTML = `<i class="tpop-light" aria-hidden="true"></i>
    <header><i class="tpop-dot"></i><b>${esc(t("Tarefa para ti, {n}", { n: first }))}</b>${show.length > 1 ? `<em>${esc(t("+{n} novas", { n: show.length - 1 }))}</em>` : ""}
      <button type="button" class="tpop-x" data-tpop-later aria-label="${esc(t("Fechar"))}">${icon("x")}</button></header>
    <div class="tpop-from">${ui.avatar(who || "?", "sm")}<span><b>${esc(who || t("Alguém"))}</b> ${esc(t("mandou-te uma tarefa"))} · ${esc(fmt.ago(n.created_at))}</span></div>
    <h3>${esc(title || n.title)}</h3>
    <div class="tpop-acts"><button type="button" class="btn primary" data-tpop-open="${id}">${esc(t("Abrir"))}${icon("chevron")}</button>
      <button type="button" class="btn" data-tpop-office="${id}" data-n="${n.id}">${icon("bot")}${esc(t("Mandar para o escritório"))}</button>
      <button type="button" class="btn quiet" data-tpop-later>${esc(t("Mais tarde"))}</button></div>`;
  el.onclick = async (e) => {
    const later = e.target.closest("[data-tpop-later]"), open = e.target.closest("[data-tpop-open]"), office = e.target.closest("[data-tpop-office]");
    if (later || open) {
      show.forEach((x) => taskPopSeen.add(x.id));
      try { sessionStorage.setItem("tpop.seen", JSON.stringify([...taskPopSeen])); } catch { /* private window: the card may come back on reload */ }
      closeTaskPop();
      if (open) openTaskModal(Number(open.dataset.tpopOpen));
    } else if (office) {
      office.disabled = true;
      try {
        const given = await api(`/api/tasks/${office.dataset.tpopOffice}/assign-ai`, { method: "POST", body: { crew: "" } });
        await api("/api/notifications/read", { method: "POST", body: { ids: [Number(office.dataset.n)] } });
        flash(t("Mandada para o escritório: {n} · {s}.", { n: given.crew_name, s: t(given.crew_what) }));
        closeTaskPop(); hubNews().catch(() => {});
      } catch (err) { flash(err.message); office.disabled = false; }
    }
  };
}
/* The same Claude on the three PCs (Marco, 21 Oct: «os plugins têm que ser iguais... o widget tem que conectar tudo»).
   The kit (kit.js, claude_kit.py) stays off until the PC's own person turns it on, so on a PC where it is off a card asks
   that person, on any page: who has the plugins this PC lacks, and one touch turns the kit on here. «Agora não» puts it
   away for three days. Asked at most every 30 min, never on the phone or in the mini window, never over the task card. */
let kitAsked = 0;
async function kitNudge() {
  const root = document.documentElement;
  if (Date.now() - kitAsked < 30 * 60e3 || root.classList.contains("is-phone") || root.classList.contains("is-mini")) return;
  kitAsked = Date.now();
  try { if (Date.now() < Number(localStorage.getItem("kpop.later") || 0)) return; } catch { /* private window: ask */ }
  const k = await request("/api/kit"), h = k.here;
  if (!h || h.on || !h.can || !h.claude) return;
  const mine = new Set(h.plugins), missing = {};
  for (const p of k.peers) for (const key of p.plugins || []) if (!mine.has(key) && !k.fora[key]) (missing[key] ||= []).push(p.who);
  const keys = Object.keys(missing).sort();
  if (keys.length && !$("tpop") && !$("kpop") && $("modal").hidden) drawKitPop(keys, missing);
}
function drawKitPop(keys, missing) {
  const who = [...new Set(keys.flatMap((key) => missing[key]))];
  const firsts = who.map((u) => String(nameOf(u) || u).split(" ")[0]);
  const names = firsts.length > 1 ? `${firsts.slice(0, -1).join(", ")} ${t("e")} ${firsts.at(-1)}` : firsts[0];
  const plain = keys.map((key) => key.split("@")[0]);
  const el = Object.assign(document.createElement("div"), { id: "kpop", className: "tpop" });
  el.setAttribute("role", "dialog");
  el.innerHTML = `<i class="tpop-light" aria-hidden="true"></i>
    <header><i class="tpop-dot"></i><b>${esc(t("O mesmo Claude nos 3 PCs"))}</b>
      <button type="button" class="tpop-x" data-kpop-later aria-label="${esc(t("Fechar"))}">${icon("x")}</button></header>
    <div class="tpop-from">${who.map((u) => ui.avatar(nameOf(u) || u, "sm")).join("")}<span>${esc(t("Liga o kit e este PC fica com os plugins dos outros, e eles com os teus."))}</span></div>
    <h3>${esc(t(who.length > 1 ? "{w} têm {n} plugins que este PC não tem" : "{w} tem {n} plugins que este PC não tem", { w: names, n: keys.length }))}</h3>
    <p class="kpop-list">${esc(plain.slice(0, 8).join(" · "))}${plain.length > 8 ? ` <em>+${plain.length - 8}</em>` : ""}</p>
    <div class="tpop-acts"><button type="button" class="btn primary" data-kpop-on>${icon("bolt")}${esc(t("Ligar o kit neste PC"))}</button>
      <button type="button" class="btn" data-kpop-see>${esc(t("Ver o kit"))}</button>
      <button type="button" class="btn quiet" data-kpop-later>${esc(t("Agora não"))}</button></div>`;
  el.onclick = async (e) => {
    if (e.target.closest("[data-kpop-later]")) {
      try { localStorage.setItem("kpop.later", String(Date.now() + 3 * 864e5)); } catch { /* private window: it asks again next time */ }
      el.remove();
    } else if (e.target.closest("[data-kpop-see]")) {
      el.remove(); location.hash = "#/kit";
    } else if (e.target.closest("[data-kpop-on]")) {
      const btn = e.target.closest("[data-kpop-on]");
      btn.disabled = true;
      try {
        await api("/api/kit", { method: "POST", body: { on: true } });
        flash(t("Kit ligado: os plugins que faltam instalam-se nos próximos minutos."));
        el.remove();
      } catch (err) { flash(err.message); btn.disabled = false; }
    }
  };
  document.body.append(el);
}
/* The list of notifications, the same on the computer's bell and on the phone's Avisos: by day, each with what kind of thing
   it is written out, unread ones lit. «Escolher» turns on ticks to pick which ones to delete; the × deletes one at once. */
const NOTIF_KIND = {
  task_new: ["tasks", "Tarefa nova"], task: ["tasks", "Tarefa"], task_completed: ["check", "Tarefa concluída"],
  approval_required: ["alert", "Pede aprovação"], approval_decided: ["check", "Aprovação decidida"],
  agent_failed: ["alert", "Agente falhou"], agent_waiting: ["clock", "Agente à espera"],
};
const NOTIF_DAYS = ["Hoje", "Ontem", "Esta semana", "Mais antigas"];
function notifDay(iso) {
  const d = new Date(iso), now = new Date();
  const days = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
  return days <= 0 ? "Hoje" : days === 1 ? "Ontem" : days < 7 ? "Esta semana" : "Mais antigas";
}
const notifSel = { on: false, picked: new Set(), confirm: false };  // the choosing mode, shared by the bell and Avisos

const onPhone = () => document.documentElement.classList.contains("is-phone");
// "Kovel mandou uma tarefa a David: Widget: horas" -> who "Kovel", what "tarefa para David", title "Widget: horas"
function notifParts(n) {
  const cut = n.title.indexOf(": "), head = cut > 0 ? n.title.slice(0, cut) : n.title, rest = cut > 0 ? n.title.slice(cut + 2) : "";
  const m = head.match(/^(\S+) (mandou uma tarefa a (.+)|deu-te uma tarefa|concluiu|pediu .+|aprovou|recusou)$/);
  if (!m) return { who: "", what: t((NOTIF_KIND[n.kind] || [, "Aviso"])[1]), title: rest || n.title };
  const what = m[3] ? (m[3] === "todos" ? t("tarefa para todos") : `${t("tarefa para")} ${m[3]}`) : m[2] === "deu-te uma tarefa" ? t("tarefa para ti") : m[2];
  return { who: m[1], what, title: rest || head };
}

function notifToolbar(inbox) {
  const n = notifSel.picked.size;
  if (!notifSel.on && onPhone()) {  // the phone: two quiet text buttons, like Mail ("Editar" picks which to delete)
    return `<div class="nl-bar nl-ios">${inbox.unread ? `<button data-nl="read-all">${t("Marcar tudo como lido")}</button>` : "<span></span>"}
      ${inbox.items.length ? `<button data-nl="pick">${t("Editar")}</button>` : ""}</div>`;
  }
  if (!notifSel.on) {
    return `<div class="nl-bar">${inbox.unread ? `<button class="btn quiet sm" data-nl="read-all">${t("Marcar tudo como lido")}</button>` : ""}
      ${inbox.items.length ? `<button class="btn sm" data-nl="pick">${icon("check")}${t("Escolher para apagar")}</button>` : ""}</div>`;
  }
  if (notifSel.confirm) {
    return `<div class="nl-bar nl-confirm"><b>${t(n === 1 ? "Apagar 1 notificação de vez?" : "Apagar {n} notificações de vez?", { n })}</b>
      <span><button class="btn sm nl-danger" data-nl="yes">${t("Sim, apagar")}</button> <button class="btn quiet sm" data-nl="no">${t("Não")}</button></span></div>`;
  }
  const all = inbox.items.length && n === inbox.items.length;
  return `<div class="nl-bar nl-picking"><span class="nl-count">${n ? t(n === 1 ? "1 escolhida" : "{n} escolhidas", { n }) : t("Toca nas que queres apagar")}</span>
    <span><button class="btn quiet sm" data-nl="all">${t(all ? "Nenhuma" : "Todas")}</button>
    <button class="btn quiet sm" data-nl="read">${t("Só as lidas")}</button>
    <button class="btn sm nl-danger" data-nl="delete" ${n ? "" : "disabled"}>${t("Apagar")}${n ? ` (${n})` : ""}</button>
    <button class="btn quiet sm" data-nl="cancel">${t("Cancelar")}</button></span></div>`;
}

function notifListHtml(inbox) {
  if (!inbox.items.length) return ui.empty("bell", "Sem notificações", "Só aparece aqui o que precisa de ti: tarefas novas, aprovações, agentes parados.");
  const groups = {};
  for (const n of [...inbox.items].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))) (groups[notifDay(n.created_at)] ||= []).push(n);
  // the phone: who sent it (their face), what it is, the task in white, the time; unread is a dot by the time. No × on each row.
  const phoneRow = (n) => {
    const [ic] = NOTIF_KIND[n.kind] || ["bell"], picked = notifSel.picked.has(n.id), p = notifParts(n);
    const hot = n.severity === "high" || n.kind.endsWith("failed") || n.kind === "approval_required";
    return `<div class="nl-row nl-p ${n.read ? "" : "unread"} ${picked ? "picked" : ""} ${notifSel.on ? "picking" : ""}" data-n="${n.id}">
      ${notifSel.on ? `<span class="nl-tick" aria-hidden="true">${picked ? icon("check") : ""}</span>` : ""}
      <span class="nl-face">${p.who ? ui.avatar(p.who) : `<span class="nl-ico ${hot ? "hot" : ""}">${icon(ic)}</span>`}${p.who ? `<i class="${hot ? "hot" : ""}">${icon(ic)}</i>` : ""}</span>
      <a class="nl-main" href="${esc(n.href || "#/home")}" data-open="${n.id}">
        <span class="nl-top"><b>${esc(p.who || p.what)}</b>${p.who ? `<span>${esc(p.what)}</span>` : ""}<time>${fmt.ago(n.created_at)}</time>${n.read ? "" : '<i class="nl-dot"></i>'}</span>
        <span class="nl-title">${esc(p.title)}</span>${n.body ? `<span class="nl-body">${esc(n.body)}</span>` : ""}</a></div>`;
  };
  const row = (n) => {
    if (onPhone()) return phoneRow(n);
    const [ic, kind] = NOTIF_KIND[n.kind] || ["bell", "Aviso"], picked = notifSel.picked.has(n.id);
    return `<div class="nl-row ${n.read ? "" : "unread"} ${picked ? "picked" : ""} ${notifSel.on ? "picking" : ""}" data-n="${n.id}">
      ${notifSel.on ? `<span class="nl-tick" aria-hidden="true">${picked ? icon("check") : ""}</span>` : ""}
      <span class="nl-ico ${n.severity === "high" || n.kind.endsWith("failed") || n.kind === "approval_required" ? "hot" : ""}">${icon(ic)}</span>
      <a class="nl-main" href="${esc(n.href || "#/home")}" data-open="${n.id}">
        <span class="nl-kind">${t(kind)}${n.read ? "" : ` · <em>${t("por ler")}</em>`}</span>
        <b>${esc(n.title)}</b>${n.body ? `<span class="nl-body">${esc(n.body)}</span>` : ""}</a>
      <time title="${esc(fmt.date ? fmt.date(n.created_at) : n.created_at)}">${fmt.ago(n.created_at)}</time>
      ${notifSel.on ? "" : `<button class="nl-x" data-del="${n.id}" title="${t("Apagar esta notificação")}" aria-label="${t("Apagar esta notificação")}">×</button>`}</div>`;
  };
  return NOTIF_DAYS.filter((g) => groups[g]).map((g) => `<section class="nl-group"><h4>${t(g)} <i>${groups[g].length}</i></h4><div class="nl-card">${groups[g].map(row).join("")}</div></section>`).join("");
}

// One click handler for both places. Returns true when it handled the click; `redraw` paints the list again.
async function notifClick(e, inbox, redraw) {
  const act = e.target.closest("[data-nl]")?.dataset.nl, del = e.target.closest("[data-del]"), row = e.target.closest("[data-n]");
  const remove = async (body) => {
    try { const r = await api("/api/notifications/delete", { method: "POST", body }); flash(t(r.deleted === 1 ? "1 notificação apagada." : "{n} notificações apagadas.", { n: r.deleted })); }
    catch (err) { flash(err.message); }
    Object.assign(notifSel, { on: false, confirm: false }); notifSel.picked.clear();
    await hubNews(); await redraw();
  };
  if (act) {
    e.preventDefault();
    if (act === "read-all") { await api("/api/notifications/read", { method: "POST", body: {} }); await hubNews(); return redraw(), true; }
    if (act === "pick") { notifSel.on = true; notifSel.picked.clear(); }
    else if (act === "cancel") { notifSel.on = false; notifSel.confirm = false; notifSel.picked.clear(); }
    else if (act === "all") { const every = notifSel.picked.size === inbox.items.length; notifSel.picked.clear(); if (!every) inbox.items.forEach((n) => notifSel.picked.add(n.id)); }
    else if (act === "read") { notifSel.picked.clear(); inbox.items.filter((n) => n.read).forEach((n) => notifSel.picked.add(n.id)); if (!notifSel.picked.size) flash(t("Não há notificações lidas.")); }
    else if (act === "delete") notifSel.confirm = notifSel.picked.size > 0;
    else if (act === "no") notifSel.confirm = false;
    else if (act === "yes") { await remove({ ids: [...notifSel.picked] }); return true; }
    redraw(true);
    return true;
  }
  if (del) { e.preventDefault(); await remove({ ids: [Number(del.dataset.del)] }); return true; }
  if (row && notifSel.on) {   // choosing: a tap ticks it instead of opening it
    e.preventDefault();
    const id = Number(row.dataset.n);
    notifSel.picked.has(id) ? notifSel.picked.delete(id) : notifSel.picked.add(id);
    redraw(true);
    return true;
  }
  if (row) { api("/api/notifications/read", { method: "POST", body: { ids: [Number(row.dataset.n)] } }).then(() => hubNews()).catch(() => {}); return false; }
  return false;
}

let bellInbox = { unread: 0, items: [] };
function drawNotifications(inbox) {
  bellInbox = inbox;
  for (const id of [...notifSel.picked]) if (!inbox.items.some((n) => n.id === id)) notifSel.picked.delete(id);
  $("notif-panel").innerHTML = `<div class="pop-head"><b>${t("Notificações")}${inbox.unread ? ` <i class="nl-badge">${inbox.unread}</i>` : ""}</b>
      <button class="btn quiet sm" id="phone-open">${t("Telemóvel")}</button></div>
    ${notifToolbar(inbox)}<div class="pop-body nl-list">${notifListHtml(inbox)}</div>`;
}
/* The same notifications on the phone, through the ntfy app: the Hub only shows which topic to follow. */
// The AMG app's own notifications (webpush.py): only on the phone, and only when the app is opened over https from the home screen.
function appPushHtml(wp) {
  if (!document.documentElement.classList.contains("is-phone") || !wp.available) return "";
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  let body;
  if (!window.isSecureContext) body = `<span>${t("A app AMG pode mostrar ela própria as notificações, com o nome e o ícone da estrela. Para isso tem de ser aberta por https, e agora está em http.")}</span>`;
  else if (!standalone) body = `<span>${t("Adiciona a app ao ecrã principal (Partilhar, Adicionar ao ecrã principal) e abre-a por lá para ligar as notificações.")}</span>`;
  else if (wp.subscribed) body = `<span>${t("Ligadas: a app AMG recebe as notificações neste telemóvel.")}</span>
    <span><button class="btn sm" id="wp-test">${t("Enviar um teste da app")}</button> <button class="btn quiet sm" id="wp-off">${t("Desligar")}</button></span>`;
  else body = `<button class="btn primary" id="wp-enable">${t("Ativar as notificações da app")}</button>`;
  return `<div style="display:grid;gap:10px;padding-bottom:14px;border-bottom:.5px solid rgba(255,255,255,.12)"><b>${t("Notificações da app AMG")}</b>${body}</div><b>${t("Ou com a app ntfy")}</b>`;
}
async function enableAppPush() {
  try {
    const reg = await navigator.serviceWorker.register("sw.js");
    await navigator.serviceWorker.ready;
    if ((await Notification.requestPermission()) !== "granted") return drawPhone("As notificações estão recusadas: ativa-as em Definições, Notificações, AMG.");
    const { key } = await api("/api/webpush/key");
    const raw = atob((key + "=".repeat((4 - (key.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
    const sub = (await reg.pushManager.getSubscription()) || (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(raw, (c) => c.charCodeAt(0)) }));
    await api("/api/webpush/subscribe", { method: "POST", body: sub.toJSON() });
    return drawPhone("Ligado: a app AMG já recebe as notificações. Podes desligar o ntfy aqui em baixo para não receberes duas.");
  } catch (err) { return drawPhone("Não deu para ligar: " + err.message); }
}
async function drawPhone(note = "") {
  const wp = await api("/api/webpush/key").catch(() => ({ available: false }));
  const p = await api("/api/phone", { method: "POST", body: {} });
  $("notif-panel").innerHTML = `<div class="pop-head"><b>${t("Notificações no telemóvel")}</b>
      <button class="btn quiet sm" id="phone-back">${t("Voltar")}</button></div>
    <div class="pop-body" style="padding:12px 14px;display:grid;gap:12px">
      ${appPushHtml(wp)}
      <span>${t("1. Instala a app «ntfy» no telemóvel (Play Store ou App Store).")}</span>
      <span>${t("2. Copia o teu código. É só teu: não o partilhes.")}</span>
      <code id="phone-topic" style="user-select:all;word-break:break-all">${esc(p.topic)}</code>
      <button class="btn primary" id="phone-copy">${t("Copiar o código")}</button>
      <span>${t("3. Abre o ntfy, toca em «+», cola o código e toca em «Subscribe». Aceita as notificações quando o telemóvel perguntar.")}</span>
      <span>${t("4. Volta aqui e toca em «Enviar um teste»: tem de aparecer a notificação «Agente AMG».")}</span>
      <span><button class="btn sm" id="phone-test">${t("Enviar um teste")}</button>
        <button class="btn quiet sm" id="phone-off">${t("Desligar o telemóvel")}</button></span>
      ${note ? `<b>${esc(t(note))}</b>` : ""}</div>`;
}
async function toggleNotifications(open = $("notif-panel").hidden) {
  $("notif-panel").hidden = !open;
  if (!open) { notifSel.on = notifSel.confirm = false; notifSel.picked.clear(); }
  if (open) drawNotifications(await hubNews());
}
onLive(["notification"], hubNews);

/* Somebody came online or left: the pill at the top (banners.js), the way the widget's corner card says it on the PC. Not for
   me, not on the first look (that is not news), not in the widget's own window (the widget says it). */
let onlineSeen = null;
async function presenceNews() {
  if (inWidget || !me) return;
  const team = await api("/api/team");
  const now = Object.fromEntries(team.map((m) => [m.user, m.status !== "OFFLINE"]));
  if (onlineSeen) for (const m of team) if (m.user !== me.username && m.user in onlineSeen && now[m.user] !== onlineSeen[m.user]) hubPresence(m.display_name, now[m.user]);
  onlineSeen = now;
}
onLive(["presence"], presenceNews);

/* ---------- command palette ---------- */
// what can be done from anywhere, then every page of the sidebar (NAV in app.js, with its section) and a few places inside them
const ACTIONS = [
  ["Criar tarefa", "plus", () => newTask()],
  ["Entregar tarefa à IA", "bot", () => newTask({ for_ai: "developer" })],
];
const PLACES = [
  ["Convocar reunião de trading", "users", "#/trading"], ["Painel FundedNext (conta, objetivos, ticket)", "wallet", "#/fundednext"], ["Contas de trading (FundedNext)", "wallet", "#/robos"],
];
const COMMANDS = [];
function allCommands() {
  if (!COMMANDS.length) {
    COMMANDS.push(...ACTIONS.map(([label, ic, run]) => [label, ic, run, t("ação")]));
    for (const [entry, ic, pages, sec] of NAV) {
      for (const [id, label] of pages) COMMANDS.push([label, ic, `#/${id}`, `${SECTIONS[sec][0]} · ${t(SECTIONS[sec][1])}${label !== entry ? ` › ${t(entry)}` : ""}`]);
    }
    COMMANDS.push(...PLACES.map(([label, ic, href]) => [label, ic, href, (navOf(href.split("/")[1]) || { section: ["", ""] }).section.join(" · ")]));
  }
  return COMMANDS;
}
const RESULT_ICON = { person: "users", task: "tasks", project: "folder", company: "building", memory: "layers", approval: "check", activity: "history", code: "code",
  lead: "target", scan: "target", product: "bag", mail: "mail", photo: "fotos", plan: "tasks" };
const RESULT_LABEL = { person: "Pessoa", task: "Tarefa", project: "Projeto", company: "Empresa", memory: "Memória", approval: "Aprovação", activity: "Atividade", code: "Código",
  lead: "CRM", scan: "Radar", product: "Fábrica Etsy", mail: "E-mail", photo: "Foto", plan: "Plano" };
let palItems = [], palIndex = 0, palTimer = null, palQuery = 0;

function drawPalette(results = []) {
  const q = $("pal-q").value.trim().toLowerCase();
  const commands = allCommands().filter(([label, , , hint]) => !q || `${t(label)} ${hint}`.toLowerCase().includes(q)).map(([label, ic, run, hint]) => ({ label: t(label), ic, run, hint }));
  const found = results.map((r) => ({ label: r.title, ic: RESULT_ICON[r.type] || "doc", run: r.href, hint: `${t(RESULT_LABEL[r.type] || r.type)}${r.detail && r.detail !== RESULT_LABEL[r.type] ? " · " + r.detail : ""}` }));
  // 19 dez, Marco (AMG 2.0): o Ctrl+K é o comando central. O que não é ir para uma página vai para o cérebro (o mesmo do
  // Farol: tarefas, planos, sessões do Claude, Memória, e as ações a sério). Uma frase ou pergunta vem primeiro; um nome de
  // página continua a abrir a página com Enter.
  const brain = q ? [{ label: `${t("Pedir ao cérebro")}: «${$("pal-q").value.trim()}»`, ic: "bot", run: () => askBrain($("pal-q").value), hint: t("Enter"), brain: true }] : [];
  const sentence = q.split(/\s+/).length >= 3 || /[?？]$/.test(q) || (!found.length && !commands.length);
  const sugg = q ? [] : BRAIN_SUGGESTIONS.map((x) => ({ label: t(x), ic: "bot", run: () => askBrain(t(x)), hint: t("cérebro") }));
  palItems = sentence ? [...brain, ...found, ...commands] : [...found, ...commands, ...brain];
  if (!q) palItems = [...sugg, ...commands];
  palIndex = Math.min(palIndex, Math.max(0, palItems.length - 1));
  const row = (item, i) => `<div class="pal-item ${i === palIndex ? "on" : ""}" data-i="${i}">${icon(item.ic)}<span class="ell">${esc(item.label)}</span><small>${esc(item.hint)}</small></div>`;
  const at = (item) => palItems.indexOf(item);
  const group = (title, list) => list.length ? `<div class="pal-group">${title}</div>${list.map((x) => row(x, at(x))).join("")}` : "";
  const brainFirst = sentence ? group(t("Cérebro"), brain) : "";
  $("pal-list").innerHTML = (q ? "" : `${brainPulse}${group(t("Pede ao cérebro"), sugg)}${brainOps}`) + brainFirst
    + group(t("Resultados"), found) + group(t("Comandos"), commands) + (sentence ? "" : group(t("Cérebro"), brain))
    || `<div class="empty-state"><p>${t("Nada encontrado.")}</p></div>`;
  $("pal-list").querySelector(".on")?.scrollIntoView({ block: "nearest" });
}
const BRAIN_SUGGESTIONS = ["Qual é a prioridade do dia?", "Quantos negócios temos parados no CRM?",
  "O que há de quente no Radar?", "O que está bloqueado?"];
let brainPulse = "", brainTurn = 0, brainOps = "";
const brainTook = (ms) => ms == null ? "" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`;
const BRAIN_OP_COLOR = { "a executar": "var(--green, #5fcf8c)", "à tua espera": "#e3bd6b", "enviado ao Mac": "#7fb3ff", "concluído": "var(--green, #5fcf8c)", "falhou": "#ff8a80" };
// 27 dez: as últimas operações reais do Farol (/api/farol/operacoes), com o estado verdadeiro, numa faixa discreta do Ctrl+K vazio
async function loadBrainOps() {
  try {
    const o = await request("/api/farol/operacoes");
    const items = (o.items || []).slice(0, 4);
    brainOps = items.length ? `<div class="pal-group">${esc(t("Últimas operações"))}</div><div class="brain-ops" style="display:flex;flex-direction:column;gap:2px;padding:0 12px 6px">`
      + items.map((x) => `<div class="brain-op" style="display:flex;align-items:center;gap:8px;font-size:11.5px;color:var(--muted, #9aa1ab);min-width:0">`
        + `<i style="width:6px;height:6px;border-radius:50%;flex:none;background:${BRAIN_OP_COLOR[x.state] || "var(--faint, #6b7280)"}"></i>`
        + `<span class="ell" style="flex:1;min-width:0">${esc(x.title || "")}</span>`
        + `<small style="white-space:nowrap">${esc(x.state || "") }${x.ms != null ? ` · ${esc(brainTook(x.ms))}` : ""}</small></div>`).join("") + `</div>` : "";
    if (!$("palette").hidden && !$("palette").classList.contains("pal-brain") && !$("pal-q")?.value.trim()) drawPalette();
  } catch (e) { brainOps = ""; }
}
// o estado real devolvido pelo backend, nunca um «Feito.» inventado
function brainState(out) {
  const acts = out.actions || [], card = out.card || {};
  if (out.error || out.fallback) return t("falhou: o cérebro não respondeu, fica o ponto de situação do Hub");
  if (card.kind === "confirm") return t("à tua espera do teu sim");
  if (acts.some((a) => a.where === "mac" || ["music", "play", "volume", "open_app", "open", "quit_app", "click", "type", "scroll", "keys", "timer", "reminder"].includes(a.type))) return t("enviado ao Mac");
  if (card.kind === "sent" || acts.some((a) => ["hub", "note", "crm_add", "lembrar", "habito", "rotina"].includes(a.type))) return t("concluído");
  return out.instant ? t("respondido na hora, com os dados do Hub") : t("respondido");
}
// o estado do cérebro em cima das sugestões: o que está aberto, bloqueado, atrasado e à espera dele (os números reais do Hub)
async function loadBrainPulse() {
  try {
    const h = await request("/api/farol/hud"), p = h.pulse || {}, team = (h.team || []).length;
    const bit = (n, label, cls = "") => `<span class="${n && cls ? cls : ""}"><b>${n || 0}</b> ${esc(t(label))}</span>`;
    brainPulse = `<div class="brain-pulse">${bit(p.tasks, "tarefas")}${bit(p.blocked, "bloqueadas", "warn")}${bit(p.late, "atrasadas", "warn")}`
      + `${bit(p.approvals, "à tua espera", "warn")}${bit(team, "a trabalhar")}</div>`;
    if (!$("palette").hidden && !$("palette").classList.contains("pal-brain") && !$("pal-q")?.value.trim()) drawPalette();
  } catch (e) { brainPulse = ""; }
}
// O cérebro responde dentro da própria caixa: o pedido, «a pensar…», a resposta curta, as escolhas e o que fez.
// A conversa continua (o cérebro guarda-a, a mesma do Farol): escreve-se a seguir na mesma caixa.
async function askBrain(text, pick = null) {
  text = String(text || "").trim();
  if (!text && pick == null) return;
  const mine = ++brainTurn, box = $("pal-list"), input = $("pal-q");
  $("palette").classList.add("pal-brain");
  input.value = ""; input.placeholder = t("Continua a conversa ou Esc para fechar…");
  const asked = pick == null ? text : "";
  box.innerHTML = `${asked ? `<div class="brain-q">${esc(asked)}</div>` : ""}<div class="brain-a think"><i></i><span>${esc(t("A pensar…"))}</span></div>`;
  let out;
  try {
    out = await request("/api/farol/ask", { method: "POST", body: pick == null ? { text, device: "phone", here: location.hash } : { text: "", pick, device: "phone" } });
  } catch (e) {
    if (mine === brainTurn) box.innerHTML = `<div class="brain-a bad">${esc(t("O cérebro não respondeu"))}: ${esc(e.message || "")}</div>`;
    return;
  }
  if (mine !== brainTurn || $("palette").hidden) return;
  // só se diz «feito» do que foi mesmo feito: a página abre aqui, um link fica para carregar, o do Mac vai para a fila dele
  const did = (out.actions || []).map((a) => {
    if (!BRAIN_DID[a.type]) return "";
    let what = a.title || a.query || a.name || a.to || "", state = a.where === "mac" ? t("enviado ao Mac") : t("feito");
    if (a.type === "hub" && a.page) { location.hash = `#/${a.page}`; what = t((navOf(a.page)?.entry[2].find(([id]) => id === a.page) || [, a.page])[1]); state = t("aberta"); }
    else if (a.type === "open_url" && /^https?:/.test(a.url || "")) { what = `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.url.replace(/^https?:\/\/(www\.)?/, "").split("/")[0])}</a>`; state = t("abre aqui"); return `<li>${icon("link")}<span>${what}</span><em>${esc(state)}</em></li>`; }
    else if (a.type === "search" && a.query) { const u = `https://www.google.com/search?q=${encodeURIComponent(a.query)}`; return `<li>${icon("search")}<span><a href="${u}" target="_blank" rel="noopener">${esc(a.query)}</a></span><em>${esc(t("abre aqui"))}</em></li>`; }
    return `<li>${icon(BRAIN_DID[a.type][0])}<span>${esc(t(BRAIN_DID[a.type][1]))}${what ? ` · ${esc(what)}` : ""}</span><em>${esc(state)}</em></li>`;
  }).join("");
  const card = out.card || {}, opts = card.options || out.options || [];
  const sent = card.kind === "sent" ? `<li>${icon("check")}<span>${esc(card.title || "")}${card.text ? ` · ${esc(card.text)}` : ""}</span><em>${esc(t("feito"))}</em></li>` : "";
  const said = String(out.say || out.show || "").trim(), state = brainState(out), took = brainTook(out.ms);
  box.innerHTML = `${asked ? `<div class="brain-q">${esc(asked)}</div>` : ""}
    <div class="brain-a${said ? "" : " bad"}">${said ? md(said) : esc(`${t("Sem resposta do cérebro")} · ${state}`)}</div>
    <div class="brain-meta" style="margin-top:6px;font-size:11px;color:var(--faint, #6b7280);display:flex;align-items:center;gap:8px"><span>${esc(state)}${took ? ` · ${esc(took)}` : ""}</span>${said ? `<button type="button" class="btn sm" data-bspeak="1" style="padding:2px 8px;font-size:11px">🔊 Ouvir</button>` : ""}</div>
    ${opts.length ? `<div class="brain-opts">${opts.map((o, i) => `<button type="button" class="btn sm" data-pick="${i}">${esc(typeof o === "string" ? o : o.label || o.name || "")}</button>`).join("")}</div>` : ""}
    ${did || sent ? `<ul class="brain-did">${sent}${did}</ul>` : ""}`;
  box.onclick = async (e) => {
    const p = e.target.closest("[data-pick]");
    if (p) return askBrain("", Number(p.dataset.pick));
    const sb = e.target.closest("[data-bspeak]");
    if (sb && said) {
      sb.disabled = true; sb.textContent = "A falar…";
      try {
        const tk = localStorage.getItem("token") || sessionStorage.getItem("token") || "";
        const r = await fetch("/api/farol/voice", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", ...(tk ? { Authorization: "Bearer " + tk } : {}) }, body: JSON.stringify({ text: said }) });
        if (!r.ok) throw new Error();
        const url = URL.createObjectURL(await r.blob());
        const a = new Audio(url);
        a.onended = a.onerror = () => { URL.revokeObjectURL(url); sb.disabled = false; sb.textContent = "🔊 Ouvir"; };
        await a.play();
      } catch { sb.disabled = false; sb.textContent = "🔊 Ouvir"; }
    }
  };
  input.focus();
}
const BRAIN_DID = { task: ["bot", "Sessão do Claude a arrancar"], tell: ["bot", "Recado à sessão"], note: ["layers", "Guardado na Memória"],
  reminder: ["clock", "Lembrete criado"], timer: ["clock", "Temporizador"], message: ["mail", "Mensagem pronta (pede o teu sim)"],
  hub: ["folder", "Página aberta"], open_url: ["link", "Link"], search: ["search", "Pesquisa"], music: ["play", "Música"], play: ["play", "Música"],
  open: ["folder", "App aberta no Mac"], call: ["users", "Chamada"], weather: ["sun", "Tempo"], briefing: ["news", "Ponto de situação"] };

function runPalette(i) {
  const item = palItems[i];
  if (!item) return;
  if (item.brain || BRAIN_SUGGESTIONS.map((x) => t(x)).includes(item.label)) { item.run(); return; }   // fica aberta: a resposta vem aqui
  togglePalette(false);
  if (typeof item.run === "string") location.hash = item.run; else item.run();
}
// at: the rectangle of the page's search (top right, the Finder bar in app.js): the box opens over it instead of centred
function togglePalette(open = $("palette").hidden, at = null) {
  $("palette").hidden = !open;
  if (!open) return;
  $("palette").classList.toggle("pal-at", !!at);
  $("palette").classList.remove("pal-brain"); brainTurn++;
  loadBrainPulse();
  loadBrainOps();
  $("palette").style.cssText = at ? `--pal-top:${Math.round(at.top)}px;--pal-right:${Math.round(innerWidth - at.right)}px` : "";
  $("palette").innerHTML = `<div class="pal-box"><div class="pal-in">${icon("search")}<input id="pal-q" placeholder="${t("Procurar ou executar um comando…")}" autocomplete="off"><kbd>Esc</kbd></div>
    <div class="pal-list" id="pal-list"></div></div>`;
  palIndex = 0;
  drawPalette();
  const input = $("pal-q");
  input.focus();
  input.oninput = () => {
    if ($("palette").classList.contains("pal-brain")) return;   // a escrever a continuação da conversa
    palIndex = 0;
    drawPalette();
    clearTimeout(palTimer);
    const q = input.value.trim(), mine = ++palQuery;
    if (q.length < 2) return;
    palTimer = setTimeout(async () => {
      const results = await request("/api/search?q=" + encodeURIComponent(q)).catch(() => []);
      if (mine === palQuery && !$("palette").hidden) drawPalette(results.slice(0, 12)); // an older, slower answer never replaces a newer one
    }, 180);
  };
  input.onkeydown = (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      palIndex = (palIndex + (e.key === "ArrowDown" ? 1 : -1) + palItems.length) % Math.max(1, palItems.length);
      $("pal-list").querySelectorAll(".pal-item").forEach((el) => el.classList.toggle("on", Number(el.dataset.i) === palIndex));
      $("pal-list").querySelector(".on")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      if ($("palette").classList.contains("pal-brain")) { if (input.value.trim()) askBrain(input.value); }
      else runPalette(palIndex);
    }
  };
  $("pal-list").onclick = (e) => { const el = e.target.closest(".pal-item"); if (el) runPalette(Number(el.dataset.i)); };
}

/* ---------- Team AI: questions answered by the person's own agent, from the Hub's real data ---------- */
const AI_SUGGESTIONS = ["Em que está cada um a trabalhar?", "O que precisa da minha atenção?", "Que tarefas foram concluídas hoje?",
  "Quanto gastámos em IA esta semana?", "Porque é que o Claude está à espera?"];
const chatLog = []; // {who: "me" | "ai" | "note", text}
function drawChat(thinking = false) {
  $("ai-panel").innerHTML = `<div class="pop-head"><b>Team AI</b><button class="btn quiet sm" id="ai-close">${icon("x")}</button></div>
    <div class="pop-body"><div class="chat" id="chat">
      ${chatLog.length ? chatLog.map((m) => `<div class="msg ${m.who}">${m.who === "ai" ? md(m.text) : esc(m.text)}</div>`).join("")
        : `<p class="dim" style="margin:0">${t("Pergunta sobre a equipa, as tarefas, os agentes ou o custo. Responde o teu agente, só com os dados reais do Hub.")}</p>
          <div class="sugg">${AI_SUGGESTIONS.map((s) => `<button data-q="${esc(t(s))}">${esc(t(s))}</button>`).join("")}</div>`}
      ${thinking ? `<div class="msg ai think">${t("O teu agente está a ler os dados do Hub")}</div>` : ""}</div></div>
    <form class="chat-in" id="chat-form"><input class="inp" id="chat-q" placeholder="${t("Pergunta alguma coisa…")}" autocomplete="off" ${thinking ? "disabled" : ""}>
      <button class="btn primary" ${thinking ? "disabled" : ""}>${t("Enviar")}</button></form>`;
  $("chat").parentElement.scrollTop = 1e6;
  $("ai-close").onclick = () => toggleAI(false);
  $("chat-form").onsubmit = (e) => { e.preventDefault(); sendQuestion($("chat-q").value); };
  $("chat").onclick = (e) => { if (e.target.dataset.q) sendQuestion(e.target.dataset.q); };
  if (!thinking) $("chat-q").focus();
}
async function sendQuestion(question) {
  question = question.trim();
  if (!question) return;
  chatLog.push({ who: "me", text: question });
  drawChat(true);
  try {
    const answer = await askAI(question);
    chatLog.push(answer.status === "DONE" ? { who: "ai", text: answer.answer } : { who: "note", text: aiError(answer.error) });
  } catch (e) { chatLog.push({ who: "note", text: e.message }); }
  if (!$("ai-panel").hidden) drawChat();
}
function toggleAI(open = $("ai-panel").hidden) {
  $("ai-panel").hidden = !open;
  if (open) drawChat();
}

/* ---------- start: called once by app.js when the person is signed in ---------- */
function hubStart() {
  Object.assign(ICONS, HUB_ICONS);
  document.documentElement.dataset.density = localStorage.getItem("hub.density") || "normal";
  $("me-av").innerHTML = esc((me.display_name || "?")[0].toUpperCase()) + githubPhoto(me.display_name);
  $("bell").insertAdjacentHTML("afterbegin", icon("bell"));
  $("collapse").innerHTML = icon("sidebar");
  $("open-palette").innerHTML = `${icon("search")}<span>${t("Procurar ou executar…")}</span><kbd>Ctrl K</kbd>`;
  $("ai-fab").innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${HUB_ICONS.spark}</svg>`;
  // The Team AI's round button stays hidden since 6 Oct: Kovel had it taken off every page (and off Ctrl+K and the phone's
  // "Mais"). The panel's code is still below, for the day it comes back.
  // A small window (the widget's, a narrow browser) gets the sidebar as a rail of icons, so the page keeps its room; the
  // choice made on a big window is kept for when it is big again.
  const sideSmall = window.matchMedia("(max-width: 1100px)");
  const sideFit = () => $("app").classList.toggle("collapsed", sideSmall.matches || localStorage.getItem("hub.side") === "collapsed");
  sideFit();
  sideSmall.addEventListener("change", sideFit);

  $("bell").onclick = (e) => { e.stopPropagation(); toggleNotifications(); };
  $("collapse").onclick = () => {
    const shut = $("app").classList.toggle("collapsed");
    if (!sideSmall.matches) localStorage.setItem("hub.side", shut ? "collapsed" : "open");
  };
  $("open-palette").onclick = () => togglePalette(true);
  $("ai-fab").onclick = () => toggleAI();
  $("palette").onclick = (e) => { if (e.target === $("palette")) togglePalette(false); };
  $("notif-panel").onclick = async (e) => {
    const item = e.target.closest("[data-n]");
    if (e.target.closest("#phone-open")) return drawPhone();
    if (e.target.closest("#phone-test")) {
      const sent = (await api("/api/phone/test", { method: "POST", body: {} })).sent;
      return drawPhone(sent ? "Enviado: vê o telemóvel." : "Não saiu: este computador está sem internet?");
    }
    if (e.target.closest("#wp-enable")) return enableAppPush();
    if (e.target.closest("#wp-test")) {
      try { return drawPhone((await api("/api/webpush/test", { method: "POST", body: {} })).sent ? "Enviado: olha para o telemóvel." : "Não saiu: tenta ligar outra vez."); } catch (err) { return drawPhone(err.message); }
    }
    if (e.target.closest("#wp-off")) {
      await api("/api/webpush/subscribe", { method: "DELETE" });
      try { await (await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription())?.unsubscribe(); } catch { /* it was already gone */ }
      return drawPhone("Desligadas.");
    }
    if (e.target.closest("#phone-copy")) {
      const box = document.createElement("textarea"); // a field the phone can copy from (clipboard.writeText needs https)
      box.value = $("phone-topic").textContent; box.readOnly = true; box.style.cssText = "position:fixed;top:0;left:0;opacity:0";
      document.body.appendChild(box); box.select(); box.setSelectionRange(0, box.value.length);
      const ok = document.execCommand("copy"); box.remove();
      flash(t(ok ? "Código copiado. Cola-o no ntfy." : "Não deu para copiar: mantém o dedo no código para o copiares."));
      return;
    }
    if (e.target.closest("#phone-off")) { await api("/api/phone", { method: "DELETE" }); $("notif-panel").hidden = true; return; }
    if (e.target.closest(".phone-setup, code") || e.target.closest("a[target]")) return;
    if (await notifClick(e, bellInbox, (local) => (local ? drawNotifications(bellInbox) : null))) return;
    if (item) $("notif-panel").hidden = true;   // opening one: it was marked read on the way
  };
  document.addEventListener("click", (e) => {
    if (!$("notif-panel").hidden && !e.composedPath().some((el) => el.id === "notif-panel" || el.id === "bell")) $("notif-panel").hidden = true;
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); togglePalette(); }
    else if (e.key === "Escape") { togglePalette(false); $("notif-panel").hidden = true; }
  });
}

// When this PC's Hub has pulled a new version (selfupdate.py), the page reloads itself - but never in the middle of
// typing or with a window open.
let hubVersion = null;
window.hubCheckVersion = async () => {
  try {
    const { head, subject } = await (await fetch("/api/version", { cache: "no-store" })).json();
    if (hubVersion && head && head !== hubVersion && $("modal").hidden && !document.activeElement?.matches("input, textarea, select")) {
      sessionStorage.setItem("hub.updated", "1");   // the page that comes back says what arrived
      location.reload();
    }
    if (!hubVersion && sessionStorage.getItem("hub.updated")) {
      sessionStorage.removeItem("hub.updated");
      setTimeout(() => flash(`${t("Hub atualizado")}${subject ? `: ${subject}` : "."}`), 1500);
    }
    hubVersion = head || hubVersion;
  } catch { /* the Hub is restarting: ask again next minute */ }
};
hubCheckVersion();
setInterval(hubCheckVersion, 15000); // a change on this PC shows on the phone within seconds
window.addEventListener("focus", () => hubCheckVersion());
setTimeout(() => presenceNews().catch(() => {}), 2500);   // the first look, so the first change after opening is news
