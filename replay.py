"""Replay one condor three ways using the same entry and market candles."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import isfinite

MINUTE = timedelta(minutes=1)
HOLD, CLOSE, ADJUST = "Hold", "Close on touch", "Adjust half to iron fly"
POLICIES = (HOLD, CLOSE, ADJUST)
Contract = tuple[int, str]


@dataclass(frozen=True)
class Candle:
    open: float
    high: float
    low: float
    close: float
    volume: float = 0


@dataclass(frozen=True)
class Setup:
    short_put: int
    short_call: int
    strike_step: int
    wing_steps: int
    lot_size: int
    lots: int = 2
    fee: float = 20
    slippage: float = 0.5

    def __post_init__(self):
        if not 0 < self.short_put < self.short_call:
            raise ValueError("Enter a short put below the short call.")
        if min(self.strike_step, self.wing_steps, self.lot_size) <= 0 or self.lots < 2:
            raise ValueError("Use positive strike spacing, wing width and lot size, and at least two lots.")
        if self.short_put <= self.strike_step * self.wing_steps:
            raise ValueError("The long put strike must be positive.")
        if self.lots % 2:
            raise ValueError("Use an even number of lots so half can be adjusted.")
        if any(not isfinite(value) or value < 0 for value in (self.fee, self.slippage)):
            raise ValueError("Fee and slippage must be finite and non-negative.")

    @property
    def condor(self) -> dict[Contract, int]:
        width = self.strike_step * self.wing_steps
        return {
            (self.short_put - width, "PE"): self.lots,
            (self.short_put, "PE"): -self.lots,
            (self.short_call, "CE"): -self.lots,
            (self.short_call + width, "CE"): self.lots,
        }

    @property
    def contracts(self) -> set[Contract]:
        return self.condor.keys() | {(self.short_put, "CE"), (self.short_call, "PE")}

    def adjust(self, strike: int) -> dict[Contract, int]:
        position = self.condor
        opposite = "CE" if strike == self.short_put else "PE"
        old_strike = self.short_call if opposite == "CE" else self.short_put
        position[old_strike, opposite] += self.lots // 2
        position[strike, opposite] = -(self.lots // 2)
        return position


@dataclass(frozen=True)
class Fill:
    time: datetime
    action: str
    strike: int
    kind: str
    lots: int
    price: float
    fee: float


@dataclass
class Result:
    name: str
    position: dict[Contract, int] = field(default_factory=dict)
    cash: float = 0
    fills: list[Fill] = field(default_factory=list)
    marks: list[float | None] = field(default_factory=list)

    def move_to(self, target, market, when, setup):
        changes = {}
        for contract in sorted(self.position.keys() | target.keys()):
            lots = target.get(contract, 0) - self.position.get(contract, 0)
            if lots == 0:
                continue
            candle = market.get(contract, {}).get(when)
            if candle is None or candle.volume <= 0 or candle.open <= 0:
                strike, kind = contract
                raise ValueError(f"{self.name}: no usable {strike} {kind} fill at {when:%d %b %H:%M}.")
            slip = setup.slippage if lots > 0 else -setup.slippage
            changes[contract] = (lots, max(0, candle.open + slip))

        for (strike, kind), (lots, price) in changes.items():
            self.cash -= lots * setup.lot_size * price + setup.fee
            action = "Buy" if lots > 0 else "Sell"
            self.fills.append(Fill(when, action, strike, kind, abs(lots), price, setup.fee))
        self.position = target.copy()

    def mark(self, market, when, setup):
        value = self.cash
        for contract, lots in self.position.items():
            candle = market.get(contract, {}).get(when)
            if candle is None or candle.volume <= 0 or candle.close <= 0:
                self.marks.append(None)
                return
            value += lots * setup.lot_size * candle.close
        self.marks.append(value)


@dataclass
class Replay:
    times: list[datetime]
    spot: list[float | None]
    touch: datetime | None
    strike: int | None
    action_time: datetime | None
    results: list[Result]


def compare(spot, market, setup, entry, exit_time):
    if entry.tzinfo is None or exit_time.tzinfo is None:
        raise ValueError("Replay timestamps need a time zone.")
    if exit_time <= entry or exit_time.date() > entry.date() + timedelta(days=7):
        raise ValueError("Choose an exit after entry and within seven calendar days.")
    if entry not in spot or exit_time not in spot:
        raise ValueError("Spot data must contain both the entry and exit minute.")
    if not setup.short_put < spot[entry].open < setup.short_call:
        raise ValueError("Place the short strikes on either side of spot at entry.")

    # A missing spot bar could hide the first touch. Check each regular session.
    times = []
    day = entry.date()
    while day <= exit_time.date():
        day_bars = [moment for moment in spot if moment.date() == day]
        if day_bars:
            first = entry.replace(year=day.year, month=day.month, day=day.day, hour=9, minute=15)
            last = first.replace(hour=15, minute=29)
            moment = max(first, entry)
            while moment <= min(last, exit_time):
                if moment not in spot:
                    raise ValueError(f"Missing spot candle at {moment:%d %b %H:%M}.")
                times.append(moment)
                moment += MINUTE
        day += timedelta(days=1)
    if not times or times[0] != entry or times[-1] != exit_time:
        raise ValueError("Choose entry and exit between 09:15 and 15:29 IST.")

    results = [Result(name) for name in POLICIES]
    for result in results:
        result.move_to(setup.condor, market, entry, setup)

    touch = strike = action_time = None
    targets = ({}, {})
    for index, moment in enumerate(times):
        if moment == exit_time:
            for result in results:
                result.move_to({}, market, moment, setup)
        elif moment == action_time:
            for result, target in zip(results[1:], targets):
                result.move_to(target, market, moment, setup)

        for result in results:
            result.mark(market, moment, setup)
        if touch is not None or moment >= exit_time:
            continue

        put = spot[moment].low <= setup.short_put
        call = spot[moment].high >= setup.short_call
        if put and call:
            raise ValueError(f"Both shorts were touched in the {moment:%H:%M} candle. Their order is unknown.")
        if put or call:
            touch = moment
            strike = setup.short_put if put else setup.short_call
            targets = ({}, setup.adjust(strike))
            next_bar = times[index + 1]
            if next_bar < exit_time:
                action_time = next_bar

    spot_values = [spot[moment].close for moment in times[:-1]] + [spot[exit_time].open]
    return Replay(times, spot_values, touch, strike, action_time, results)
