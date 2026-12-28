"""Motor de Pesquisa Profunda e Fluxo Comercial Direto Ten Fold para o Farol.

1. Pesquisa web real (Tavily/Perplexity se chave existir no ambiente; caso contrário DuckDuckGo HTML/Lite
   + leitura paralela de páginas reais com httpx) + síntese objetiva em PT-PT pelo Sonnet.
   Nunca abre separadores no Chrome quando o utilizador pede pesquisa.
2. Fluxo Comercial Direto Ten Fold: cruza CRM + Radar reais em hub.db com pesquisa web real
   e devolve dossiê acionável + primeiro guião de chamada/mensagem pronto a usar (sem envio externo).
"""
from __future__ import annotations

import asyncio
import html
import logging
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from . import farol as F
from . import farol_mind as mind

log = logging.getLogger(__name__)

_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
CACHE_TTL = 15 * 60
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _env_key(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if val:
        return val
    for path in (Path.home() / ".team-agent" / ".env", Path.home() / ".team-agent" / "mac" / ".env"):
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith(f"{name}="):
                    v = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v
        except OSError:
            continue
    return ""


def _strip_html(raw: str) -> str:
    s = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header|iframe)[^>]*>.*?</\1>", " ", raw)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _unwrap_ddg_url(href: str) -> str:
    href = html.unescape(href or "").strip()
    if href.startswith("//"):
        href = "https:" + href
    if "duckduckgo.com/l/?" in href:
        qs = parse_qs(urlparse(href).query)
        if qs.get("uddg"):
            return unquote(qs["uddg"][0])
    return href


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


async def _search_tavily(query: str, key: str, max_results: int = 4) -> list[dict[str, str]]:
    async with httpx.AsyncClient(timeout=8.0) as client:
        r = await client.post(
            "https://api.tavily.com/search",
            json={"api_key": key, "query": query, "max_results": max_results, "include_answer": False},
        )
        r.raise_for_status()
        data = r.json()
        out = []
        for item in data.get("results") or []:
            u = (item.get("url") or "").strip()
            if u.startswith("http"):
                out.append({
                    "title": (item.get("title") or _domain(u))[:140],
                    "url": u,
                    "domain": _domain(u),
                    "snippet": (item.get("content") or "")[:900],
                })
        return out[:max_results]




def _clean_search_query(query: str) -> str:
    q = (query or "").strip()
    q = re.sub(r"^(?:\d+\s+)?(?:concorrentes|exemplos|lojas|empresas|alternativas|op[cç][oõ]es)\s+(?:de|da|do|em|para)\s+", "", q, flags=re.I)
    q = re.sub(r"^(?:o\s+que\s+(?:faz|e|[eé])\s+(?:a|o)?\s*)", "", q, flags=re.I)
    q = re.sub(r"\s+", " ", q).strip()
    # Bing RSS responde muito melhor a termos limpos sem acentos perdidos em encoding
    return F.fold(q) or q


async def _search_bing_rss(query: str, max_results: int = 4) -> list[dict[str, str]]:
    import xml.etree.ElementTree as ET
    from urllib.parse import quote_plus
    headers = {"User-Agent": _UA, "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8"}
    url = f"https://www.bing.com/search?q={quote_plus(_clean_search_query(query))}&format=rss&mkt=pt-PT"
    out: list[dict[str, str]] = []
    try:
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=True, headers=headers) as client:
            r = await client.get(url)
            if r.status_code != 200 or "<item>" not in r.text:
                return out
            root = ET.fromstring(r.text)
            for item in root.findall(".//item"):
                link = (item.findtext("link") or "").strip()
                title = _strip_html(item.findtext("title") or "")
                desc = _strip_html(item.findtext("description") or "")
                if not link.startswith("http") or "bing.com" in link:
                    continue
                out.append({
                    "title": (title or _domain(link))[:140],
                    "url": link,
                    "domain": _domain(link),
                    "snippet": desc[:600],
                })
                if len(out) >= max_results:
                    break
    except Exception as e:
        log.warning("farol_research bing rss: %s", e)
    return out


