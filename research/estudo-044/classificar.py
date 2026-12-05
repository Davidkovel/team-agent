"""Registo auditável da janela fixada em PROTOCOLO.md: uma linha por publicação, sem modelo.

A classificação foi feita por leitura humana-assistida (Claude, uma leitura, 5 dez 2026) e está escrita
aqui à mão, publicação a publicação, para qualquer pessoa conferir com o link. Nada é inferido de imagens.
Saída: registo.csv (sem o texto do autor, só link, hora e classificação) e resumo.json.
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import importer  # noqa: E402

JANELA = ("2026-10-01", "2026-12-04")
VALIDACAO_DESDE = "2026-11-16"

# Relato posterior: resultado, posição já aberta ou fechada, «тейк/БУ/RR на личном». Inclui os 5 com SL/Entry/TP escritos.
RELATO = {
    111: "BU depois da entrada", 116: "resultado 23,6 RR", 126: "resultado 5,3 RR (imagem)", 129: "BU", 130: "BU",
    132: "fechou 5,9 RR", 133: "comentário pós-saída", 137: "resultado 2 RR", 146: "entrada não publicada antes, contada depois",
    147: "«a ideia funcionou»", 148: "já em posição, sem níveis", 149: "já em posição, sem níveis",
    151: "posição 30 RR, níveis só depois", 152: "imagem do resultado", 153: "imagem do resultado",
    159: "«tivemos reação», depois", 161: "comentário pós-movimento", 162: "comentário pós-movimento",
    163: "elogio a quem fez o short, depois", 164: "SL/Entry/TP escritos DEPOIS do resultado (8,9 RR)", 165: "imagem do resultado",
    167: "SL/Entry/TP escritos DEPOIS do resultado (7,7 RR)", 168: "gráfico do resultado",
    180: "SL/Entry/TP escritos DEPOIS do resultado (3,7 RR)", 181: "imagem do resultado",
    186: "SL/Entry/TP escritos DEPOIS do resultado (8,6 RR)", 187: "imagem do resultado", 193: "BU em posição já aberta",
    196: "parcial já feita", 198: "SL/Entry/TP escritos DEPOIS do resultado (9,8 RR, parciais)", 199: "imagem do resultado",
    200: "imagem do resultado", 209: "abriu e diz que não publicou antes", 210: "posição aberta", 211: "posição aberta",
    212: "parcial em posição", 213: "parcial em posição", 214: "gráfico da posição", 215: "fixações 17 e 19,6 RR",
    239: "resultado 5 RR", 240: "modelo de entrada mostrado depois", 241: "gráfico depois", 242: "imagem do resultado",
    252: "posição aberta", 253: "fecho no FTMO", 254: "imagem do resultado", 258: "«tirámos 3,710», depois",
    259: "posição no NFP contada depois",
}
# Setup incompleto: direção e algum nível ou zona antes do movimento, mas falta entrada, stop, alvo ou validade no texto.
INCOMPLETO = {
    110: ("long", "alvos 4,250/4,300; falta entrada e stop"), 113: ("long", "só imagem"), 121: ("?", "só imagem"),
    124: ("short", "«nível diário abaixo», sem números"), 125: ("?", "só imagem (repete #121)"), 128: ("?", "«Пробую», só imagem"),
    140: ("long", "só imagem"), 142: ("long", "só imagem (repete #140)"), 143: ("?", "nível 4,008 a testar; sem direção nem stop"),
    144: ("?", "só imagem"), 154: ("?", "teste RBS 1H, só imagem"), 155: ("long", "zona 4,100; falta stop e alvo"),
    169: ("?", "só imagem"), 173: ("short", "alvo 3,800; falta entrada e stop"), 176: ("?", "só imagem"),
    179: ("?", "«Пробую 3,7 RR», só imagem"), 184: ("short", "zona 3,745–3,750, alvo 3,700; falta stop"),
    189: ("short", "alvo 3,600; falta entrada e stop"), 192: ("?", "só imagem"), 201: ("short", "zona 3,680/3,700, alvo 3,500; falta stop; diz que não opera"),
    216: ("?", "só imagem"), 217: ("?", "só imagem"), 218: ("?", "só imagem"), 229: ("long", "zona 3,650–3,685, alvos 3,725/3,750; falta stop"),
    233: ("?", "só imagem"), 235: ("long", "só imagem; 8–15 RR sem níveis"), 238: ("?", "«Пробую 5 RR», só imagem"),
    245: ("short", "zona 3,645–3,660, alvo 3,600–3,610; falta stop"), 248: ("long", "rompimento SBR 4H, alvo 3,700; falta entrada e stop"),
    250: ("long", "3,650 e 3,700 como alvos; falta entrada e stop"), 251: ("?", "«Пробую», só imagem"),
    256: ("long", "zona 3,645–3,650, alvo 3,710–3,725; falta stop; diz que não opera"),
}


def main(out=Path(__file__).parent):
    base = Path.home() / ".team-agent" / "estudo044"
    rows = [r for r in importer.latest(base, "livetrading044") if JANELA[0] <= r["at_utc"][:10] <= JANELA[1]]
    meta = json.loads((base / "livetrading044.meta.json").read_text())
    reg = []
    for r in rows:
        i = r["id"]
        if i in RELATO:
            cls, why, side = "relato_posterior", RELATO[i], ""
        elif i in INCOMPLETO:
            side, why = INCOMPLETO[i]
            cls = "setup_incompleto"
        else:
            cls, why, side = "leitura", "opinião, contexto ou conversa sem direção operável", ""
        reg.append({"id": i, "link": r["url"], "hora_utc": r["at_utc"], "bloco": "validacao" if r["at_utc"][:10] >= VALIDACAO_DESDE else "desenvolvimento",
                    "classe": cls, "lado": side, "motivo": why, "imagem": bool(r["photos"]), "tradingview": len(r["tradingview"]),
                    "editada": r["edited"], "estado_backtest": "nao_testavel", "resultado_R": ""})
    with (out / "registo.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(reg[0]))
        w.writeheader()
        w.writerows(reg)
    count = lambda c: sum(x["classe"] == c for x in reg)
    resumo = {
        "janela_utc": JANELA, "canal": "livetrading044", "publicacoes": len(reg),
        "ids_em_falta_no_canal": [i for i in meta["missing_ids"] if 108 <= i <= 259],
        "leitura": count("leitura"), "setup_incompleto": count("setup_incompleto"), "relato_posterior": count("relato_posterior"),
        "setup_testavel": count("setup_testavel"), "editadas": sum(x["editada"] for x in reg),
        "resultado": "sem resultado: zero setups testáveis publicados antes do movimento",
        "lido_em_utc": meta["read_at_utc"],
    }
    (out / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1))
    # O que a aba Backtest do Estudo 044 mostra (frontend/hub/estudo044-auditoria.json): números e links, sem texto do autor.
    zonas = json.loads((out / "zonas.json").read_text()) if (out / "zonas.json").exists() else []
    ui = {**resumo, "protocolo_commit": "5597450", "copy_trading_aviso": "Os 9 trades do Copy Trading vêm de relatos depois do fecho "
          "(7) ou de níveis lidos em imagens (2): repetem o RR que o autor contou, não medem nada.",
          "fontes": [{"nome": "t.me/s/livetrading044", "estado": "lido (público)"}, {"nome": "t.me/s/traderO44", "estado": "lido (público), referência"},
                     {"nome": "Discord VART Family", "estado": "inacessível: sem sessão autorizada"}],
          "incompletos": [{k: x[k] for k in ("id", "link", "hora_utc", "lado", "motivo")} for x in reg if x["classe"] == "setup_incompleto"],
          "zonas_hipotese_claude": zonas}
    (out.parents[1] / "frontend" / "hub" / "estudo044-auditoria.json").write_text(json.dumps(ui, ensure_ascii=False, indent=1))
    return resumo


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=1))
