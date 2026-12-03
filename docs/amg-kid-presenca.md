# AMG KID no Cérebro: piloto privado

A navegação móvel é comum à equipa. O indicador AMG KID, em **Cérebro → Agora**, fica desligado por omissão. O Mac que quiser testar pode definir `amg_kid_presence: true` na sua configuração local existente do widget. O Hub autoriza somente a conta local configurada e tem de ser reiniciado depois dessa alteração.

O produtor local recebe apenas estados conhecidos e categorias de trabalho; não disponibiliza API de escrita. Não mostra chamadas, não replica dados aos outros Hubs e não recolhe páginas, áudio, prompts ou o conteúdo dos ficheiros. Um estado sem sinal recente expira. O histórico apresenta até oito eventos das últimas duas semanas, sem texto livre. Exemplos de operação local, apenas para um trabalho de verdade, a partir de `backend` no ambiente Python do Hub:

```sh
python -m app.kid_activity started widget working
python -m app.kid_activity pulse widget working
python -m app.kid_activity finished widget working
```

A sincronização de código e o rollout são etapas distintas: uma publicação neste repositório não diz se o computador de outra pessoa já instalou a atualização. Não forçar pulls em worktrees com alterações por guardar.
