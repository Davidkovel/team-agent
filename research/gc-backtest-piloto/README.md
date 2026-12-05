# AMG · Ouro | Primeiro ensaio do plano

**Decisão:** os dois modelos entram em observação, não em produção. Nenhuma ordem ou conta ligada. Este ensaio é **AMG**, não é uma reprodução da estratégia do 044.

## O que já foi feito
13.501 velas de 1 minuto da amostra pública GC da [FirstRate Data](https://firstratedata.com/i/futures/GC); 10 sessões de 16 a 27 de novembro de 2026. Dois modelos com os mesmos limites, sem ajustar os parâmetros entre semanas.

| Modelo | Entradas | Positivas | Resultado a 6 ticks | Semana A | Semana B | Queda máx. a 6 ticks |
|---|---:|---:|---:|---:|---:|---:|
| Rompimento | 10 | 7 | +6,88 R | +4,72 R | +2,16 R | 2,12 R |
| Reteste | 8 | 6 | +6,48 R | +3,28 R | +3,20 R | 2,11 R |

R é o risco inicial de cada operação, não dinheiro. O resultado a 3/12 ticks de custo total foi +7,20/+6,24 R no rompimento e +6,74/+5,95 R no reteste. São custos hipotéticos, não comissões verificadas. A semana B tem dias do feriado de Thanksgiving; as duas semanas foram reportadas integralmente e nenhuma é uma validação independente convincente. A amostra é de futuros GC, não de XAUUSD. Não extrapolar para outro feed ou contrato. Os resultados simulados não são preenchimentos de corretora.

## Regras aplicadas, sem olhar para a vela seguinte
- Horário de Nova Iorque. Referência alta/baixa das 08:20 às 08:49. Primeira vela que fecha fora depois dessa janela.
- Rompimento: entra na abertura seguinte. Reteste: nos 20 minutos seguintes, espera toque no limite e fecho do lado do rompimento, depois entra na abertura seguinte. Sem segundo sinal. Uma entrada por modelo/sessão.
- Stop no meio do intervalo, arredondado para baixo ao tick; se a abertura já passa o stop, descarta a entrada. Alvo 1,5 R, arredondado ao tick, exige negociação além do preço. Encontro de stop e alvo na mesma vela conta como stop. Abertura além do stop numa posição já aberta usa essa abertura. Saída às 11:30 ou antes por stop/alvo. Sessões sem cobertura integral do intervalo analisado são assinaladas.
- Fonte da execução: velas OHLC, não livro de ordens. O custo por operação está separado. Sem custos de conta, impostos ou garantias de liquidez.

## Plano que fica a seguir
1. Congelar estas regras e correr as duas variantes nas mesmas 60 ou mais sessões adicionais do mesmo feed, sem escolher datas depois de ver o resultado. Separar feriados/horários encurtados e dias de notícias. Reportar média líquida por trade, número de oportunidades, pior sequência, drawdown e sensibilidade a custos. Não declarar um vencedor se o resultado for instável.
2. Em paralelo, no Estudo 044 do AMG: guardar link, hora original e eventual edição, instrumento, entrada/condição, stop, alvo ou regra de saída e validade. Identificar leitura, setup incompleto e setup definido. Arquivar também calls perdedoras, canceladas ou sem execução. Testar apenas após a publicação; nunca preencher níveis em falta com dados posteriores. Os grupos privados só entram com acesso autorizado.
3. Separar backtest, replay e demo. Só depois de medir a amostra adicional decidir se vale manter um modelo em demo. No Widget, mostrar de forma separada origem do setup, regras, custos, execução simulada e limitações. Não transformar a zona de estudos em botão de ordem automática.

## Repetir
Descarrega o ficheiro amostra GC no catálogo oficial como `source.zip`, na mesma pasta. Corre `python3 test_backtest.py` e `python3 backtest.py source.zip`. O CSV fica com uma linha por modelo/dia, incluindo sem entrada. O ZIP não distribui os dados da fonte. SHA-256 do ZIP de dados usado: fbf736dd314d646f6b95704184d398420460b0110c36c1e38f72a59087063e7b.

A amostra e o CSV com preços não são distribuídos no Git. Não faz deploy nem usa contas; corre offline com Python 3.
