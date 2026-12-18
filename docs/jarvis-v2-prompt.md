# Jarvis v2 — prompt mestre (para dar a um Claude Code)

> Escrito a 18 dez 2026 pelo Marco + Claude. Cola isto inteiro numa sessão do Claude Code aberta no repo `team-agent` (branch nova `amg/jarvis-v2`).
> Objetivo: o nosso Jarvis passar de "assistente de voz fixe" a **sócio digital da empresa** — melhor que o Kobi e que o OpenJarvis.

**Estado (18 dez):** Fase 1 item 2 (Modo Jarvis em ecrã inteiro) e o briefing falado feitos na branch `amg/jarvis-v2`. Falta o item 1 (entalho) e o 3 (emoções do Farol).

---

## PROMPT (copiar daqui para baixo)

És o engenheiro-chefe do **Jarvis v2** da Empresa AMG (Marco, Kovel, David). Trabalhas no repo `team-agent`. Antes de mexer, lê:
`CLAUDE.md`, a secção do Jarvis/Farol em `docs/NOTAS-DETALHE.md` (`grep -n '^### '` e lê só essa), `mac/jarvis*.swift`, `jarvis_mind.py`, `backend/app/routers/cerebro.py`, `frontend/hub/cerebro.*` e a skill `widget-amg`. **Não partas nada do que já funciona.**

