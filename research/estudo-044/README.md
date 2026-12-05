# Estudo 044 · auditoria de 5 dez 2026

Protocolo fixado antes de ler a janela: `PROTOCOLO.md` (commit `5597450`, 15:42 UTC).

## Resultado
**Sem resultado líquido: zero setups testáveis.** Em `livetrading044`, de 1 out a 4 dez 2026, há 146 publicações:
66 de leitura, 32 setups incompletos e 48 relatos depois do fecho. Nenhuma publicação feita antes do movimento traz entrada,
stop e alvo no texto. Os níveis das tentativas em tempo real («Пробую…», #128, #179, #238, #251) estão só em imagens do
TradingView, e as cinco publicações com «SL / Entry / TP» escritos (#164, #167, #180, #186, #198) são relatos publicados depois
do resultado. Faltam 6 IDs no canal dentro da janela (170, 171, 174, 175, 178, 182, todos a 17–18 nov). Não se sabe o que eram.

**Copy Trading:** os 9 trades do livro do Hub (`~/.team-agent/copytrade/state.json`) vêm de 7 relatos posteriores e de 2
publicações só com imagem. Repetem o RR que o autor contou e não são uma medição. O estudo não mexe nesse fluxo.

**Hipótese do Claude, separada e não atribuída ao 044** (`zonas.py`, `zonas.json`): em 5 planos com zona e alvo escritos,
o preço GC 5 min tocou o alvo em 3, não tocou a zona em 1 e foi 162 $ contra noutro. Sem stop publicado não há R. Com 5 casos
não se conclui nada.

## Fontes
- `t.me/s/livetrading044` e `t.me/s/traderO44`: arquivo público, lido por `importer.py`, sem login e sem modelo.
- Discord VART Family: **inacessível**, porque não há sessão autorizada. Para estudar o servidor é preciso um export só do canal
  de ouro, feito por quem já é membro.
- Preço: GC=F do Yahoo, 5 min, contrato contínuo da frente. O próprio autor fala em «фьючи» (#163) e os níveis batem com o GC.
  Não é XAUUSD.

## Repetir
```sh
python3 importer.py livetrading044 traderO44   # ~/.team-agent/estudo044, só novas versões
python3 classificar.py                          # registo.csv, resumo.json, frontend/hub/estudo044-auditoria.json
python3 zonas.py                                # hipótese descritiva
```
O texto e as imagens do autor ficam fora do Git. `registo.csv` tem só link, hora e classificação.

## O que mudaria a conclusão
Publicações futuras com entrada, stop e alvo escritos antes do movimento. O importador apanha-as (deduplica, guarda a hora e as
edições) e o `classificar.py` passa a ter linhas `setup_testavel` a simular com as regras do protocolo.
