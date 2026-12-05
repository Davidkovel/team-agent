# Estudo 044 · protocolo fixado antes de ver resultados

**Fixado a 5 dez 2026, 15:43 UTC, antes de ler o conteúdo da janela e antes de qualquer preço.** Autor: Claude (Agent AMG), a pedido do Marco.

## Fontes
| Fonte | Acesso | Visto o original? | Estado |
|---|---|---|---|
| `https://t.me/s/livetrading044` («044 LIVE TRADING», 714 subscritores) | arquivo público, sem login | sim, HTML do próprio Telegram | 250 visíveis, IDs 1–259, 9 em falta (2, 4, 54, 170, 171, 174, 175, 178, 182) |
| `https://t.me/s/traderO44` («044 TRADER», O antes de 44) | arquivo público, sem login | sim | 227 visíveis, IDs 1–260, 33 em falta |
| `https://discord.gg/vartfamily` (VART Family) | convite abre; mensagens exigem conta e entrada no servidor | **não** | **inacessível**: sem sessão autorizada. Não entrei, não contornei login, não contactei ninguém |

Leitura feita a 5 dez 2026 15:41 UTC por `importer.py` (sem modelo). IDs em falta = apagadas, de serviço ou nunca públicas: não se sabe qual, e por isso ficam registadas. Edições anteriores à primeira leitura não são observáveis; o Telegram só marca «edited» sem guardar o texto anterior.

## Janela (fixada agora)
- **Principal:** `livetrading044`, de **2026-10-01 00:00 UTC a 2026-12-04 23:59 UTC**. É o bloco contínuo mais recente (out 32, nov 92, dez 22 publicações). Antes disso o canal esteve quase parado (fev 7, ago 2).
- **Referência cruzada:** `traderO44` na mesma janela (canal do autor, com opinião e vídeos). Só conta como setup se tiver regras completas; senão é Leitura.
- **Desenvolvimento vs. validação:** desenvolvimento de 1 out a 15 nov; validação de 16 nov a 4 dez. Nenhuma regra ou parâmetro se ajusta com o bloco de validação.
- Sem escolher publicações: todas as da janela entram no registo, também as que não têm setup.

## Classificação (por publicação, antes dos preços)
- **Leitura**: direção ou opinião sem entrada e invalidação.
- **Setup incompleto**: há direção e algum nível, mas falta pelo menos um de entrada, invalidação (stop), saída (alvo) ou validade.
- **Setup testável**: entrada, stop e alvo explícitos. Se a validade não estiver escrita, aplica-se a regra fixa abaixo e o setup fica marcado `validade_assumida`.
- **Relato posterior**: resultado, «tocou», «fechámos» e afins, depois do movimento.
Não invento regras do MSNR/GEX. Níveis só num gráfico (imagem) e não escritos no texto ficam «incompleto (só imagem)». Não leio números de imagens para preencher setups.

## Simulação (regras fixas)
- **Instrumento:** o que a publicação disser. Sem instrumento explícito, o canal fala de ouro; os níveis comparam-se com o preço da hora da publicação no futuro GC (contrato da frente) e no XAUUSD spot. Fica o feed cujo preço está mais perto do texto, e a escolha fica registada. GC e XAUUSD não são o mesmo preço (base ~20–30 $).
- **Só preços depois da hora da publicação.** Entrada por limite: entra se o preço tocar a entrada. Se o preço já passou a entrada (gap ou publicação tardia), a entrada **não** é recuada: fica «não acionado» ou «entrada após publicação» conforme a regra.
- **Validade assumida:** 24 h após a publicação para a entrada; uma posição aberta fecha ao preço ao fim de 72 h.
- **Stop e alvo na mesma vela:** conta stop (conservador), e a linha fica «ambíguo» com o cenário favorável mostrado à parte.
- **Vários alvos:** só se modela parcial se a regra de parciais estiver publicada; senão o resultado mede-se no **1.º alvo**. A última meta nunca vira lucro realizado.
- **Custos:** caso base 0,30 $ por onça ida e volta (spread + comissão + derrapagem, hipotético e não verificado); sensibilidade a 0,15 $, 0,60 $ e 1,00 $. Resultado em R = (saída − entrada − custo) / risco inicial.
- **Estados:** `fechado` (stop/alvo/tempo), `nao_acionado`, `ambiguo`, `sem_dados`.
- **Referência simples, escolhida já:** para cada setup testável, a mesma entrada, stop e tamanho de alvo **no sentido contrário** ao da publicação (stop e alvo trocados de lado com a mesma distância), no mesmo momento. Mostra se a direção acrescenta alguma coisa ao desenho entrada/stop/alvo.
- **Conclusão:** «inconclusivo» salvo amostra ≥ 30 setups testáveis com média líquida positiva nos dois blocos e a referência pior. Nunca «vai dar dinheiro».