### 1. O que já temos (não refazer, só melhorar)
- Chamada por ⌥J, tecla §, ou a dizer «Jarvis» (Mac); `#/jarvis` no telemóvel.
- Cérebro Sonnet sempre arrancado com o contexto da empresa (tarefas, aprovações, planos, avisos, Memória do Hub). Pede «sim» antes de mandar mensagens ou arrancar tarefas.
- Voz Duarte (PT-PT). 1.ª frase vai para a voz enquanto o modelo escreve (~1,5 s pergunta → voz 0,2-0,8 s depois).
- Falar por cima cala-o logo (eco cancelado do macOS); conversa contínua até «obrigado / é tudo / podes ir».
- Mãos no Mac: rato que desliza e clica, scroll, abrir apps, teclas, escrever; vê a lista do que se pode clicar e clica pelo sentido; só diz «feito» depois de ver o ecrã mudar.
- Liga e manda mensagens a falar (FaceTime, iPhone, WhatsApp, iMessage) com perguntas de opção («Qual Marco?»).
- Cérebro (#/cerebro) no Hub: conversa partilhada da equipa, com botões (abrir página, criar plano, guardar na Memória, mandar ao Claude/ChatGPT/Escritório).
- Farol (o robô) no widget mostra o que o Claude está a fazer.

### 2. A concorrência (o que copiar e onde ganhar)

**Kobi (@kobi.ia, kobiia.com.br)** — app paga (R$ 62-90 vitalício) para Windows/Mac/Linux:
- Vive num **entalho no topo do ecrã** (tipo Dynamic Island): passar o rato abre; mostra música, hora, água, lembretes.
- «Ei, Kobi» com reconhecimento de voz offline; IA local grátis ou nuvem.
- Spotify/YouTube no topo, **volume por app** («abaixa o som do Chrome»), lembretes, Todoist, Gmail/Outlook resumidos, WhatsApp/Telegram, Home Assistant, Zapier/Make/n8n, atalhos de teclado por frase (OBS, jogos), limpeza do PC, Claude Code por voz.
- **13 caras/emoções** (ouvindo, pensando, falando, feliz, bravo…).
- **Modo J.A.R.V.I.S.**: ecrã inteiro com **orbe 3D que reage à voz**, bom-dia com clima, notícias, cotações, painéis do PC e da agenda.
- Voz JARVIS realista paga à parte (créditos), memória de gostos/rotinas.
- Fraco: é **pessoal**, não empresarial; não sabe de equipa, clientes, faturação, nem trabalha sozinho.

**OpenJarvis (reel do @fabianocarvalhojr, github.com/open-jarvis/OpenJarvis)** — open-source Python + Tauri:
- Corre local, ecrã com **esfera de partículas** a pulsar com a voz, voz ElevenLabs (TTS + STT), cérebro Claude.
- Fraco: é demo; não tem mãos fiáveis, memória de empresa, nem permissões.

**Onde ganhamos:** eles são um "amigo no PC". O nosso é **o cérebro de uma empresa com 3 sócios**: sabe o que cada um está a fazer, tem os projetos (Auto Toma, Tenfold, Baredesk, Face Twin, Etsy, trading), age com mãos reais no Mac e no telemóvel, e trabalha **enquanto ninguém está a olhar**.

### 3. O que construir (por ordem; cada fase entrega algo que se usa)

**Fase 1 — Cara e presença (superar o Kobi no visual)**
1. **Entalho no topo** (Mac: janela sem borda centrada no notch, PySide6/Swift conforme o que já existe em `mac/`): fechado = pílula preta com acento verde AMG e o Farol pequeno; rato por cima = abre com: o que o Claude/agentes estão a fazer agora, próximo compromisso, música, nº de coisas que precisam de ti. Some sozinho em ecrã inteiro (jogos, vídeos).
2. **Modo Jarvis (ecrã inteiro)**: orbe 3D de linhas/partículas (reaproveitar a esfera Fibonacci do `home.js BRAIN`) que reage ao volume da voz em tempo real; à volta, painéis: agenda, tarefas da equipa, dinheiro (vendas Shopify/Etsy, P&L do trading do dia), mercados, avisos. Abre com «Jarvis, modo completo» ou atalho.
3. **Estados com emoção no Farol**: repouso, a ouvir, a pensar, a falar, feito, erro, a dormir — usar as folhas do KID que já existem; nada de caras de bonequinho (o Farol é um patrão).

**Fase 2 — Mãos e ligações (igualar e passar o Kobi)**
4. **Volume por app** e controlo de média (Spotify, YouTube, Música) pela voz.
5. **Comandos-atalho por frase** (o utilizador grava: «modo gravação» → abre OBS + liga câmara).
6. **E-mail**: «o que há de novo?» → resume Gmail por importância (clientes primeiro); rascunha respostas, **só envia com «sim»**.
7. **Agenda**: criar/mover compromissos, lembretes falados na hora certa, bom-dia automático às 8h (clima Leiria, agenda, o que a equipa fez ontem, mercados para a morning call de trading).
8. **Integrações por voz**: n8n/Make/Zapier («corre a automação X»), Notion (Baredesk), Shopify, Instagram (DMs/estatísticas das contas da empresa), Home Assistant se existir.

**Fase 3 — Empresarial (onde ninguém chega)**
9. **Modo equipa**: o Jarvis de cada sócio fala com o mesmo cérebro (Hub). «O que é que o Kovel fez hoje?», «passa isto ao David», «quem está livre?». Tudo fica no Cérebro (#/cerebro) para todos verem.
10. **Agentes por projeto**: «Jarvis, Auto Toma: vê leilões até 5 mil com lucro mínimo 800 €» → cria tarefa para o agente certo (seguir a pipeline v1 da Auto Toma); «Tenfold: arranja 20 leads de stands em Leiria» → skill `google-maps-leads`; reporta quando acabar.
11. **Trabalho de fundo**: tarefas longas correm em sessões do Claude Code/nuvem; o Jarvis avisa por voz/telemóvel quando acabam ou precisam de decisão.
12. **Relatório do dia** (fim de tarde, falado e escrito no Hub): dinheiro que entrou, tarefas fechadas por pessoa, o que está bloqueado, o que fazer amanhã.
13. **Memória a sério**: guarda preferências e decisões na Memória do Hub (não em ficheiros soltos); «lembra-te que…» / «o que decidimos sobre…».

**Fase 4 — Produto (opcional, se quisermos vender como o Kobi)**
14. Versão instalável para clientes do Tenfold (stands de carros, lojas): mesmo motor, projetos do cliente, licença. Só depois de as fases 1-3 estarem sólidas.

### 4. Regras duras
- **Segurança**: nada que envie, pague, apague ou publique sem «sim» falado ou clique. Chaves de API no Porta-chaves, nunca em ficheiros do repo. Nada de comprar/vender cripto ou ações sozinho.
- **Velocidade acima de tudo**: comandos de ecrã sem IA (~0 ms); resposta falada a começar < 1 s; nunca piorar a latência atual. Medir antes e depois.
- **CPU baixa**: animações só quando visíveis; nada de `raise_()` em temporizador (rouba o teclado no Mac).
- **PT-PT** na voz e nos textos; respostas curtas e diretas.
- Não mexer no Farol/widget contra as decisões da skill `widget-amg` (o que foi recusado continua recusado).
- Cada fase: branch própria, testes, demo curta (gif/vídeo) no PR, nota na Memória do Hub (`scripts/memoria.py HUB "<título>" "<o que ficou>"`).

### 5. Como começar
1. Lê os ficheiros do ponto «Antes de mexer» e faz um **mapa curto** do Jarvis atual (o que corre onde, latências).
2. Propõe o plano da Fase 1 como **plano partilhado** (skill `plano-partilhado`) para os 3 sócios verem.
3. Implementa a Fase 1, item a item, mostrando ao Marco antes de passar ao seguinte.
