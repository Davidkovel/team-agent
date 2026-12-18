# Agente AMG (team-agent) — notes for Claude

Read this after a `git clone` or `git pull`. The goal on every PC is the same: the widget is open, its own Hub runs and syncs with the others.

## The team setup

- Three people: `owner` (shown as Kovel), `mark` (Marco), `david` (David). Windows PCs, all in the same **Radmin VPN** network.
- **Host = Kovel's PC**, Radmin IP `26.68.80.191`. The Hub (backend, port 8000) lives only there. Radmin IPs: Marco `26.244.76.112`, David `26.245.177.206`.
- The team key (`-Key`) is a secret: ask the person for it, never write it into the repo.
- **A member PC does not need the key** (2 Oct, David's PC was set up this way). `local_or_team_key`
  (`backend/app/routers/local.py`) lets a widget in by the key **or** by `only_local`, and the host's
  `WIDGET_NETWORKS=26.0.0.0/8` trusts the whole Radmin network. So when nobody remembers the key, write
  `~/.team-agent/widget.json` by hand — `{"hub_url": "http://26.68.80.191:8000", "user": "David"}`, no `key` —
  and run `.\scripts\iniciar.ps1`: the person shows online. With no key the widget also never starts a Hub of
  its own (`is_local` is false), so there is no second Hub to confuse things. The key is still needed on the
  host — it is what makes its Hub listen on `0.0.0.0` — and for a widget outside the Radmin network.

## No host: every PC runs its own Hub (since 4 Oct)

Kovel's PC used to be the host and had to be on for anyone to open the Hub. Not any more:

- On every PC the widget starts a Hub on `127.0.0.1:8000` with its own `~/.team-agent/hub.db` (`SYNC=1`, listening on `0.0.0.0`).
  A `hub_url` in `widget.json` that points at a `26.x` address is from the old setup and is ignored.
- `backend/app/sync.py`: every 5 s each Hub calls the other two Radmin IPs (`team_ip_users`) on `/api/sync/exchange` and they
  trade the rows that changed (`sync_log`; newest change to a row wins; deletes travel too). A PC that was off catches up when
  it meets any other PC; a task sent meanwhile rings in its widget then.
- New ids are `time * 4 + computer number` (owner 0, mark 1, david 2), so they never collide and still sort by age.
- Kovel's database is the team's (`origin` in `sync_meta`). A PC that never synced takes it whole the first time the two
  meet and drops its own local data. Until then its Hub is a separate, empty one.
- Sign-in: on each PC `127.0.0.1` is the person whose Radmin IP that PC has. Online/offline of the others is not synced.
- Only one of two PCs needs to accept connections for them to sync. Kovel's has the firewall rule; `iniciar.ps1` adds it on
  the others when run as administrator (needed only for Marco and David to sync with each other while Kovel is off).
- After a `git pull`: `.\scripts\iniciar.ps1`, and if a Hub from before is still running, stop that `uvicorn` first.
- The company library (`library/`) is files in git, not the database: it travels by commit, not by sync.

## Phone

No phone app of our own: `backend/app/push.py` sends every notification (`services.notify`) to the person's topic on
ntfy.sh, and the phone follows it in the ntfy app (bell → «Telemóvel» in the Hub shows the topic). Only the Hub where the
notification is made sends it. The phone cannot open the Hub: it is not in Radmin, and the Hub is not put on the internet.
`NTFY_URL=` (empty) switches it off.

**The AMG app's own notifications** (`backend/app/webpush.py`, `frontend/sw.js`): Web Push to the app added to the iPhone's home screen
(iOS 16.4+), which shows the app's name and icon and the task, unlike ntfy. Browsers only allow it over https, so the PC the phone opens
needs `tailscale serve --bg 8000` (after HTTPS is enabled for the tailnet in the admin console, DNS) and the phone must open
`https://<pc>.<tailnet>.ts.net`, add it to the home screen and tap «Ativar as notificações da app» (Mais, Notificações no telemóvel).
Subscriptions and the VAPID key live in `~/.team-agent/` (`webpush.json`, `vapid-private.pem`), never in the database: a phone belongs to
one Hub, which sends what is made on it and what arrives by sync. Needs `pywebpush` (in requirements); without it the Hub runs as before.
Whoever creates a task for themselves gets it on the phone too (not in the bell or the widget).

**The app works with the PC off (3 Nov, David: «quero mexer no meu widget mesmo com o PC desligado»).** On the phone `sw.js`
always runs (registered by `app.js`, https only): it keeps the page, its files (every page's, fetched once per version,
`LAZY_FILES` in `ui.js`) and the last answer of each `GET /api/…`. When the PC does not answer (6 s for the page, 9 s for a read),
the app opens from that, each read gets its kept copy marked `X-AMG-Offline`, and a pill «Sem PC · dados das HH:MM» shows.
Writes then go into a queue on the phone (`localStorage` `amg-outbox`, `queueWrite`) answered `{ok, queued}`; the first live
answer sends them oldest first (`flushOutbox`: 4xx dropped, 5xx/no network waits). Pages only show data they had seen before;
agents, Claude and anything that runs on the PC still need it on. `/api/auth`, streams and blobs are never served old.

**Claude no telemóvel (`#/claude`, 4 nov, David: «trabalhar no meu telemóvel como se fosse no computador»).** Uma conversa é uma tarefa com `agent_role="conversa"` (`routers/conversas.py`): nunca vai por sync, nem para a Memória da equipa, nem para o quadro (`sync._private`). O que foi dito lá encontra-se com `python3 scripts/lembrar.py <palavras>`. Guia: `docs/nuvem.md`, secção «Claude no telemóvel».

**A palavra «telemóvel» (5 nov, David: «só precisarem de escrever tipo uma palavra»).** Em qualquer PC da equipa, um pedido só com essa palavra segue a skill `library/skills/telemovel` (forçado em `scripts/claude_contexto.py`): `scripts/nuvem/tudo.py` liga o que falta, o Claude testa com mensagens reais e conta à pessoa o que foi feito. Guia: `docs/nuvem.md`.

**O Hub na nuvem para o Marco e o Kovel (3 nov, David: «se eles te perguntarem o que precisam de fazer, instala tu por
eles»).** Cada sócio tem o seu servidor grátis da Oracle com um Hub ligado 24 h, para a app do telemóvel funcionar com o PC
desligado. O do David já corre; a nuvem dele é só dele (`HUB_USER=david`). Quando o Marco ou o Kovel perguntarem («quero o Hub
no telemóvel com o PC desligado», «o que preciso para a nuvem»), o Claude do PC deles faz tudo o que der e só lhes pede o que
só eles podem fazer. Guia completo: `docs/nuvem.md`, secção «Marco e Kovel».
- **O Claude faz**: `git pull`; confirma a Tailscale no PC (`tailscale status`; se faltar, `winget install Tailscale.Tailscale`)
  e que o telemóvel aparece lá; corre `python scripts\nuvem\preparar.py` (confere Tailscale, HTTPS e telemóvel e diz o que falta;
  login, número no sync 4/5 e a ligação à nuvem do David saem sozinhos) e deixa o texto do cloud-init copiado; no fim corre
  `python scripts\nuvem\preparar.py verificar` e dá-lhes o endereço que ele disser.
- **Só a pessoa faz** (pedir um passo de cada vez, com o link): entrar na Tailscale no PC e no telemóvel com a mesma conta;
  criar a conta Oracle (oracle.com/cloud/free, pede cartão só para confirmar, o Always Free não cobra); gerar a chave da
  Tailscale (login.tailscale.com/admin/settings/keys → Generate auth key) e colá-la quando o `preparar.py` pedir; ligar o HTTPS
  (login.tailscale.com/admin/dns → HTTPS Certificates → Enable); na Oracle,
  Create instance (Ubuntu 24.04, Ampere A1, colar o texto em «Paste cloud-init script»); no telemóvel, abrir o endereço no
  Safari e Adicionar ao ecrã principal; o login do Claude (`python scripts\nuvem\preparar.py claude`), que não é opcional: a
  instalação passa o token de agente da pessoa para a nuvem, o agente do PC dela deixa de entrar e sem o login as tarefas falham.
- Nunca pedir passwords nem o cartão: a pessoa escreve-os ela mesma no site.

**Uma memória só no Mac, na nuvem e no telemóvel (4 nov, David: «quero tudo interligado... o telemóvel tenha a memória do
PC e o PC a do telemóvel»; o Windows dele já não conta, o Mac é o principal).** O Hub, a Memória, as tarefas e os projetos já
iam por sync. O que faltava, e já está:
- **As conversas do Claude do Mac vão para a nuvem** (`backend/app/recall_share.py`): de 10 em 10 min cada Hub manda o texto
  das suas conversas (`~/.claude/projects`, sem o que as ferramentas devolvem) aos Hubs dos outros computadores da própria pessoa,
  que as guardam em `~/.team-agent/recall-peers/<computador>/`; a ferramenta `recall` dos agentes procura lá também (os
  resultados dizem «· Mac»). Só entre computadores da mesma Tailscale (100.64.0.0/10, fd7a:115c:a1e0::/48), com a chave e nunca
  pelo Funnel; não entra na base de dados, por isso nunca chega aos Hubs dos sócios. `RECALL_SHARE=0` no `backend/.env` desliga.
- **O briefing de cada tarefa** traz o que a pessoa fez nas suas janelas do Claude nos últimos 4 dias, em qualquer computador
  (`claude` no `crew.briefing`, da `claude_sessions` que já ia por sync).
- **Cada janela nova do Claude no Mac** ouve o que aconteceu nos últimos 2 dias, também pelo telemóvel e pelos agentes da nuvem
  (`news_text` no `claude_contexto.py`, `GET /api/local/news`).
- **Os agentes da nuvem atualizam-se sozinhos**: um agente parado cujo código mudou (o `git pull` do Hub) sai e o systemd
  arranca o novo (`_leave_if_updated` no `agent.py`; só onde há systemd, `INVOCATION_ID`). Já não é preciso reiniciá-los à mão.

**Phone sign-in through Tailscale (6 Oct, David's iPhone).** Behind `tailscale serve` the Hub sees the *phone's* own tailnet
address (100.x and its fd7a:… IPv6), not 127.0.0.1, so the phone got the password page. Fix per PC: put the phone's two
addresses in `backend/.env` → `IP_USERS=<phone 100.x>=david,<phone fd7a:…>=david` (`tailscale ip -4 <phone>` / `-6`), then
restart the Hub. `auth.py` also treats this PC's own addresses as its person (for requests the proxy makes from the PC itself).
Setting it up on a PC: `winget install Tailscale.Tailscale`, sign in on PC and phone with the same account, enable HTTPS in
the admin console (DNS → HTTPS Certificates), then `tailscale serve --bg 8000`; the address is `https://<pc>.<tailnet>.ts.net`.

## E-mails: do Radar à resposta (3 nov)

`#/emails` (`frontend/hub/emails.js`, `backend/app/mail.py`, `routers/emails.py`). A linha: Radar > «Enviar e-mails» > rascunhos > aprovação de uma pessoa > envio gradual > resposta detetada > notificação > decisão (PDF, condições, ignorar). O CRM atualiza-se sozinho.

- **Nada sai sem um clique.** Saem em dias úteis, 9h às 18h, 3 a 5 minutos entre cada um, com limite diário. REMOVER é definitivo. Respostas às empresas saem logo.
- **A palavra-passe da conta nunca passa pelo sync:** fica em `~/.team-agent/mail-account.json` (0600) só no Hub que envia, a nuvem. O formulário de qualquer Hub reencaminha para lá. Nunca a escrevas por ninguém: quem a tem escreve-a no formulário.
- **«Visto» é visto por nós.** Saber se o cliente abriu exigia um píxel escondido, mau para a entrega e para a lei: não usamos.
- **A conta é o Gmail da Ten Fold** (`tenfoldagency11@gmail.com`, 13 nov): liga-se no formulário de `#/emails` com uma palavra-passe de app do Google (verificação em 2 passos ligada), escrita pelo David.
- **E-mails que chegam sem lhes termos escrito** (13 nov, David: «avisar quando foi efetuada uma compra… responder aos clientes»): uma venda (Etsy, Shopify, Stripe, PayPal..., `SALE_FROM` + `SALE_WORDS`) fica «Compra» e toca `mail_sale`; uma newsletter ou um no-reply fica calado em Recebidos; uma pessoa toca e o Marketing (joker) recebe a tarefa de escrever a resposta (`answer_task`), que sai por `send_emails`, por isso só depois de um sim. Uma resposta a um e-mail do Radar continua a pedir a decisão (PDF, condições, ignorar).
- **Agentes:** o `send_emails` usa a fila do Hub quando a conta está ligada. Depois de atualizar o código, os agentes da nuvem precisam de um reinício.
- **Testar:** nunca com dados falsos no Hub real, a Base sincroniza. Usa um Hub à parte com `HOME` e `DATABASE_URL` temporários e `SYNC=false`. `backend/tests/test_mail.py` usa SMTP e IMAP falsos.

## Keep the Hub's Memória up to date (always)

Marco asked (6 Oct): everything we change in the widget or the Hub must also be written into the Hub's **Memória**
(Sistema > Memória), so the team, and every Team AI run that reads it before a task, knows the current state.
After a change that matters (a new behaviour, a decision, a rule, something that must never come back):

```powershell
.\.venv\Scripts\python scripts\memoria.py WIDGET "Vídeos no widget" "O que é verdade agora e porquê, em 2-4 frases."
.\.venv\Scripts\python scripts\memoria.py --list
```

Same title = the note is rewritten, not repeated: keep one note per subject with the current state, not a diary.
Categories in use: REGRAS, HUB, WIDGET, TELEMÓVEL, DESIGN. Team notes go to every PC by sync and into every task's
prompt, so keep them short, in Portuguese, and without secrets, IPs or keys.

## Claude na equipa: modelos, subagentes e budget

Vale para os Claudes do Kovel, do Marco e do David. Responde sempre em português de Portugal.

- **«Continua», «faz o que estavas a fazer», «vou de novo fazer aquilo»** (Marco, 14 out: «tu já devias ir ver no widget
  aquilo que foi feito»): antes de responder ou perguntar, corre `.venv\Scripts\python scripts\continuar.py` aqui no team-agent.
  Mostra as tuas janelas do Claude do último dia (vêm do Escritório, `/api/office`) e, de cada uma, lê o histórico deste PC: o que
  a pessoa pediu (também o que mandou enquanto a janela trabalhava), o que o Claude disse no fim, os últimos passos, o que foi
  cortado a meio e o que ficou por commitar. `continuar.py <início do id>` mostra uma janela em detalhe. Segue sozinho a partir
  daí. No Escritório, cada janela tua acabada tem **«Continuar»**, que copia um prompt pronto a colar numa janela nova.

- **Planos partilhados** (23 out, David: «acabo os tokens, entra um parceiro no escritório e continua»): um trabalho grande
  vira um plano em passos com `scripts/plano.py` (`novo`, `ver`, `estou`, `feito`, `passo`, `nota`, `fechar`; skill
  `plano-partilhado`). Tabela `plans` (versão 19, vai por sync), `routers/plans.py`, e no Escritório em **Missões › Planos**
  (`planCard` no `crew-board.js`): qualquer sócio vê os passos e as notas, marca, acrescenta e carrega «Continuar». Cada
  janela nova do Claude ouve dos planos abertos ao arrancar (`plans_text` no `claude_contexto.py`, `/api/local/plans`).
- **O modelo certo para cada trabalho:** Haiku para pesquisar e procurar; Sonnet para rotina (textos, revisões, mudanças simples); Opus para decidir, desenhar e problemas difíceis.
- **Subagentes só para trabalho grande ou em paralelo:** pesquisas largas, varrer muitos ficheiros, rever antes do push. Cada um começa do zero e gasta do limite do plano (5 h e semana): em paralelo fica mais rápido, não mais barato. Para uma coisa pequena, faz tu. Diz à pessoa quando lanças um e porquê.
- **Limite do plano quase no fim** (sessão de 5 h acima de ~75%): nada de subagentes em paralelo, os que forem precisos em Haiku ou Sonnet, e acabar e fazer commit do que está a meio.
- **Agentes da equipa** em `.claude/agents/`: `pesquisador` (Haiku), `explorador` (Haiku, só lê), `revisor-hub` (Sonnet, antes do push), `designer-hub` (Sonnet), `marketing` (Sonnet, BareDesk e escolas).
- **Várias sessões no mesmo PC:** ver as outras (ListAgents) antes de mexer em ficheiros partilhados e combinar por mensagem; nunca deixar commits por enviar; o merge ou o reset do trabalho de outra sessão é a pessoa que decide.

- **A equipa da Empresa AMG** (`backend/app/crew.py`): uma tarefa pode ir para um departamento (`crew`: batman, lucius, riddler, catwoman, joker, alfred, robin, gordon). **Desde 23 out os ids são só chaves internas**: o que se mostra e o que o modelo lê é o departamento (Desenvolvimento DEV, Engenharia ENG, Pesquisa PES, Design DSG, Marketing MKT, Revisão REV, Testes QA, Operações OPS, e na Sala de Trading Macro MAC e Análise técnica TEC), com um monograma. Marco: «acaba com a criançada… uma pessoa da empresa olha e não sabe para que servem». **A cave, os bonecos e as câmaras ficam** (23 out, o Marco rejeitou uma versão sem eles: «volta a fazer o que estava antes, como um joguinho, só mais profissional»): cada boneco mostra o nome do departamento, o código (`code` no `CREW` do `crew.js`) onde não cabe o nome, e o nome da personagem fica só como alcunha (`full`). O agente automático corre-a nessa personagem, sempre na mesma conversa do Claude, com o briefing do Hub; cada tarefa acabada vira uma nota TAREFAS na Memória. Mudar uma personagem = `CREW` no `crew.py` e no `frontend/hub/crew.js`.
- **Tarefas para o escritório num toque** (9 out): «Mandar para o escritório» na linha da tarefa, na janela da tarefa
  (`sendToOffice` no `pages.js`) e no cartão «Tarefa para ti»; «Escolher o agente» fica em segundo plano. Uma tarefa mandada a
  alguém aparece num cartão no topo de qualquer página e acende o número do «Tarefas» da barra (`taskNews` no `shell.js`, a partir
  dos avisos `task_new` dirigidos e por ler; `setBadge` no `app.js`).
- **O agente espera pelo limite do Claude** (9 out, `limit_reset` no `agent/team_agent/core/agent.py`): uma tarefa parada pelo fim do
  plano volta a ASSIGNED com «À espera do limite do Claude: recomeça às HH:MM» e o agente não pega em mais nada até essa hora; o
  Hub aceita ASSIGNED vindo do agente. O agente automático do Marco está ligado desde 9 out (`agent/.env`, arranque com o Windows
  por `scripts/autostart.py install agent`).
- **O escritório distribui sozinho** (8 out, pedido do Marco): uma tarefa para a IA sem `crew` recebe-o no Hub (`crew.sector_of`: palavras do título e da descrição → papel → Gordon), tanto ao criar (`POST /api/tasks`) como ao entregar uma que já existe (`POST /api/tasks/{id}/assign-ai`, com `crew` vazio). O agente corre uma tarefa de cada vez, por isso ocupado = fila, não outra personagem. `POST /api/tasks/route` diz quem a leva e quantas tem à frente; `GET /api/tasks/crew` dá a lista. As palavras (`WORDS`, `ROLE_CREW`) estão no `crew.py` **e** no `crew.js`: mudar nos dois. A janela de mandar tarefas é o compositor do `pages.js` (`newTask`, `assignToAI`, estilos `.cmp` no `design.css`): Escritório ou Pessoa, os oito agentes, e a linha «Vai para…» pedida ao Hub enquanto se escreve.
- **A empresa de agentes:** o rumo do Agente AMG está em `docs/empresa-amg.md` (visão de Deus, departamentos, fases 2D → controlo → 3D). Lê-o antes de construir algo grande.
- **Regras de peso:** o Hub guarda o estado e não cada passo; o widget só mostra resumos e só anima quando algo muda; cada secção da central carrega só quando se entra nela. Limites parados: widget e Hub abaixo de 1% de CPU, central aberta abaixo de 3%. Mede antes do push: se pesar, não entra.

### Detalhe das funcionalidades

As notas longas (Empresa AMG, Cérebro, Jarvis/Farol, Mensagens, Skills, Fábrica Etsy, Mercados, Sala de Trading, Radar, etc.) estão em `docs/NOTAS-DETALHE.md`. **Não ler o ficheiro todo**: `grep -n '^### ' docs/NOTAS-DETALHE.md` e ler só a secção do pedido.


### Testar uma mudança no Hub

1. Copiar os dados com a API de backup do SQLite (`sqlite3.connect(origem).backup(destino)`): copiar o `hub.db` com o Hub a correr dá "database disk image is malformed".
2. Hub de teste, a partir de `backend/`: `DATABASE_URL=sqlite+aiosqlite:///<cópia> REDIS_URL= SYNC=0 ..\.venv\Scripts\python -m uvicorn app.main:app --port 8010` (com `FRONTEND_DIR=<cópia do frontend>` para não mostrar trabalho a meio no Hub verdadeiro).
3. PC: Chrome headless com `--window-size=1500,1200 --screenshot=<png> "http://127.0.0.1:8010/#login=<token>&to=/tarefas"`; o token vem de `POST /api/auth/auto`.
4. Telemóvel: uma página de teste com `<iframe src="/?phone=1#/home" width="393">` (o headless não fica mais estreito do que ~490 px, e o `#login=` apaga o `?phone=1`).
5. No fim: apagar as páginas de teste e parar o Hub da 8010.
6. Para mais do que uma captura (clicar, passar o rato, um telemóvel a sério, os pedidos que o Hub recusou, os erros da página e quanto
   ela gasta do PC): `scripts/ver_hub.py passos.json`, um Chrome sem janela guiado por uma lista de passos (o cabeçalho do ficheiro diz quais).

### Publicar

1. O frontend mudou: subir o `?v=hubN` no `frontend/index.html`.
2. `git add` só dos teus ficheiros, commit em português, `git fetch` + `git rebase origin/main` + `git push`.
3. O backend mudou: reiniciar o Hub deste PC (parar o `uvicorn ... --port 8000` e o widget, correr `Abrir AMG.cmd`); os outros PCs reiniciam sozinhos quando fazem pull.
4. Quando o `GET /api/version` muda, os telemóveis recarregam sozinhos em até 15 s.
5. Escrever o que mudou na Memória do Hub (`scripts/memoria.py`, acima).

The sections below were written for the old host setup; where they disagree with this one, this one is right.


## Make it work

```powershell
git pull
# once per PC (the host runs it in an administrator PowerShell, without -HostIp):
.\scripts\configurar_widget.ps1 -Key <team key> -User Marco -HostIp 26.68.80.191
# every time, also after a git pull:
.\scripts\iniciar.ps1
```

`iniciar.ps1` creates `.venv` if missing, installs backend + widget requirements, closes an old widget and opens the new one with `pythonw` (no console; it survives closing the terminal).

**On a Mac** (`mac/`): `mac/build.sh` builds `Agente AMG.app` (the star in the menu bar plus the Hub in its own window),
installs it in `/Applications` and copies `mac/widget_mac.py` to `~/.team-agent/mac/`. That launcher runs the same
`widget/` from its own clone in `~/.team-agent/mac/team-agent` (with a `venv` there) and patches only what differs on
macOS: no Dock icon, no screen sampling, the star toggles the panel, and every widget window follows you to every
desktop (Space) and over full-screen apps. Like every PC, the Mac runs its own Hub on `127.0.0.1:8000` (the widget
starts it, `~/.team-agent/hub.db`), signs in as the `user` of `widget.json`, is sync
node 3, and trades changes over Tailscale with the Hubs in `widget.json`'s `"sync_peers": "100.x.x.x:8000"` (no Radmin).
Mac-only fixes go in `widget_mac.py`, not in `widget/`.

## How it fits together

- `configurar_widget.ps1` writes `~/.team-agent/widget.json` (`key`, `user`, and `hub_url` when `-HostIp` is given). `TEAM_HUB_URL`, `TEAM_KEY`, `TEAM_WIDGET_USER` override it.
- On the host the widget starts the Hub itself when nothing answers on port 8000 (`widget/team_widget/hub.py`, `start_local_server`). It binds `0.0.0.0` only when a team key is set, otherwise `127.0.0.1`. Its database is `~/.team-agent/hub.db`, not `backend/dev.db`.
- That Hub runs with `backend/` as working directory, so it still reads `backend/.env` (not in git). On the host it holds `IP_USERS=127.0.0.1=owner,::1=owner,26.244.76.112=mark` and `WIDGET_NETWORKS=26.0.0.0/8`.
- **Hub sign-in needs no password for the team.** The three Radmin IPs are built in (`team_ip_users` in `config.py`:
  owner, mark, david) and `IP_USERS` from `.env` goes on top (adds a computer or moves one to another person). Until 3 Oct
  David's IP was only meant to be added by hand to the host's `.env`, it never was, and his browser kept getting the
  password page. A new teammate = one more `ip=login` in `team_ip_users`, then the host pulls and restarts the Hub.
- Online status comes from the widget pinging `/api/local/presence` with the `X-Team-Key` header. The agent (`agent/`, token in `agent/.env`) is optional for being online.
- An agent token is tied to one database: a token issued against `backend/dev.db` is rejected by the widget-started Hub (`hub.db`) with `HTTPStatusError`.

## Someone is not online — check in this order

1. Same Radmin network? Each side must see the other in the Radmin VPN window. Ping can fail even when it works (Windows blocks ICMP), so test `http://26.68.80.191:8000/api/hub/companies` instead: 401 means the Hub answers.
2. Host: `netstat -ano | findstr :8000` must show `0.0.0.0:8000`. `127.0.0.1:8000` means the Hub started without the team key: run `configurar_widget.ps1` on the host again, then `iniciar.ps1`.
3. Host firewall: rule "Agente AMG Hub" must exist (TCP 8000, remote `26.0.0.0/8`). The broad `python.exe` allow rules that Windows creates stay disabled: the host has a public IP on its network adapter and those rules open the Hub to the internet.
4. David's Mac (no Radmin): the PCs reach it only through its Funnel (`sync_relays`), which always needs the team key. Its
   `~/.team-agent/widget.json` must have `"key"`; without it the Mac turns every PC away and nobody sees anybody (30 Oct).
   After adding it, restart the widget (it starts the Hub with `TEAM_KEY`).
5. After editing `backend/.env`, the Hub must be restarted: stop the `uvicorn app.main:app` process, then `iniciar.ps1`. If it was started from an administrator window, only an administrator can stop it.

## The Team AI Hub (what is where)

Four different things, never mixed: a **User** (person), their **Local Team Agent** (`agent/`, a background process, one per
person), an **AgentSession** (one run of Claude by that agent: a task, a question from the Hub, a weekly report) and a
**Subagent** (research / coding / testing / review, spawned inside a session). The Qt widget (`widget/`) is only the
control surface of the agent; it is not the agent.

- **Database changes**: only through `backend/app/migrate.py`. Add the column or table to `models.py`, bump `SCHEMA_VERSION`;
  on start the Hub creates what is missing, never drops anything, and copies a SQLite database to `hub.db.bak-<date>` before
  changing it. New columns must be nullable or have a plain default.
- **API** (`backend/app/routers/`): `agents.py` (agents, sessions, subagents, and the agent's reports), `work.py` (projects,
  memory, expenses, notifications, attention, search, company overview), `analytics.py`, `ai.py` (questions and the weekly
  report), `tasks.py` (board, edit, assign to AI).
- **No AI in the Hub**: the Hub holds no API key. A question (`/api/ai/ask`) is queued for the asker's own agent, which runs
  Claude on the data the Hub gathered and posts the answer back. No agent connected = no answer, and the UI says so.
- **Where numbers come from**: every figure is `live`, `calculated`, `estimated` (cost is always the SDK's estimate) or
  `not_connected`. A missing source is shown as missing, never as zero. Do not add demo data.
- **Uma página nova ou mexida segue `docs/hub-paginas.md`** (21 out, o Hub todo arrumado a pedido do Marco: «muito organizado, como uma obra de arte, funcional a sério»; a skill `hub-pagina` da biblioteca aparece sozinha nesses pedidos). A barra tem cinco secções numeradas (`SECTIONS` e `NAV` no `app.js`: 01 Comando, 02 Agentes, 03 Negócios, 04 Trading, 05 Sistema); o Ctrl+K (`allCommands` no `shell.js`) e o «Mais» do telemóvel (`openMore` no `mobile.js`) leem a mesma lista, e o `ui.head` põe a secção por cima de cada título. Cabeçalho sempre `ui.head`, nada de cabeçalhos dentro de cartões.
- **Frontend** (`frontend/`, no build step): `hub/design.css` is the design system (tokens + components), `hub/ui.js` the
  components and `t()` (Portuguese text is its own key; another language is one more dictionary in `I18N`), `hub/home.js` the
  widget grid, `hub/pages.js` the pages, `hub/shell.js` notifications, Ctrl+K and the Team AI. `app.js` and `styles.css` are
  the older pages (company library, media player, code feed, week). After changing any of them, bump `?v=` in `index.html`.
- **Agent** (`agent/team_agent/`): `providers/claude_sdk.py` runs the SDK with only our tools, `strict_mcp_config` (the
  account's connectors are not loaded) and background tasks off; `core/session.py` reports the run to the Hub.
  `TEAM_AGENT_SUBAGENTS=0` switches subagents off.

To try changes without touching the real Hub: a second server on another port with its own database, from `backend/`:
`DATABASE_URL=sqlite+aiosqlite:///C:/tmp/dev.db REDIS_URL= ..\.venv\Scripts\python -m uvicorn app.main:app --port 8010`.

## Working on the code

- Tests: `cd backend; ..\.venv\Scripts\python -m pytest -q` and the same in `agent`; the widget's Qt-free parts with
  `cd widget; ..\.venv\Scripts\python -m pytest tests -q`.
- Commit and push straight to `main`.
- Never commit `.env`, `widget.json`, tokens or the team key.
