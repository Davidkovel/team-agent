// O Farol, a personagem: o robô do Marco (o do widget). Os estados são só um atributo e o CSS (farol.css) anima-os:
// idle, listen, think, talk, sleep e dizzy.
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

  // o desenho é o dele, o robô do widget em cromado preto (widget/tools/farol_black.py): três poses, uma à vista
  const POSE = { idle: "idle", listen: "idle", talk: "idle", sleep: "idle", dizzy: "idle", think: "think", work: "work" };
  const art = () => `<div class="fb-figure">${["idle", "think", "work"].map((n) => `<img class="fb-${n}" src="assets/farol-${n}.png?v=1" alt="" draggable="false">`).join("")}
      <span class="fb-zzz"><b>z</b><b>z</b><b>z</b></span></div>`;

  // mount(element, say): draws him; `say` shows a line (the quips). Returns { set(state), wake() }.
  function mount(el, say) {
    el.innerHTML = art();
    el.dataset.pose = "idle";
    el.setAttribute("role", "img");
    el.setAttribute("aria-label", "Farol");
    let base = "idle", sleeper = 0, dizzy = 0, clicks = [];
    const show = (state) => { el.dataset.state = state; el.dataset.pose = POSE[state] || "idle"; };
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

  window.FarolBot = { mount, quip: () => pick(QUIPS) };
})();
