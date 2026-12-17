// O Farol, a personagem: um robô em forma de farol, desenhado aqui em SVG (nada de imagens). Os estados são só classes
// e o CSS (farol.css) anima-os: idle, listen, think, talk, sleep e dizzy.
(function () {
  const QUIPS = [
    "Farol online. Barcos guiados: todos. Dinheiro feito: ainda pouco.",
    "Luz ligada. Desculpas desligadas.",
    "Vi o mar de tarefas. Traz colete.",
    "Bom dia. Ou boa noite. Eu sou um farol, vivo de turnos.",
    "Acordei. Quem é que vamos faturar hoje?",
    "Nevoeiro zero. Plano também convinha.",
    "Pergunta à vontade. Eu não cobro à hora, infelizmente.",
    "Daqui vê-se tudo, até aquele separador aberto há três semanas.",
    "Sistema impecável. O teu horário de sono, nem por isso.",
    "Mais um dia a iluminar ideias. Algumas até são boas.",
    "Se der lucro, a ideia foi nossa. Se der prejuízo, foi do mar.",
    "Pronto para trabalhar. O café é por tua conta.",
  ];
  const DIZZY = [
    "Calma, sou um farol, não um botão do elevador.",
    "Mais um clique e passo a ventoinha.",
    "Está tudo a andar à roda, e não é a lanterna.",
  ];
  const pick = (list) => list[Math.floor(Math.random() * list.length)];

  const eye = (x) => `<g transform="translate(${x} 92)">
      <rect class="fb-eye" x="-7" y="-9" width="14" height="18" rx="5"/>
      <path class="fb-shut" d="M-8 0q8 7 16 0"/>
      <path class="fb-spiral" d="M0 0m-1 0a2 2 0 1 1 3 2a4 4 0 1 1-6-3a6 6 0 1 1 9 5a8 8 0 0 1-11-1"/>
    </g>`;

  function svg() {
    return `<svg class="fb-svg" viewBox="0 0 240 300" aria-hidden="true">
      <defs>
        <linearGradient id="fb-body" x1="0" x2="1"><stop offset="0" stop-color="#0c0f0d"/><stop offset=".45" stop-color="#2b342e"/><stop offset="1" stop-color="#101411"/></linearGradient>
        <linearGradient id="fb-green" x1="0" x2="1"><stop offset="0" stop-color="#14532f"/><stop offset=".45" stop-color="#3dff8a"/><stop offset="1" stop-color="#1f8a4c"/></linearGradient>
        <linearGradient id="fb-ray" x1="0" x2="1"><stop offset="0" stop-color="#3dff8a" stop-opacity="0"/><stop offset="1" stop-color="#3dff8a" stop-opacity=".42"/></linearGradient>
        <radialGradient id="fb-halo"><stop offset="0" stop-color="#3dff8a" stop-opacity=".55"/><stop offset="1" stop-color="#3dff8a" stop-opacity="0"/></radialGradient>
        <clipPath id="fb-tower"><path d="M82 128h76l18 126a8 8 0 0 1-8 9H72a8 8 0 0 1-8-9z"/></clipPath>
      </defs>
      <g class="fb-beam"><path d="M112 92 -90 44v96z" fill="url(#fb-ray)"/><g transform="translate(240 0) scale(-1 1)"><path d="M112 92 -90 44v96z" fill="url(#fb-ray)"/></g></g>
      <ellipse class="fb-shadow" cx="120" cy="288" rx="66" ry="7"/>
      <g class="fb-bot">
        <circle class="fb-halo" cx="120" cy="92" r="70" fill="url(#fb-halo)"/>
        <g class="fb-feet"><rect x="76" y="258" width="34" height="26" rx="11"/><rect x="130" y="258" width="34" height="26" rx="11"/></g>
        <g class="fb-arm fb-arm-l"><path d="M80 164q-30 8-32 40"/><circle cx="48" cy="207" r="9"/></g>
        <g class="fb-arm fb-arm-r"><path d="M160 164q30 8 32 40"/><circle cx="192" cy="207" r="9"/></g>
        <g clip-path="url(#fb-tower)"><rect x="60" y="126" width="120" height="140" fill="url(#fb-body)"/>
          <path d="M55 156l130-14v26L55 182zM55 208l130-14v28L55 236z" fill="url(#fb-green)"/></g>
        <path class="fb-edge" d="M82 128h76l18 126a8 8 0 0 1-8 9H72a8 8 0 0 1-8-9z"/>
        <rect class="fb-rail" x="66" y="120" width="108" height="12" rx="6"/>
        <rect class="fb-glass" x="78" y="62" width="84" height="60" rx="20"/>
        <g class="fb-eyes">${eye(102)}${eye(138)}</g>
        <g class="fb-dots"><circle cx="102" cy="92" r="6"/><circle cx="120" cy="92" r="6"/><circle cx="138" cy="92" r="6"/></g>
        <path class="fb-mouth" d="M107 109q13 7 28-2"/>
        <path class="fb-roof" d="M70 64q6-30 50-32 44 2 50 32z"/>
        <path class="fb-antenna" d="M120 32V12"/><circle class="fb-tip" cx="120" cy="10" r="6"/>
      </g>
      <g class="fb-zzz"><text x="170" y="62">z</text><text x="188" y="42">z</text><text x="208" y="20">z</text></g>
    </svg>`;
  }

  // mount(element, say): draws him; `say` shows a line (the quips). Returns { set(state), wake() }.
  function mount(el, say) {
    el.innerHTML = svg();
    el.setAttribute("role", "img");
    el.setAttribute("aria-label", "Farol");
    let base = "idle", sleeper = 0, dizzy = 0, clicks = [];
    const show = (state) => { el.dataset.state = state; };
    const rest = () => {
      clearTimeout(sleeper);
      if (base === "idle") sleeper = setTimeout(() => { if (el.isConnected && base === "idle") show("sleep"); }, 180000);
    };
    const bot = {
      set(state) { base = state; if (!dizzy) show(state); rest(); },
      wake() { if (el.dataset.state === "sleep") show(base); rest(); },
    };
    el.addEventListener("click", () => {
      bot.wake();
      const now = Date.now();
      clicks = clicks.filter((t) => now - t < 2500).concat(now);
      if (clicks.length < 5 || dizzy) return;
      clicks = [];
      show("dizzy"); say(pick(DIZZY));
      dizzy = setTimeout(() => { dizzy = 0; show(base); }, 3500);
    });
    bot.set("idle");
    return bot;
  }

  window.FarolBot = { mount, svg, quip: () => pick(QUIPS) };
})();
