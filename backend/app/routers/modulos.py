"""`/api/modulos`: as alavancas do Hub (`app/modulos.py`), na Consola (#/arquivo) e no widget. Ler é para todos; ligar/desligar
só no próprio PC."""
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from .. import modulos
from ..security import current_user
from .local import only_local

router = APIRouter(prefix="/api/modulos", tags=["modulos"])


class Switch(BaseModel):
    id: str
    on: bool


def _local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1") or host.startswith("100.") or host.startswith("fd7a:")


def _state(can: bool) -> dict:
    return {"mods": modulos.listing(), "avisos": modulos.avisos(), "can": can, "antes": modulos.can_restart()}


def _flip(body: Switch) -> dict:
    try:
        if body.id == "tudo":
            modulos.engine(body.on)
        elif body.id.startswith("aviso:"):
            modulos.switch_aviso(body.id[6:], body.on)
        else:
            modulos.switch(body.id, body.on)
    except KeyError:
        raise HTTPException(404, "Módulo desconhecido")
    return _state(True)


@router.get("")
async def listing(request: Request, user=Depends(current_user)):
    return _state(_local(request))


@router.post("")
async def switch(body: Switch, request: Request, user=Depends(current_user)):
    if not _local(request):
        raise HTTPException(403, "Só no próprio PC (ou no telemóvel dele).")
    return _flip(body)


@router.get("/widget", dependencies=[Depends(only_local)])
async def widget_listing():
    """O cartão «Consola» do widget deste PC (sem conta: só a partir do próprio computador)."""
    return _state(True)


@router.post("/widget", dependencies=[Depends(only_local)])
async def widget_switch(body: Switch, x_team_widget: str | None = Header(None)):
    if x_team_widget != "1":   # uma página aberta no browser não consegue pôr este cabeçalho noutro endereço
        raise HTTPException(403, "Só o widget.")
    return _flip(body)
