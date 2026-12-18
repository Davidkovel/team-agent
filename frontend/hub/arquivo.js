// Arquivo (#/arquivo, 06 · Arquivo): what the team hardly uses, kept but quiet (backend/app/modulos.py). 18 Dec, David:
// «o Hub faz muito... ao ligar não arranque tanta coisa nem gaste tokens; o que não usamos fica guardado num sítio».
// Each module is a background loop, or a loop's automatic Claude, off by default on every PC; «Ligar» starts it now.
(function () {
  let M = null;

  function row(m) {
    const chip = m.on ? `<span class="st ok"><i></i>${esc(t("A correr"))}</span>` : `<span class="st off"><i></i>${esc(t("Parado"))}</span>`;
    const act = !M.can ? "" : `<button type="button" class="btn ${m.on ? "quiet" : ""}" data-mod="${esc(m.id)}" data-on="${m.on ? 0 : 1}">${esc(t(m.on ? "Desligar" : "Ligar"))}</button>`;
    return `<article class="panel ar-row ${m.on ? "is-on" : ""}">
      <div class="ar-txt"><b>${esc(t(m.name))}</b><p>${esc(t(m.what))}</p><small>${esc(t(m.cost))}</small></div>
      <div class="ar-act">${chip}<a class="btn quiet" href="#/${esc(m.page)}">${esc(t("Abrir"))}</a>${act}</div></article>`;
  }

  function draw() {
    const on = M.mods.filter((m) => m.on).length;
    $("ar-body").innerHTML = `<p class="ar-lead">${esc(t(on ? "{n} a correr neste PC. O resto não arranca com o Hub nem gasta tokens." : "Nada daqui corre neste PC: o Hub arranca leve e não gasta tokens sozinho.", { n: on }))}</p>`
      + `<div class="ar-list">${M.mods.map(row).join("")}</div>`
      + `<h3 class="ar-h">${esc(t("Avisos calados"))}</h3><p class="ar-lead">${esc(t("Ninguém os lia, por isso já não chegam ao sino, ao widget nem ao telemóvel."))}</p>`
      + `<div class="ar-list">${(M.avisos || []).map((a) => `<article class="panel ar-row ar-mini ${a.on ? "is-on" : ""}"><div class="ar-txt"><b>${esc(t(a.name))}</b></div>
          <div class="ar-act">${a.on ? `<span class="st ok"><i></i>${esc(t("Chegam"))}</span>` : `<span class="st off"><i></i>${esc(t("Calados"))}</span>`}
          ${M.can ? `<button type="button" class="btn ${a.on ? "quiet" : ""}" data-mod="aviso:${esc(a.id)}" data-on="${a.on ? 0 : 1}">${esc(t(a.on ? "Calar" : "Ligar"))}</button>` : ""}</div></article>`).join("")}</div>`
      + (M.can ? "" : `<p class="ar-lead">${esc(t("Só a pessoa deste PC liga ou desliga."))}</p>`);
  }

  async function load() {
    try { M = await api("/api/modulos"); draw(); }
    catch (e) { if (e.message !== "unauthorized" && $("ar-body")) $("ar-body").innerHTML = ui.error(e.message); }
  }

  HUB_VIEWS.arquivo = async function () {
    page(`${ui.head("Arquivo", t("Arquivo"), t("O que quase não usamos fica guardado aqui: as páginas abrem na mesma, mas nada corre nem gasta tokens até o ligares."))}
      <div id="ar-body">${ui.skeleton(4)}</div>`);
    $("view").onclick = async (e) => {
      const b = e.target.closest("[data-mod]");
      if (!b) return;
      b.disabled = true;
      try {
        M = await api("/api/modulos", { method: "POST", body: { id: b.dataset.mod, on: b.dataset.on === "1" } });
        flash(t(b.dataset.on === "1" ? "Ligado: já está a correr." : "Desligado neste PC."));
        draw();
      } catch (err) { b.disabled = false; flash(err.message); }
    };
    await load();
  };
})();
