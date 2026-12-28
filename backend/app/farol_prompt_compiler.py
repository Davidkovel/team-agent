"""Compilador de voz solta em prompt forte + Política explícita de autonomia por risco.

Transforma fala solta em PT-PT (com erros típicos de ditado) numa prompt estruturada de 5 secções
pronta para o Claude Code (OBJETIVO, CONTEXTO, REGRAS, ENTREGÁVEL, VALIDAÇÃO) e aplica a matriz
de autonomia: ações internas/reversíveis correm sem confirmação; ações externas/destrutivas pedem
aprovação explícita.
"""
from __future__ import annotations

import re
from typing import Any

# Dicionário de correção de termos frequentes de ditado PT-PT
VOICE_FIXES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:clado|clode|claud|claudy|claude code|clado code|clode code)\b", re.I), "Claude Code"),
    (re.compile(r"\b(?:um\s+)?pronto(?:s)?\b(?=\s+(?:pro|para|ao|no|do)\s+(?:Claude|clado|clode))", re.I), "uma prompt"),
    (re.compile(r"\bpronto(?:s)?\b(?=\s+(?:para|pro|de)\b)", re.I), "prompt"),
    (re.compile(r"\bprompte(?:s)?\b", re.I), "prompt"),
    (re.compile(r"\b(?:baredesque|bare\s+desk|baredesk)\b", re.I), "Baredesk"),
    (re.compile(r"\b(?:tenfold|tem\s+fold|ten\s+fold)\b", re.I), "Ten Fold"),
    (re.compile(r"\b(?:xopifai|chopifai|shopifai|shopify)\b", re.I), "Shopify"),
    (re.compile(r"\b(?:guithub|git\s+hub|guit\s+hub)\b", re.I), "GitHub"),
    (re.compile(r"\b(?:faron|farol)\b", re.I), "Farol"),
    (re.compile(r"\b(?:notxe|notche)\b", re.I), "notch"),
    (re.compile(r"\b(?:kovel|covell)\b", re.I), "Kovel"),
    (re.compile(r"\b(?:auto\s+toma|autotoma)\b", re.I), "Auto Toma"),
]

# Matriz de risco explícita: apenas ações externas/irreversíveis/financeiras exigem confirmação
_NEGATED = re.compile(r"\b(sem|n[aã]o|nunca)\b[^,.;!?]*", re.I)

RISK_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "envio_externo",
        re.compile(
            r"\b(?:envi\w*|mand[ae]\w*|dispar\w*)\s+(?:j[aá]\s+|agora\s+)?"
            r"(?:um\s+|uma\s+|o\s+|a\s+)?(?:e-?mail|email|whatsapp|sms|mensagem)\s+"
            r"(?:agora\s+|j[aá]\s+)?(?:a|ao|[aà]|para)\s+",
            re.I,
        ),
        "Envio de mensagem ou email externo exige confirmação explícita.",
    ),
    (
        "apagar_dados",
        re.compile(
            r"\b(?:rm\s+-rf|reset\s+--hard|drop\s+table|"
            r"(?:apag\w*|elimin\w*|remov\w*)\s+(?:definitivamente\s+)?(?:ficheiro|pasta|base\s+de\s+dados|tabela|tudo|todos\s+os\s+leads))\b",
            re.I,
        ),
        "Eliminação irreversível de ficheiros ou dados exige confirmação explícita.",
    ),
    (
        "git_perigoso",
        re.compile(r"\b(?:force\s+push|push\s+--force|push\s+(?:para\s+)?(?:a\s+)?main)\b", re.I),
        "Alteração forçada ou push para main exige confirmação explícita.",
    ),
    (
        "dinheiro",
        re.compile(
            r"\b(?:pag[au]\w*\s+(?:agora|fatura|conta|dinheiro)|"
            r"compr[ae]\w*\s+(?:agora|online)|"
            r"transfer\w*\s+dinheiro|gast\w*\s+dinheiro)\b",
            re.I,
        ),
        "Ação financeira ou compra exige confirmação explícita.",
    ),
    (
        "publicacao_externa",
        re.compile(r"\bpublic\w*\s+(?:no\s+instagram|nas\s+redes|em\s+produ[cç][aã]o)\b", re.I),
        "Publicação externa em produção exige confirmação explícita.",
    ),
]

