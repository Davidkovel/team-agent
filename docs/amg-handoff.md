# Handoff AMG KID ↔ Claude (v1, 5 dez 2026)

Uma lista local de tarefas que o AMG KID (Codex do ChatGPT.app) e o Claude Code leem e escrevem pelo mesmo servidor MCP.
Sem rede, sem modelo, sem tokens. A memória do Claude não é a do ChatGPT: só passa o que um dos dois escreve aqui.

- Código: `backend/app/handoff.py` (contrato e regras), `backend/app/handoff_mcp.py` (MCP stdio, 4 ferramentas), testes `backend/tests/test_handoff.py`.
- Dados: `~/.team-agent/handoff/events.jsonl` (0600, pasta 0700), só de anexar. Não vai para o Git nem para o sync.
- Cada cliente tem a sua identidade fixa na configuração: Claude Code `AMG_HANDOFF_AGENT=claude` (`claude mcp add amg-handoff -s user …`),
  Codex `AMG_HANDOFF_AGENT=kid` (`[mcp_servers.amg_handoff]` em `~/.codex/config.toml`; cópia de segurança `config.toml.bak-amg-handoff-20261205`).
  Projetos autorizados: `AMG_HANDOFF_PROJECTS` (por omissão `team-agent`). O Ferreira fica de fora.
- Revogar: `claude mcp remove amg-handoff -s user` e apagar o bloco `[mcp_servers.amg_handoff]` do Codex.

## Contrato
`schema_version, project_id, task_id, event_id, author, action, state, summary, source_ref, created_at_utc, revision, visibility`.
Estados: `pedido → a_trabalhar → bloqueado/concluido → revisto`. Regras:
- O mesmo `event_id` outra vez não repete o efeito; com outro conteúdo é recusado.
- Cada mudança diz a revisão que leu; uma revisão desatualizada é conflito, nunca sobrescreve.
- Só quem pediu (ou o Marco) marca `revisto`, e só depois de `concluido`.
- Texto com aspeto de segredo (password, token, chave) é recusado. O texto é dado: nunca se executa.
- `private` (omissão) não sai deste Mac; `team` marca um resumo aprovado pelo Marco (ainda nada o partilha).

## Prova de 5 dez 2026 (tarefa fictícia)
`t-20261205-af08c34b`: KID criou pelo MCP (rev 1, 15:37:37Z, `e-kid-teste-ponte-1`) → Claude leu e devolveu `concluido`
(rev 2, 15:37:48Z, `e-claude-teste-ponte-1`) → KID leu o resultado e marcou `revisto` (rev 3, 15:38:08Z, `e-kid-teste-ponte-2`).
Recusas testadas: sem identidade, identidade desconhecida, outro projeto, auto-aprovação, revisão antiga, `event_id` reutilizado, segredo.

## O que não faz
Não há loop: nenhum lado chama o outro. Ninguém faz polling; consulta-se quando a pessoa pede. O ChatGPT na web/telemóvel não
está ligado (só o Codex deste Mac). Outros fornecedores: um adaptador de cada vez, com identidade própria em `AGENTS`.
O Cérebro «Agora» mostra as 3 tarefas mais recentes ao dono do Mac (`/api/cerebro/stream/assistant-status`, `no-store`).

## Conversas do KID para o Claude (5 dez 2026)
O Marco pediu que o Claude saiba tudo o que é dito e feito com o KID sem ter de o lembrar.
- `backend/app/kid_conversas.py` lê, só para leitura, as conversas do Codex guardadas neste Mac (`~/.codex/state_5.sqlite` e
  `sessions/…/rollout-*.jsonl`). Guarda o que o Marco disse (texto e voz), o que o KID respondeu e as ações (comandos).
  Deixa de fora as instruções de sistema, o raciocínio cifrado, as revisões «guardian» e as saídas longas das ferramentas.
  Os segredos são apagados.
- Ferramentas MCP novas no `amg-handoff`: `kid_conversas(query, limit)` e `kid_conversa(id, max_chars)`.
- Arranque: o gancho SessionStart `scripts/claude_kid_contexto.py` (em `~/.claude/settings.json`, cópia
  `settings.json.bak-kid-20261205`) põe no início de cada sessão as 6 conversas mais recentes e as tarefas abertas.
  São cerca de 400 tokens, sem rede e sem modelo.
- Não chega aqui: as conversas normais do ChatGPT (web ou telemóvel), que ficam na nuvem da OpenAI. Só o Codex deste Mac.
- O conteúdo nunca vai para o Git, o Hub nem o sync. O projeto de carros do Ferreira aparece na lista porque é uma conversa
  do Marco, mas não se mistura no team-agent.
- Desligar: apagar a entrada `claude_kid_contexto` do SessionStart. As ferramentas saem com `claude mcp remove amg-handoff -s user`.
