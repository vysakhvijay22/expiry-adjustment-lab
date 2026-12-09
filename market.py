"""Make a demo session or fetch one expired chain through Bhav."""

from datetime import datetime, timedelta, timezone
from math import isfinite

from replay import Candle, Setup

IST = timezone(timedelta(hours=5, minutes=30), "IST")
INDEX_KEYS = {"NIFTY": "NSE_INDEX|Nifty 50", "SENSEX": "BSE_INDEX|SENSEX"}


def candles(rows):
    parsed = {}
    for stamp, opening, high, low, closing, volume, *_ in rows:
        when = datetime.fromisoformat(stamp)
        if when.tzinfo is None:
            raise ValueError("An Upstox candle is missing its time zone.")
        values = tuple(map(float, (opening, high, low, closing, volume)))
        if not all(isfinite(value) and value >= 0 for value in values):
            raise ValueError("An Upstox candle contains an invalid price or volume.")
        when = when.astimezone(IST)
        if when in parsed:
            raise ValueError(f"Duplicate candle at {when:%d %b %H:%M}.")
        parsed[when] = Candle(*values)
    return parsed


def fetch_upstox(client, index, expiry, start, end, setup):
    underlying = INDEX_KEYS[index]
    contracts = client.get_expired_contracts(underlying, expiry)
    lookup = {(item.strike, item.option_type): item.instrument_key for item in contracts}
    missing = setup.contracts - lookup.keys()
    if missing:
        labels = ", ".join(f"{strike} {kind}" for strike, kind in sorted(missing))
        raise ValueError(f"Upstox did not return these contracts for the expiry: {labels}.")

    spot = candles(client.get_index_candles(underlying, "1minute", start, end))
    if not spot:
        raise ValueError("Upstox returned no index candles in this date range.")
    market = {}
    for contract in sorted(setup.contracts):
        rows = client.get_expired_option_candles(lookup[contract], "1minute", start, end)
        market[contract] = candles(rows)
    return spot, market


def demo():
    entry = datetime(2026, 11, 24, 10, 0, tzinfo=IST)
    exit_time = entry.replace(hour=15, minute=15)
    setup = Setup(24900, 25100, 50, 3, 65)
    spot = {}
    market = {contract: {} for contract in setup.contracts}
    for minute in range(316):
        when = entry + timedelta(minutes=minute)
        # Drift into the short call, then reverse. All prices here are invented.
        drift = min(minute, 135) * 0.93 - max(0, minute - 135) * 0.70
        price = 25000 + drift + (minute % 11 - 5) * 0.6
        spot[when] = Candle(price, price + 3, price - 3, price + 1)
        for strike, kind in market:
            intrinsic = max(0, price - strike if kind == "CE" else strike - price)
            distance = abs(price - strike)
            time_value = (13 + 41 * (1 - minute / 316)) / (1 + distance / 95)
            premium = round(intrinsic + time_value, 2)
            market[strike, kind][when] = Candle(premium, premium + 1, max(0, premium - 1), premium, 100)
    return spot, market, setup, entry, exit_time
