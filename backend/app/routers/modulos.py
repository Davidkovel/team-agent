"""`/api/modulos`: o Arquivo do Hub (`app/modulos.py`). Ler é para todos; ligar/desligar só no próprio PC."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .. import modulos
from ..security import current_user

router = APIRouter(prefix="/api/modulos", tags=["modulos"])


class Switch(BaseModel):
    id: str
    on: bool


def _local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1") or host.startswith("100.") or host.startswith("fd7a:")


@router.get("")
async def listing(request: Request, user=Depends(current_user)):
    return {"mods": modulos.listing(), "avisos": modulos.avisos(), "can": _local(request)}


@router.post("")
async def switch(body: Switch, request: Request, user=Depends(current_user)):
    if not _local(request):
        raise HTTPException(403, "Só no próprio PC (ou no telemóvel dele).")
    try:
        if body.id.startswith("aviso:"):
            modulos.switch_aviso(body.id[6:], body.on)
        else:
            modulos.switch(body.id, body.on)
    except KeyError:
        raise HTTPException(404, "Módulo desconhecido")
    return {"mods": modulos.listing(), "avisos": modulos.avisos(), "can": True}
