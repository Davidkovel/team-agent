# Agent AMG 2.0 — auditoria e fase 1

19 dez 2026, pedido do Marco: «THE AGENT AMG IS NOT A DASHBOARD. IT IS THE BRAIN.» Começar por auditar, depois implementar
por fases, cada uma testada antes de avançar. Este ficheiro é o mapa: o que já existe, o que falta, e o que foi feito.

## O que já existe (e funciona)

| Peça | Onde | Estado |
|---|---|---|
| **Cérebro central** | `backend/app/routers/farol.py` (`/api/farol/ask`) + `farol_mind.py` (Claude sempre quente, ~1,6 s) | Funciona. Recebe texto/voz, lê o contexto da empresa (tarefas, planos, aprovações, sessões do Claude, Memória, agenda) e devolve resposta + ações reais. |
| **Execução real** | ações do cérebro: `task` (abre uma sessão do Claude Code em fundo), `tell`, `note`, `reminder`, `timer`, `message` (WhatsApp/iMessage com «sim»), `call`, `hub`, mãos no Mac (abrir, clicar, escrever, scroll, YouTube) | Funciona no Mac (`mac/farol.swift`, `farol_hands.swift`). O que é do Mac vai para a fila dele (`/api/farol/queue`). |
| **Orquestrador (v0)** | ação `task` → sessão do Claude Code; Escritório (`hub/crew*.js`, `routers/office.py`) mostra as sessões ao vivo pelos hooks | Existe, mas é um agente por pedido; não há plano multi-agente com etapas visíveis. |
| **Voz** | Farol no Mac: «Farol»/⌥J/§, cápsula no entalhe, Whisper large-v3-turbo local, ElevenLabs/Edge | Funciona. |
| **Comando rápido** | Ctrl+K (`hub/shell.js`): procurar e navegar | Funcionava só para navegar. **Fase 1: agora fala com o cérebro** (ver abaixo). |
| **Memória** | `scripts/memoria.py`, Memória no Hub | Notas de texto; sem grafo nem distinção facto/hipótese. |
| **Negócios** | Radar (`radar*.py`), CRM (`crm.py`), Ten Fold, Fábrica Etsy, Vinted, Copy Trading | Cada um com a sua página; o cérebro só vê parte deles (ver «falta»). |
| **Tarefas e planos** | `routers/tasks.py`, `routers/plans.py`, `scripts/plano.py` | Funciona; o cérebro lê-os. |
| **Modelos de IA** | `routers/ai.py`, `limits.py` (limites do Claude na barra) | Claude Code em todo o lado; sem router por tarefa nem fallback para outro fornecedor. |

## O que falta (por prioridade do pedido)

1. **Cérebro com acesso ao Radar, CRM e Ten Fold**: hoje o contexto do `/api/farol/ask` tem tarefas, planos, sessões e
   Memória, mas não as oportunidades do Radar/CRM. Sem isto, «analisa as oportunidades comerciais» não tem dados.
2. **Registo de operações**: cada `task`/ação com id, objetivo, responsável, estado (pendente → em execução → à espera de
   aprovação → concluída/falhada), resultado e datas, numa vista só. Hoje está espalhado (sessões, fila do Mac, histórico).
3. **Orquestrador multi-agente** com plano por etapas visível (pesquisa → análise → comercial → verificação → relatório).
4. **Knowledge graph**: entidades (empresas, pessoas, clientes, agentes, projetos, negócios, tarefas, decisões) e
   relações, com pesquisa, filtros e estado do facto (confirmado / hipótese / desatualizado).
5. **Integrações** num sítio (estado, permissões, última sincronização, erros) e permissões por agente.
6. **Model router** (manual/automático, por agente e por tarefa, custos, fallback).
7. **Proatividade seletiva**: avisos fundamentados (o que, porquê, impacto, o que recomenda, o que pode fazer).

## Fase 1 — feito a 19 dez

**Comando central no Ctrl+K** (`frontend/hub/shell.js`, estilos em `hub/design.css`):

- Abre em qualquer página com Ctrl+K / ⌘K ou a lupa da barra.
- Vazio: o estado do cérebro em números reais (tarefas, bloqueadas, atrasadas, à tua espera, a trabalhar, de `/api/farol/hud`)
  e pedidos sugeridos («Qual é a prioridade mais importante neste momento?», «Mostra-me o que está bloqueado.»…).
