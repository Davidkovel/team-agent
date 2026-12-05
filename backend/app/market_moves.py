"""BTC/ETH movement on Binance Spot: compare completed one-minute closes."""
import math

MINUTE_MS = 60_000
WINDOWS = {"move5": 5, "move15": 15}
ASSETS = {"BINANCE:BTCUSDT": "BTC/USDT", "BINANCE:ETHUSDT": "ETH/USDT"}
COOLDOWN_MINUTES = 30
KLINES_URL = "https://data-api.binance.vision/api/v3/klines"


def movement(rows, minutes: int, now_ms: int):
    """Only the latest completed minute, with every sampled minute present.
    Return the current and preceding rolling returns, not a candle's open-to-close change.
    """
    if minutes not in WINDOWS.values() or not isinstance(rows, list):
        return None
    latest = now_ms // MINUTE_MS * MINUTE_MS - 1
    oldest = latest - (minutes + 1) * MINUTE_MS
    closes = {}
    for row in rows:
        try:
            if not isinstance(row[0], int) or not isinstance(row[6], int):
                continue
            start, end = row[0], row[6]
            price = float(row[4])
            if (oldest <= end <= latest and end % MINUTE_MS == MINUTE_MS - 1
                    and end - start == MINUTE_MS - 1 and math.isfinite(price) and price > 0):
                if end in closes:
                    return None
                closes[end] = price
        except (IndexError, ValueError, TypeError, KeyError, OverflowError):
            continue
    if len(closes) != minutes + 2:
        return None
    before, price = closes[latest - minutes * MINUTE_MS], closes[latest]
    previous = closes[latest - MINUTE_MS] / closes[oldest] - 1
    pct = (price / before - 1) * 100
    if not math.isfinite(pct) or not math.isfinite(previous):
        return None
    return latest, before, price, round(pct, 8), round(previous * 100, 8)


def crossed(pct: float, previous: float, threshold: float) -> bool:
    return ((pct >= threshold and previous < threshold)
            or (pct <= -threshold and previous > -threshold))