PROJECTS: dict[str, dict[str, str]] = {
    "baredesk-theme": {
        "name": "Baredesk (Shopify)",
        "repo": "SLayer-marco/baredesk-theme",
        "branch": "branch de trabalho atual (nunca force-push)",
        "context": "Loja Shopify Baredesk (secretárias e acessórios minimalistas), desenvolvida em colaboração com David Covell (Kovel) e David.",
        "validation": "Confirmar renderização limpa em desktop e mobile, 0 erros de consola/Liquid e diff limpo antes de commit em português.",
    },
    "auto-toma": {
        "name": "Auto Toma",
        "repo": "auto-toma",
        "branch": "branch de trabalho dedicada (separada do Farol)",
        "context": "Projeto separado Auto Toma (stand automóvel em Leiria).",
        "validation": "Validar localmente com 0 erros de consola e sem misturar código com o Hub Farol.",
    },
    "team-agent-rebrand": {
        "name": "Farol / Hub AMG (Ten Fold)",
        "repo": "/Users/marcogoucha/.team-agent/mac/team-agent-rebrand",
        "branch": "farol-rebrand (NUNCA tocar em main)",
        "context": "Assistente executivo Farol (FastAPI + SQLite ~/.team-agent/hub.db + frontend/hub/farol-painel.html + app macOS Agente AMG) para os negócios do Marco (Ten Fold CRM, Baredesk, Radar AMG).",
        "validation": "Testar sempre na porta 8010 com cópia da BD antes de promover para a porta 8000; confirmar HTTP 200, 0 erros JS/consola e 0 segredos no git status.",
    },
}


def normalize_voice(text: str) -> str:
    """Limpa hesitações e corrige erros comuns de ditado PT-PT."""
    s = (text or "").strip()
    for pat, repl in VOICE_FIXES:
        s = pat.sub(repl, s)
    s = re.sub(r"^(?:olha|mano|tipo|ent[aã]o|pronto|ei|ok)[,\s]+", "", s, flags=re.I)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def classify_risk(text: str) -> dict[str, str]:
    """Classifica o nível de risco segundo a matriz de autonomia do Farol."""
    cleaned = _NEGATED.sub(" ", text or "")
    for category, pat, reason in RISK_RULES:
        if pat.search(cleaned):
            return {"level": "confirm", "category": category, "reason": reason}
    return {"level": "auto", "category": "interno", "reason": "Ação interna ou reversível autorizada em modo autónomo."}


def detect_project(text: str) -> str:
    low = (text or "").lower()
    if any(k in low for k in ("baredesk", "shopify", "pagina de produto", "página de produto", "clean desk", "loja")):
        return "baredesk-theme"
    if any(k in low for k in ("auto toma", "autotoma", "stand", "carros")):
        return "auto-toma"
    return "team-agent-rebrand"


def _extract_core_request(text: str) -> str:
    s = normalize_voice(text)
    s = re.sub(
        r"^(?:manda|envia|cria|faz|gera|escreve|passa|diz|pede)\s+"
        r"(?:uma?\s+)?(?:prompt\s+)?(?:para\s+o|pro|ao|para|no)?\s*"
        r"(?:Claude\s*Code|Claude)\s*(?:para\s+|a\s+|que\s+|sobre\s+|:|-)?\s*",
        "",
        s,
        flags=re.I,
    ).strip(" .:-")
    return s or normalize_voice(text)


def compile_prompt(raw_voice: str, target_hint: str = "") -> dict[str, Any]:
    """Compila uma frase solta de voz numa prompt estruturada de 5 secções para o Claude Code."""
    normalized = normalize_voice(raw_voice)
    core = _extract_core_request(normalized)
    proj_key = target_hint if target_hint in PROJECTS else detect_project(normalized)
    proj = PROJECTS[proj_key]

    title = (core[:72].rstrip(" .,") + ("..." if len(core) > 72 else "")) if core else "Tarefa para Claude Code"
    objetivo = core[0].upper() + core[1:] if core else normalized

    prompt_text = (
        f"OBJETIVO\n"
        f"{objetivo}.\n\n"
        f"CONTEXTO\n"
        f"- Projeto: {proj['name']}\n"
        f"- Repositório: {proj['repo']}\n"
        f"- Branch obrigatória: {proj['branch']}\n"
        f"- Enquadramento: {proj['context']}\n"
        f"- Pedido original do Marco (normalizado): \"{normalized}\"\n\n"
        f"REGRAS\n"
        f"- Responder e documentar em Português de Portugal (pt-PT), direto e sem enchimento.\n"
        f"- Design sóbrio, legível e profissional; ZERO emojis e ZERO prova social ou dados inventados.\n"
        f"- Fazer backup antes de alterar ficheiros críticos; nunca tocar em main nem commitar segredos, .env, tokens ou skills privadas.\n"
        f"- Executar alterações internas de forma autónoma sem pedir cliques desnecessários; parar apenas antes de envios externos, pagamentos ou eliminação irreversível.\n\n"
        f"ENTREGÁVEL\n"
        f"- Implementação completa e funcional de: {objetivo}.\n"
        f"- Lista objetiva dos ficheiros alterados, resumo técnico curto e estado pronto para commit em português.\n\n"
        f"VALIDAÇÃO\n"
        f"- {proj['validation']}\n"
        f"- Verificar ausência de regressões nos fluxos existentes e confirmar saída limpa antes de concluir."
    )

    return {
        "project": proj_key,
        "project_name": proj["name"],
        "title": title,
        "normalized": normalized,
        "prompt": prompt_text,
        "risk": classify_risk(normalized),
    }
