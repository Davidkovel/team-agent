"""Gancho SessionStart do Claude Code: põe no início de cada sessão as conversas recentes com o AMG KID.

Só leitura de ~/.codex neste Mac, sem rede e sem modelo, ~400 tokens. Nunca falha o arranque.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("AMG_HANDOFF_AGENT", "claude")
try:
    from app.kid_conversas import resumo_arranque
    print(resumo_arranque())
except Exception as e:  # noqa: BLE001
    print(f"AMG KID: não consegui ler as conversas ({type(e).__name__}).")
