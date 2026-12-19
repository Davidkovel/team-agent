"""As alavancas da Consola: o que nasce ligado, o que nasce parado, e o START/STOP que repõe o que estava a andar."""
import pytest


@pytest.fixture
def mods(tmp_path, monkeypatch):
    from app import modulos
    monkeypatch.setattr(modulos, "FILE", tmp_path / "modulos.json")
    monkeypatch.setattr(modulos, "_factories", {})
    monkeypatch.setattr(modulos, "_tasks", {})
    return modulos


def test_de_origem_e_arquivo(mods):
    assert mods.on("robos") and not mods.on("memes")   # os robôs de quem os usa não param sozinhos
    mods.switch("robos", False)
    mods.switch("memes", True)
    assert not mods.on("robos") and mods.on("memes")
    mods.switch("robos", True)
    assert mods.on("robos")
    with pytest.raises(KeyError):
        mods.switch("nada", True)


def test_start_stop(mods):
    mods.switch("gap", False)
    mods.switch_aviso("etsy", True)
    antes = {m["id"] for m in mods.listing() if m["on"]}
    mods.engine(False)
    assert not any(m["on"] for m in mods.listing()) and mods.muted("etsy") and mods.can_restart()
    mods.engine(False)   # carregar duas vezes não apaga a memória do que estava
    mods.engine(True)
    assert {m["id"] for m in mods.listing() if m["on"]} == antes and not mods.muted("etsy") and not mods.can_restart()


def test_o_ciclo_para_e_volta_sem_reiniciar(mods):
    import asyncio

    async def corre():
        vivo = []

        async def ciclo():
            vivo.append(1)
            try:
                await asyncio.Event().wait()
            finally:
                vivo.pop()
        mods.switch("sala", False)
        mods.register("sala", ciclo)
        await asyncio.sleep(0)
        assert not vivo
        mods.switch("sala", True)
        await asyncio.sleep(0)
        assert vivo
        mods.switch("sala", False)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not vivo
    asyncio.run(corre())


def test_porta_do_widget(mods):
    from fastapi import HTTPException
    from app.routers import modulos as r
    import asyncio
    with pytest.raises(HTTPException):
        asyncio.run(r.widget_switch(r.Switch(id="gap", on=False), x_team_widget=None))
    out = asyncio.run(r.widget_switch(r.Switch(id="gap", on=False), x_team_widget="1"))
    assert not next(m for m in out["mods"] if m["id"] == "gap")["on"]
