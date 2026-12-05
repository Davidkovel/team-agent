# Hub do Marco com o Mac desligado: estado e plano (5 dez 2026)

**Verificado (só leitura):** na tailnet do Marco há o MacBook Air, o iPhone 15 Pro e um Windows (offline há 8 dias). **Não há
nenhuma nuvem do Marco.** O `widget.json` sincroniza com `amg-nuvem.tailcdbdef.ts.net` e com o Mac do David: é a nuvem **do
David** (`HUB_USER=david`), que não serve de Hub ao Marco. Com o Mac desligado, o iPhone mostra só a cache (`X-AMG-Offline`,
«Sem PC · dados das HH:MM»).

**Plano (o de `docs/nuvem.md`, «Marco e Kovel»), sem mexer no Hub nem no atalho atuais até a nuvem nova responder:**
1. Tailscale no Mac e no iPhone na mesma conta: **já está**.
2. HTTPS da tailnet (admin → DNS → HTTPS Certificates): confirmar.
3. **Conta Oracle Always Free e criar o servidor (Ubuntu 24.04, Ampere A1) com o cloud-init do `scripts/nuvem/preparar.py`.**
   É o único passo que precisa de aprovação do Marco: conta nova, cartão só para verificação, feito por ele no site.
4. `python3 scripts/nuvem/preparar.py` no Mac (login `mark`, sync nó 4) e depois `preparar.py verificar`, que dá o endereço.
5. Testar com o Mac desligado: abrir no iPhone, ver revisão e hora recentes, fazer uma escrita e confirmar que chega.
6. Só então decidir trocar o atalho do ecrã principal. O iOS não troca ícones instalados sozinho: é preciso adicionar o endereço novo.
7. `preparar.py claude` passa o token de agente para a nuvem e o agente do Mac deixa de entrar. Decidir antes se isso se quer.
