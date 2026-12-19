"""Os negócios no cérebro (AMG 2.0, 19 dez, Marco: «não quero ter de entrar no Radar, depois no CRM, depois nas tarefas»).

O cérebro do Farol (routers/farol.py, o mesmo do Ctrl+K) lê isto quando o pedido é sobre vendas, clientes, oportunidades,
o Radar, o CRM ou prioridades: o funil do CRM com os números, os negócios abertos pela ordem em que pedem atenção
(atrasados, parados, para hoje, depois valor × probabilidade) e as empresas que o Radar diz que valem a pena e ainda não
estão no CRM. Curto (~25 linhas): o cérebro quer o essencial, não a base inteira. Tudo vem de crm.board(), o mesmo
que a página #/crm mostra, por isso o que ele diz bate com o que se vê.
"""
from __future__ import annotations

import re
import time
from datetime import datetime

# palavras que fazem o pedido ser sobre negócio (já sem acentos: F.fold)
WORDS = re.compile(r"\b(negocio|negocios|oportunidade|oportunidades|cliente|clientes|lead|leads|crm|radar|venda|vendas|"
                   r"comercia\w*|proposta|propostas|reuniao|reunioes|empresa|empresas|prospe\w*|funil|pipeline|ten ?fold|"
                   r"faturar|faturacao|dinheiro|prioridade|prioridades|prioritario|atencao primeiro|ligar a|contactar)\b")

STAGE_PT = {"novo": "novo", "contactado": "contactado", "respondeu": "respondeu", "reuniao": "reunião", "proposta": "proposta",
            "fechou": "ganho", "nao": "perdido"}


def wanted(folded: str) -> bool:
    return WORDS.search(folded or "") is not None


def _when(ts) -> str:
    if not ts:
        return ""
    d = datetime.fromtimestamp(ts)
    days = (d.date() - datetime.now().date()).days
    return "hoje" if days == 0 else "amanhã" if days == 1 else f"há {-days} dias" if days < 0 else d.strftime("%d/%m")


def for_brain(limit: int = 12) -> str:
    try:
        from . import crm
        b = crm.board()
    except Exception as e:   # sem Radar neste PC: di-lo, não inventes
        return f"NEGÓCIOS (CRM e Radar): não consegui ler agora ({type(e).__name__})."
    r, now = b["resumo"], time.time()
    money = lambda v: f"{v:,.0f} €".replace(",", " ") if isinstance(v, (int, float)) else "sem valor posto"
    head = (f"NEGÓCIOS (CRM e Radar, os dados reais de #/crm): {r['abertos']} abertos (valor {money(r['valor_aberto'])}, "
            f"previsão {money(r['previsao'])}), {r['atrasados']} com a próxima ação atrasada, {r['hoje']} para hoje, "
            f"{r['parados']} parados, {r['sem_proxima']} sem próxima ação, {r['reunioes']} reuniões marcadas; "
            f"ganhos {r['ganhos']}, perdidos {r['perdidos']}" + (f" (taxa {r['taxa']}%)" if r["taxa"] is not None else "")
            + f"; {r['quentes']} empresas do Radar que valem a pena e ainda não estão no CRM.")
    open_ = [c for c in b["leads"] if c["stage"] not in ("fechou", "nao")]

    def urgency(c):
        q = (c.get("proxima") or {}).get("quando") or 0
        late = 1 if q and q < now - 3600 else 0
        today = 1 if q and now - 3600 <= q < now + 86400 else 0
        value = (c["valor"] or 0) * (c["prob"] or 0) / 100 if isinstance(c["valor"], (int, float)) else 0
        pts = (c.get("vale") or {}).get("pontos") or 0
        return (-late, -(c["parado"] > 0), -today, -value, -pts, -(c.get("at") or 0))

    rows = []
    for c in sorted(open_, key=urgency)[:limit]:
        nxt = c.get("proxima") or {}
        bits = [c["nome"], "" if (c.get("ramo_nome") or "").startswith("Todas") else c.get("ramo_nome") or c.get("ramo") or "", c.get("local") or "", STAGE_PT.get(c["stage"], c["stage"])]
        if isinstance(c["valor"], (int, float)):
            bits.append(f"{money(c['valor'])} × {c['prob']}%")
        if nxt.get("texto"):
            bits.append(f"próxima: {nxt['texto']} ({_when(nxt.get('quando'))})")
        else:
            bits.append("SEM próxima ação")
        if c["parado"]:
            bits.append(f"PARADO há {c['parado']} dias")
        if c.get("vale"):
            bits.append(f"Radar {c['vale'].get('pontos', '?')}/100")
        rows.append("- " + " · ".join(x for x in bits if x))
    hot = [f"- {q['nome']} · {'' if q['ramo_nome'].startswith('Todas') else q['ramo_nome'] + ' · '}{q['local'][:40]} · Radar {q['pontos']}/100 · {'; '.join(q['porque'])[:120]}"
           for q in b["radar"][:6]]
    out = [head]
    if rows:
        out.append("Abertos, por ordem de atenção:\n" + "\n".join(rows))
    if hot:
        out.append("Do Radar, ainda fora do CRM (os melhores):\n" + "\n".join(hot))
    out.append("Os números acima são estimativas do CRM (probabilidade por fase), não faturação. Se falta um dado "
               "(valor, contacto, próxima ação), diz que falta e propõe pô-lo.")
    return "\n".join(out)


def _fold(t: str) -> str:
    import unicodedata
    return " ".join(unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower().split())


def add_to_crm(names: list[str], who: str) -> tuple[list[str], list[str]]:
    """Põe no CRM as empresas do Radar com estes nomes (as que valem a pena e ainda lá não estão). Devolve (entraram, não encontrei)."""
    from . import crm
    hot = crm.board()["radar"]
    done, missing = [], []
    for name in names:
        f = _fold(name)
        q = next((x for x in hot if _fold(x["nome"]) == f), None) or next((x for x in hot if f and f in _fold(x["nome"])), None)
        if not q:
            missing.append(name)
            continue
        try:
            crm.add(q["sid"], q["nid"], who)
            done.append(q["nome"])
        except Exception:
            missing.append(name)
    return done, missing
