# Farol / Jarvis AMG — contexto para continuar noutra conversa (19 dez 2026)

Cola isto no início de uma conversa nova do Claude Code. Tem o estado do trabalho até agora.

## Quem e como
- Marco, 19 anos, português. Respostas curtas, duras e diretas; decide tu nas coisas técnicas, pergunta só o que muda o trabalho.
- Conta Pro: poupar limite (sem subagentes sem pedir, não reler ficheiros, respostas curtas).
- Sócios no repo: David Kovel e David (Davidkovel/team-agent no GitHub). No Mac do David o agente chama-se «Jarvis»
  (o nome é escolhido em cada PC: ~/.team-agent/farol); no do Marco é «Farol».

## Onde está o código
- Repo que o Mac do Marco corre: `~/.team-agent/mac/team-agent-rebrand`, ramo `farol-rebrand`
  (~/.team-agent/mac/repo.txt aponta para lá). Está igual ao `main` (último: e8ff808).
- NÃO mexer em `~/.team-agent/mac/team-agent` (main com trabalho de outros); só serve para
  `python3 scripts/memoria.py HUB "<título>" "<texto>"` (nota na Memória do Hub).
- Nunca fazer commit de `library/skills/*`, `library/docs-kit-autoupscale/` nem `library/skills/origens.json` (são de outros).
- Publicar: commit no `farol-rebrand`, `git push origin farol-rebrand` e, com o OK do Marco, `git push origin farol-rebrand:main`.
- Widget Qt: nunca `raise_()` num temporizador (skill widget-amg).

## Como testar
- Hub: FastAPI em `127.0.0.1:8000`. Reiniciar: matar o PID de `uvicorn app.main:app --host 0.0.0.0 --port 8000`
  (o widget volta a lançá-lo em ~5 s). Testar imports: `~/.team-agent/mac/venv/bin/python -c "import sys;sys.path.insert(0,'.');import app.main"` em backend/.
- App do Mac (Swift, sem macros SwiftUI, sem @State): `cd mac && ./build.sh` instala em `/Applications/Agente AMG.app`;
  reiniciar com `pkill -f "Agente AMG.app/Contents/MacOS"; open -a "/Applications/Agente AMG.app"`.
- Widget Qt: `~/.team-agent/mac/venv/bin/python ~/.team-agent/mac/widget_mac.py` (matar o antigo primeiro).
- Páginas do Hub mudadas: subir o `?v=` em `frontend/index.html`.
- URLs: `agenteamg://farol` (chamada), `agenteamg://painel` (painel do entalhe), `agenteamg://entalho` (espreita 4 s), `agenteamg://hud` (ecrã inteiro).
- Logs: `~/.team-agent/farol/farol.log`, `brain.log`. Prints: `screencapture -x -R x,y,w,h ficheiro.png`.
- Cuidado: `du`/`find` em pastas protegidas (Lixo, ~/Library de outras apps) fazem o macOS pedir autorização.

## O que existe (feito e testado)
- **Cérebro**: `/api/farol/ask` (backend/app/routers/farol.py, prompt `SYSTEM`), `claude -p --model sonnet` já
  arrancado (farol_mind.py), ~1,6–1,8 s. Conta: a atual do Marco (claude auth status), Claude Code 2.1.353.
  Lê: tarefas, planos, avisos, sessões do Claude (farol_claude.py), Memória, CRM e Radar quando é negócio
  (negocios_brain.py), a memória dele em grafo (farol_vida.py). Para o Marco o Farol É o Claude: «o que estás a
  fazer?» responde com a sessão que está a trabalhar. Sem botões de opções: pergunta e espera que ele fale.
- **Voz**: ouvido Apple ao vivo + Whisper large-v3-turbo (farol_ear.py, palavras do Marco); voz Duarte (edge-tts);
  baixa o Spotify/Música enquanto fala; «Farol» acorda; ⌥J.
- **Entalhe** (mac/farol_notch.swift): pílula no notch do MacBook (orbe, música); ao passar o rato abre com horas,
  tempo agora e 6 horas, música, copiados, botão Falar e botão de grelha que abre o painel.
- **Cápsula da chamada** (mac/farol.swift, FCallCapsule): ilha à volta do notch.
- **Painel do entalhe** (mac/farol_panel.swift + frontend/hub/farol-painel.html, dados de `/api/farol/empresa` e
  `/api/farol/painel`): Comando, Conversa, Equipa (os três), Empresas (AMG, Ten Fold, Auto Toma, Baredesk, Face Twin,
  Trading), Negócios (funil do CRM, Ligar pelo iPhone), Radar (Pôr no CRM), Tarefas, Claude (sessões e recados),
  WhatsApp, Meu Mac, Definições (Haiku/Sonnet/Opus).
- **Ações do cérebro**: música, apps, volume, mensagens WhatsApp/iMessage (com «sim»), chamadas, tarefas novas no
  Claude Code e recados a sessões, notas na Memória, crm_add, tempo, agenda, e-mail, YouTube, mãos no ecrã
  (clicar/escrever), timers e lembretes (o Mac avisa: vida_watch), hábitos, rotinas, «otimiza o meu PC» (pc, pergunta
  antes de limpar caches), memória pessoal (lembrar/esquecer).
- **Página #/farol** no Hub: orbe + horas + grafo da memória; Ctrl+K em qualquer página fala com o cérebro.
- Auditoria e mapa do vídeo de referência (reel do Kobi): `docs/amg-2.0.md`.

## O que falta / limites conhecidos
- WhatsApp no painel: 0 contactos no Mac do Marco até o macOS deixar o Agente AMG ler os dados do WhatsApp.
- Plano Pro: quando o limite de 5 h acaba, o cérebro deixa de responder até renovar (aparece no brain.log).
- Modelos de outros fornecedores (Grok, Gemini, Groq) precisam de chaves: não postas.
- Mãos no ecrã precisam de Acessibilidade ligada para o Agente AMG.
- Possíveis próximos passos: Memória da empresa (decisões da equipa) em grafo no painel; métricas de vendas da Auto
  Toma/Baredesk quando houver fonte de dados; afinar o tom se o David/Kovel acharem «antigo» no Jarvis deles.