async def _search_ddg(query: str, max_results: int = 4) -> list[dict[str, str]]:
    headers = {"User-Agent": _UA, "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8"}
    results: list[dict[str, str]] = []
    async with httpx.AsyncClient(timeout=6.0, follow_redirects=True, headers=headers) as client:
        try:
            r = await client.post("https://html.duckduckgo.com/html/", data={"q": query, "kl": "pt-pt"})
            if r.status_code == 200 and "result__a" in r.text:
                blocks = re.findall(
                    r'(?is)<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>'
                    r'(?:.*?<a[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>)?',
                    r.text,
                )
                for href, title_html, snip_html in blocks:
                    url = _unwrap_ddg_url(href)
                    if not url.startswith("http") or "duckduckgo.com" in url:
                        continue
                    results.append({
                        "title": _strip_html(title_html)[:140] or _domain(url),
                        "url": url,
                        "domain": _domain(url),
                        "snippet": _strip_html(snip_html)[:500],
                    })
                    if len(results) >= max_results:
                        break
        except Exception as e:
            log.warning("farol_research ddg html: %s", e)

        if not results:
            try:
                r = await client.post("https://lite.duckduckgo.com/lite/", data={"q": query, "kl": "pt-pt"})
                if r.status_code == 200:
                    links = re.findall(r'(?is)<a[^>]*class="result-link"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', r.text)
                    snips = re.findall(r'(?is)<td[^>]*class="result-snippet"[^>]*>(.*?)</td>', r.text)
                    for i, (href, title_html) in enumerate(links):
                        url = _unwrap_ddg_url(href)
                        if not url.startswith("http") or "duckduckgo.com" in url:
                            continue
                        results.append({
                            "title": _strip_html(title_html)[:140] or _domain(url),
                            "url": url,
                            "domain": _domain(url),
                            "snippet": _strip_html(snips[i])[:500] if i < len(snips) else "",
                        })
                        if len(results) >= max_results:
                            break
            except Exception as e:
                log.warning("farol_research ddg lite: %s", e)
    return results[:max_results]


async def _fetch_page(client: httpx.AsyncClient, url: str) -> str:
    try:
        r = await client.get(url, timeout=4.0)
        if r.status_code >= 400:
            return ""
        ctype = (r.headers.get("content-type") or "").lower()
        if "text/html" not in ctype and "text/plain" not in ctype:
            return ""
        return _strip_html(r.text)[:2200]
    except Exception:
        return ""


async def _enrich_pages(items: list[dict[str, str]]) -> list[dict[str, str]]:
    if not items:
        return items
    headers = {"User-Agent": _UA, "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8"}
    async with httpx.AsyncClient(timeout=4.5, follow_redirects=True, headers=headers) as client:
        pages = await asyncio.gather(*[_fetch_page(client, it["url"]) for it in items[:3]], return_exceptions=True)
    for i, text in enumerate(pages):
        if isinstance(text, str) and len(text) > 120:
            items[i]["page_text"] = text
    return items


async def _synthesize(system: str, prompt: str, fallback_text: str) -> str:
    try:
        raw, _ = await mind.ask(system, prompt, "sonnet", F.HOME / "brain", timeout=22, tools="")
        cleaned = (raw or "").strip()
        if cleaned:
            return cleaned
    except Exception as e:
        log.warning("farol_research synthesize sonnet failed: %s", e)
    return fallback_text


def _clean_spoken(text: str, max_sentences: int = 3) -> str:
    s = re.sub(r"https?://\S+", "", text or "")
    s = re.sub(r"[#*\x60_\[\]]+", "", s)
    lines = [ln.strip("-• ") for ln in s.splitlines() if ln.strip() and not ln.strip().lower().startswith("fontes")]
    joined = " ".join(lines)
    sents = re.split(r"(?<=[.!?])\s+", joined)
    out = " ".join(sents[:max_sentences]).strip()
    return out[:360] if out else "Pesquisa concluída. Os detalhes e as fontes estão no painel."


