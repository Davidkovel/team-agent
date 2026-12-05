import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import market_moves as m, services
from app.db import Base
from app.models import MarketItem, Notification, User
from app.routers import trading


def candles(now, price=102):
    start = now // m.MINUTE_MS * m.MINUTE_MS
    return [[start + i * m.MINUTE_MS, "", "", "", str(price if i == -1 else 100),
             "", start + (i + 1) * m.MINUTE_MS - 1] for i in range(-17, 1)]


@pytest.mark.parametrize("price,expected", [(102, 2), (98, -2), (100, 0)])
def test_latest_closed_minute_and_window(price, expected):
    now = 1_800_000_005_000
    rows = candles(now, price)
    rows[-1][4] = "9999"  # unfinished candle never counts
    for minutes in (5, 15):
        assert m.movement(rows, minutes, now)[1:] == (100, price, expected, 0)


@pytest.mark.parametrize("failure", ["gap", "duplicate", "stale", "bad"])
def test_no_stale_or_incomplete_series(failure):
    now = 1_800_000_005_000
    rows = candles(now)
    if failure == "gap":
        rows.pop(-4)
    if failure == "duplicate":
        rows.append(rows[-2])
    if failure == "stale":
        rows.pop()  # the provider stopped sending completed minutes
        now += m.MINUTE_MS
    if failure == "bad":
        rows[-2][4] = "Infinity"
    assert m.movement(rows, 5, now) is None


def test_crossing_not_repeated():
    assert m.crossed(2, 1.99, 2)
    assert m.crossed(-2, -1.99, 2)
    assert m.crossed(-2, 2.2, 2)
    assert not m.crossed(2.4, 2.1, 2)
    assert not m.crossed(-2.4, -2.1, 2)
    assert not m.crossed(1.99, 0, 2)


def test_rules_feed_and_cooldown_are_private(monkeypatch):
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(key, raising=False)

    async def verify():
        db_engine = create_async_engine("sqlite+aiosqlite://")
        async with db_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session = async_sessionmaker(db_engine, expire_on_commit=False)
        calls, outgoing = [], []

        async def sample(self, url, params, timeout):
            import httpx
            assert url == m.KLINES_URL
            calls.append(params["symbol"])
            assert params["endTime"] % m.MINUTE_MS == m.MINUTE_MS - 1
            return httpx.Response(200, json=candles(params["endTime"] + 1)[:-1], request=httpx.Request("GET", url))

        async def publish(kind, user_id):
            outgoing.append((kind, user_id))

        async def no_external_push(*args, **kwargs):
            pass

        async def no_market_data(*args):
            return []

        async def no_agent(*args):
            return False

        monkeypatch.setattr(trading.httpx.AsyncClient, "get", sample)
        monkeypatch.setattr(services.rt, "publish", publish)
        monkeypatch.setattr(services.push, "to_people", no_external_push)
        monkeypatch.setattr(trading, "focus_quotes", no_market_data)
        monkeypatch.setattr(trading, "quotes", no_market_data)
        monkeypatch.setattr(trading, "agent_connected", no_agent)
        async with session() as db:
            me = User(username="mark", display_name="Test", role="member", password_hash="fixture")
            peer = User(username="peer", display_name="Other test", role="member", password_hash="fixture")
            db.add_all([me, peer])
            await db.commit()
            body = trading.ItemIn(kind="alert", symbol="BINANCE:ETHUSDT", op="move5", value=2, note="privada")
            first = await trading.add_item(body, me, db)
            same = await trading.add_item(body, me, db)
            assert first["id"] == same["id"]
            await trading.add_item(body.model_copy(update={"op": "move15"}), me, db)
            with pytest.raises(trading.HTTPException):
                await trading.add_item(body.model_copy(update={"symbol": "OANDA:XAUUSD"}), me, db)
            items = await trading.my_items(db, me)
            await db.commit()
            await trading._movement_alerts(db, me, items)
            assert not outgoing  # do not announce a move completed before the rule existed
            for i in items:
                i.created_at = datetime.now(timezone.utc) - timedelta(minutes=2)
            await db.commit()
            await trading._movement_alerts(db, me, items)
            await trading._movement_alerts(db, me, items)
            rows = (await db.execute(select(Notification))).scalars().all()
            assert len(rows) == 1
            assert rows[0].user_id == me.id
            assert rows[0].title == "ETH/USDT +2,00% em 5 min"
            assert "Binance Spot" in rows[0].body and "privada" not in rows[0].body
            assert "é uma entrada" in rows[0].body
            assert outgoing == [("notification", me.id)]
            assert calls == ["ETHUSDT"] * 3
            assert len((await trading.board(me, db))["recent_moves"]) == 1
            assert (await trading.board(peer, db))["recent_moves"] == []
        await db_engine.dispose()

    asyncio.run(verify())