- Uma frase ou pergunta (3+ palavras, ou acaba em «?», ou não bate com nenhuma página) vai para o cérebro com Enter; um
  nome de página continua a abrir a página.
- A resposta aparece na própria caixa (pedido, «a pensar…», resposta, escolhas como botões). A conversa continua na mesma
  caixa e é a mesma do Farol (o cérebro guarda o histórico).
- O que o cérebro fez aparece por baixo, com verdade: a página do Hub abre mesmo, links e pesquisas ficam para carregar,
  o que é do Mac diz «enviado ao Mac». Nunca diz «feito» do que não foi feito.

Testado no browser a 19 dez: «Mostra-me o que está bloqueado.» → resposta certa com a tarefa bloqueada real;
«o que é que o David está a fazer?» → sessões, tarefas e plano reais do David, em ~2 s.

## Fase 1, continuação — feito a 19 dez

**O cérebro vê os negócios** (`backend/app/negocios_brain.py`, ligado em `routers/farol.py`):

- Quando o pedido é sobre negócio (oportunidades, clientes, CRM, Radar, vendas, propostas, Ten Fold, prioridades…), o
  cérebro recebe o funil do CRM, os negócios abertos pela ordem em que pedem atenção (atrasados, parados, para hoje,
  valor × probabilidade, pontos do Radar) e as melhores empresas do Radar fora do CRM. Noutros pedidos não vai (prompt curto).
- Ação nova `crm_add`: põe empresas do Radar no CRM a sério (o mesmo que o botão de #/crm) e diz só o que entrou mesmo.

Testado no Ctrl+K: «Analisa as oportunidades comerciais e diz-me quais merecem atenção primeiro» → Benebike e Talacha (site
em baixo), Café Central e Neomáquina (sem site), o aviso de que os 90 negócios do CRM estão parados há 33 dias sem valor, as
melhores para pegar já (Via Dinâmica 92, IMT Leiria 83) e escolhas em botões. O `crm_add` foi testado só a encontrar os nomes.

## O vídeo de referência (19 dez) — o que mostra e onde estamos

| No vídeo | No AMG |
|---|---|
| Pílula no topo a ouvir, «manda mensagem à X» → «o que lhe mando?» | Feito (Farol, cápsula no entalhe) |
| Clicar no topo abre a app (Início, Conversa, WhatsApp, Memória, Tarefas, Lembretes, Hábitos, Timers, Copiados, Rotinas, Meu PC, Definições) | **Feito 19 dez**: `mac/farol_panel.swift` + `frontend/hub/farol-painel.html` (botão de grelha ou tocar nas horas do entalhe; `agenteamg://painel`) |
| Widgets a cair do topo: horas, tempo por horas, «faltam X dias» | Feito: entalhe com horas, tempo agora e 6 horas (`/api/farol/notch`), copiados; Natal no painel |
| «Otimiza o meu PC» → nota, memória, CPU, lixo, limpar, quem pesa | Feito: ação `pc` do cérebro (pergunta antes de limpar) e secção Meu Mac (limpar caches das apps, fechar o que pesa com toque duplo). Sem «otimização profunda» de sistema |
| Memória em grafo (tu ao centro: rotina, trabalho, pessoas, lugares, gostos) | Feito: `backend/app/farol_vida.py` (~/.team-agent/farol/vida.json, por PC), o cérebro lê-a e junta sozinho (`lembrar`); grafo no painel e no #/farol |
| WhatsApp dentro da app | Conversas recentes e enviar pelo Farol com confirmação; precisa que o macOS deixe o Agente AMG ler o WhatsApp |
| Tarefas, lembretes, hábitos, timers, copiados, rotinas | Feito: tarefas do Hub; lembretes e timers que o Mac avisa (`vida_watch`); hábitos com dias seguidos; copiados (menos palavras-passe) e gaveta (Transferências/Gaveta do Farol); rotinas corridas passo a passo |
| Escolha de modelo (Claude, Grok, Groq, Gemini, automático) | Haiku / Sonnet / Opus nas Definições (outros fornecedores precisam de chaves) |

## Próximo passo

Dar ao cérebro o Radar, o CRM e o Ten Fold no contexto (ponto 1 acima) e o registo de operações (ponto 2), para
«analisa as oportunidades comerciais e diz-me quais primeiro» responder com os dados a sério.