async def research(query: str, max_results: int = 4) -> dict[str, Any]:
    """Executa pesquisa web profunda e devolve síntese PT-PT + fontes reais verificadas."""
    started = time.monotonic()
    q = (query or "").strip()
    key_norm = F.fold(q)
    cached = _CACHE.get(key_norm)
    if cached and (time.time() - cached[0]) < CACHE_TTL:
        res = dict(cached[1])
        res["cached"] = True
        res["ms"] = round((time.monotonic() - started) * 1000)
        return res

    tavily_key = _env_key("TAVILY_API_KEY")
    provider = "duckduckgo+httpx"
    items: list[dict[str, str]] = []

    if tavily_key:
        try:
            items = await _search_tavily(q, tavily_key, max_results=max_results)
            provider = "tavily"
        except Exception as e:
            log.warning("farol_research tavily failed: %s", e)

    if not items:
        items = await _search_bing_rss(q, max_results=max_results)
        if items:
            provider = "bing-rss+httpx"
        else:
            items = await _search_ddg(q, max_results=max_results)
        items = await _enrich_pages(items)

    sources = [{"title": it["title"], "url": it["url"], "domain": it["domain"]} for it in items]

    if not items:
        msg = f"Não obtive resultados web verificados agora para «{q}». Tenta refinar os termos ou verificar a ligação."
        return {
            "query": q,
            "say": msg,
            "summary": msg,
            "sources": [],
            "provider": provider,
            "cached": False,
            "ms": round((time.monotonic() - started) * 1000),
        }

    context_blocks = []
    for idx, it in enumerate(items, 1):
        excerpt = it.get("page_text") or it.get("snippet") or ""
        context_blocks.append(f"[{idx}] {it['title']} ({it['url']})\n{excerpt[:1200]}")

    fallback_bullets = "\n".join(
        f"- {it['title']}: {(it.get('snippet') or it.get('page_text', '')[:180]).strip()} ({it['domain']})"
        for it in items[:5]
    )

    system = (
        "És o motor de pesquisa executiva do Farol. Responde SEMPRE em Português de Portugal (pt-PT), "
        "direto, sóbrio e sem emojis. Usa APENAS os factos presentes nas fontes fornecidas. "
        "Se um preço ou dado não estiver nas fontes, diz explicitamente que não foi confirmado nas páginas lidas. "
        "Formato obrigatório:\n"
        "RESUMO_VOZ: 2 frases curtas e claras para ler em voz alta (sem URLs nem markdown).\n"
        "PONTOS:\n"
        "- Máximo 5 pontos objetivos com factos, nomes e números reais encontrados."
    )
    prompt = f"Pedido de pesquisa: {q}\n\nFontes recolhidas agora:\n" + "\n\n".join(context_blocks)
    synth = await _synthesize(system, prompt, f"RESUMO_VOZ: Encontrei {len(items)} fontes relevantes sobre {q}. Os pontos principais estão no painel.\nPONTOS:\n{fallback_bullets}")

    say = ""
    summary = synth
    m_say = re.search(r"RESUMO_VOZ:\s*(.+?)(?:\nPONTOS:|$)", synth, re.S | re.I)
    m_pts = re.search(r"PONTOS:\s*(.+)", synth, re.S | re.I)
    if m_say:
        say = _clean_spoken(m_say.group(1).strip(), max_sentences=3)
    if m_pts:
        summary = m_pts.group(1).strip()
    if not say:
        say = _clean_spoken(summary, max_sentences=2)

    out = {
        "query": q,
        "say": say,
        "summary": summary,
        "sources": sources,
        "provider": provider,
        "cached": False,
        "ms": round((time.monotonic() - started) * 1000),
    }
    _CACHE[key_norm] = (time.time(), out)
    return out


