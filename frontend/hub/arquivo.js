// Consola (#/arquivo): everything the Hub runs on its own, each with a gear lever (backend/app/modulos.py). 18 Dec, David: «ao ligar
// não arranque tanta coisa nem gaste tokens»; 19 Dec: «uma alavanca para cada um, como num Mercedes». P is parked (nothing runs,
// no tokens), D drives: the loop starts at once, no restart. START/STOP parks everything and later puts back what was in D.
(function () {
  let M = null;

  const lever = (id, name, on, mini) => `<button type="button" role="switch" aria-checked="${on}" class="lv ${mini ? "lv-mini" : ""}" data-mod="${esc(id)}"
      aria-label="${esc(t(name))}" ${M.can ? "" : "disabled"}><em>D</em><em>P</em><span class="lv-gate"><i class="lv-knob"></i></span></button>`;

  const card = (m) => `<article class="panel co-card ${m.on ? "is-on" : ""}">
      <div class="co-txt"><b>${esc(t(m.name))}</b><p>${esc(t(m.what))}</p><small>${esc(t(m.cost))}</small>
        <footer><span class="co-led"></span>${esc(t(m.on ? "A correr" : "Parado"))}<a href="#/${esc(m.page)}">${esc(t("Abrir"))}</a></footer></div>
      ${lever(m.id, m.name, m.on)}</article>`;

  function draw() {
    const on = M.mods.filter((m) => m.on).length, start = on || (M.avisos || []).some((a) => a.on);
    const idle = !start && !M.antes;   // nothing on and nothing to put back
    $("ar-body").innerHTML = `<section class="panel co-dash ${on ? "is-on" : ""}">
        <button type="button" class="co-engine" data-engine="${start ? 0 : 1}" ${!M.can || idle ? "disabled" : ""} aria-label="${esc(t(start ? "Desligar tudo" : "Voltar a ligar"))}">
          <span><small>ENGINE</small><b>START</b><b>STOP</b></span></button>
        <div class="co-read"><b>${on}<i>/${M.mods.length}</i></b><span>${esc(t(on ? "a correr neste PC" : "tudo parado neste PC"))}</span>
          <p>${esc(t(start ? "O botão estaciona tudo. Depois volta a pôr em D o que lá estava." : idle ? "Nada corre nem gasta tokens. Puxa uma alavanca para D para ligar." : "Nada corre nem gasta tokens. O botão volta a ligar o que estava em D."))}</p></div></section>
      <div class="co-grid">${M.mods.map(card).join("")}</div>
      <h3 class="ar-h">${esc(t("Avisos"))}</h3><p class="ar-lead">${esc(t("Em P não chegam ao sino, ao widget nem ao telemóvel."))}</p>
      <div class="co-notes">${(M.avisos || []).map((a) => `<article class="panel co-note ${a.on ? "is-on" : ""}"><b>${esc(t(a.name))}</b>${lever(`aviso:${a.id}`, a.name, a.on, true)}</article>`).join("")}</div>
      ${M.can ? "" : `<p class="ar-lead">${esc(t("Só a pessoa deste PC liga ou desliga."))}</p>`}`;
  }

  async function load() {
    try { M = await api("/api/modulos"); draw(); }
    catch (e) { if (e.message !== "unauthorized" && $("ar-body")) $("ar-body").innerHTML = ui.error(e.message); }
  }

  HUB_VIEWS.arquivo = async function () {
    page(`${ui.head("Consola", t("Consola"), t("Uma alavanca para cada coisa que o Hub faz sozinho. P parado, D a andar."))}
      <div id="ar-body">${ui.skeleton(4)}</div>`);
    $("view").onclick = async (e) => {
      const b = e.target.closest("[data-mod], [data-engine]");
      if (!b || b.disabled) return;
      const engine = "engine" in b.dataset, on = engine ? b.dataset.engine === "1" : b.getAttribute("aria-checked") !== "true";
      b.disabled = true;
      if (!engine) b.setAttribute("aria-checked", on);   // the lever moves under the finger; the answer redraws it
      try {
        const [next] = await Promise.all([api("/api/modulos", { method: "POST", body: { id: engine ? "tudo" : b.dataset.mod, on } }), new Promise((r) => setTimeout(r, 260))]);
        M = next;
      } catch (err) { flash(err.message); }
      if ($("ar-body")) draw();
    };
    await load();
  };
})();
