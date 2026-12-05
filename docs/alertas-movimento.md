# Alertas de movimento no AMG

Em **Mercados → Painel → Alertas de movimento**, o sino abre a configuração de BTC/USDT ou ETH/USDT em 5 ou 15 minutos. Cada pessoa escolhe o seu limite, em ambas as direções. Guardar o mesmo par e a mesma janela atualiza o limite; o ícone de remover desliga a regra. O valor inicial do formulário (2%) é apenas uma sugestão e não cria uma regra.

O Hub consulta [dados públicos Binance Spot](https://developers.binance.com/en/docs/products/spot/rest-api) só para pares com regras configuradas. Compara os dois fechos de 1 minuto separados pela janela escolhida. O limiar tem de ser cruzado, nunca se usa a vela em curso ou uma série com falhas, e há uma pausa de 30 minutos por par após um alerta. Se a fonte falhar, não extrapola nem inventa preços. Um Hub desligado não recupera movimentos passados como se fossem novos.

O aviso resume par, percentagem e janela. O histórico mostra de que preço para que preço, fonte, hora UTC e acesso ao gráfico. Reutiliza o aviso nativo no Widget e a entrega móvel **se** já houver subscrição Web Push neste Hub particular. Não coloca ordens, não chama o Claude e não troca o atalho iOS. O alerta de preço por nível já existente continua disponível; este primeiro monitor de percentagens não inclui ouro e não mistura futuros com spot.

## Validação antes de instalar

Verificar a página e a regra criada numa conta de teste; confirmar o aviso nativo e no iPhone já subscrito ao Hub correto. A capacidade de entrega e de monitorização sem um computador ligado depende de existir um Hub dedicado acessível a essa conta com o detetor a correr. A publicação do código não prova instalação.