def _pick_crm_lead(target: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Encontra o lead no CRM ou Radar pelo nome, ou escolhe o melhor lead prioritário da Ten Fold."""
    from . import crm as CRM

    b = CRM.board()
    leads = b.get("leads") or []
    radar = b.get("radar") or []
    q = F.fold(target).strip()

    best_mode = not q or bool(re.search(r"\b(melhor|top|prioritari|mais quente|proximo|seguinte|ten fold)\b", q))
    if best_mode:
        def _score(l: dict[str, Any]) -> tuple[int, int]:
            st = 1 if l.get("stage") in ("novo", "respondeu", "proposta") else 0
            pts = 0
            for a in l.get("atividades") or []:
                m = re.search(r"(\d{2,3})/100", str(a.get("texto") or ""))
                if m:
                    pts = max(pts, int(m.group(1)))
            return (st, pts * 10 + min(int(l.get("parado") or 0), 60))

        ordered = sorted(leads, key=_score, reverse=True)
        lead = ordered[0] if ordered else None
        rad = None
        if lead:
            ln = F.fold(lead.get("nome") or "")
            rad = next((r for r in radar if ln and ln in F.fold(r.get("nome") or "")), None)
        return lead, rad

    lead = next((l for l in leads if q in F.fold(f"{l.get('nome','')} {l.get('local','')}")), None)
    if not lead:
        words = [w for w in q.split() if len(w) >= 3]
        if words:
            lead = next((l for l in leads if all(w in F.fold(f"{l.get('nome','')} {l.get('local','')}") for w in words)), None)
    rad = next((r for r in radar if q in F.fold(f"{r.get('nome','')} {r.get('local','')}")), None)
    return lead, rad


async def tenfold_approach(target: str) -> dict[str, Any]:
    """Gera dossiê comercial acionável + guião PT-PT para um lead da Ten Fold (sem enviar nada)."""
    started = time.monotonic()
    lead, rad = await asyncio.to_thread(_pick_crm_lead, target)

    if lead:
        nome = lead.get("nome") or target.strip()
        local = lead.get("local") or "Portugal"
        ramo = lead.get("ramo_nome") or "empresa local"
        stage = lead.get("stage") or "novo"
        parado = lead.get("parado") or 0
        notas = "; ".join(str(a.get("texto") or "")[:160] for a in (lead.get("atividades") or [])[-3:])
        crm_ctx = f"CRM Ten Fold: {nome} ({ramo}, {local}) | Fase: {stage} | Parado há {parado} dias | Histórico: {notas or 'sem notas'}"
    else:
        nome = target.strip() or "Lead Ten Fold"
        local = "Leiria Portugal" if "leiria" not in target.lower() else ""
        crm_ctx = f"Nota CRM: «{nome}» ainda não está registado no CRM atual da Ten Fold; análise baseada na pesquisa web real."

    if rad:
        crm_ctx += f"\nRadar AMG: {rad.get('nome')} ({rad.get('local')}) | Pontuação: {rad.get('pontos','?')}/100 | Site: {rad.get('url') or rad.get('site') or 'não indicado'}"

    web_q = f"{nome} {local}".strip()
    web = await research(web_q, max_results=3)

    system = (
        "És o diretor comercial da agência Ten Fold (sites modernos, captação de clientes e automação para empresas em Portugal). "
        "Responde em Português de Portugal (pt-PT), direto, profissional e ZERO emojis. "
        "Não inventes factos nem contactos que não estejam no CRM ou nas fontes web. "
        "Produz um dossiê pronto a usar (NUNCA digas que já enviaste mensagem) com estas 4 secções exatas:\n"
        "QUEM SÃO\n"
        "FALHA DIGITAL ENCONTRADA\n"
        "ÂNGULO DE VENDA TEN FOLD\n"
        "GUIÃO DE PRIMEIRO CONTACTO (CHAMADA / WHATSAPP)"
    )
    prompt = (
        f"Alvo comercial: {nome}\n\n"
        f"Dados internos:\n{crm_ctx}\n\n"
        f"Pesquisa web real:\n{web['summary']}\n"
        f"Fontes: " + ", ".join(s["url"] for s in web["sources"])
    )
    fallback = (
        f"QUEM SÃO\n{crm_ctx}\n\n"
        f"FALHA DIGITAL ENCONTRADA\n{web['summary']}\n\n"
        f"ÂNGULO DE VENDA TEN FOLD\n"
        f"Propor renovação digital focada em conversão (site rápido mobile-first, formulário direto e captação local no Google).\n\n"
        f"GUIÃO DE PRIMEIRO CONTACTO (CHAMADA / WHATSAPP)\n"
        f"Bom dia, falo da Ten Fold. Estivemos a analisar a presença online da {nome} e identificámos melhorias rápidas para captar mais pedidos de contacto sem depender só de boca-a-boca. Posso enviar um diagnóstico curto de 2 minutos sem compromisso?"
    )
    dossier = await _synthesize(system, prompt, fallback)

    say = (
        f"Preparei o dossiê comercial da Ten Fold para {nome}. "
        f"Tens a análise digital e o guião de primeiro contacto prontos no painel para copiar; nada foi enviado."
    )
    return {
        "target": nome,
        "in_crm": bool(lead),
        "say": say,
        "dossier": dossier,
        "sources": web["sources"],
        "ms": round((time.monotonic() - started) * 1000),
    }
