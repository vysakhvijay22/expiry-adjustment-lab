# Expiry Adjustment Lab

When NIFTY touches one of my iron condor's short strikes, I have three choices. I can hold it, close it, or adjust half the position. I wanted to see what each choice would have done on the same trade, including the cost of changing the legs.

The lab replays one trade at a time and opens a report with the index chart, P&L for each choice, and every simulated order.

## Try it

With Python 3.11 or newer, run this from the project folder.

```bash
python3 lab.py demo
```

Open `reports/replay.html` in a browser. The demo prices are made up and the session is designed to reach a short strike. It runs offline with Python's standard library.

## What the three runs do

| Choice | What happens |
| --- | --- |
| Hold | Keep the original condor until the scheduled exit. |
| Close on touch | Close all four legs at the next available session minute's open after spot touches a short strike. |
| Adjust half to iron fly | For half the lots, buy back the opposite short and sell that option type at the touched strike. Both hedges stay in place. Half the position still holds the original condor. |

Spot's high or low determines the touch. If both short strikes are touched in the first qualifying candle, the run stops because the candle cannot tell us which happened first. The scheduled exit takes priority when it overlaps the adjustment. The trade log makes it easy to tell which orders are shared across the three runs.

## Replay an expiry with Upstox Plus

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-upstox.txt
```

Replace the dates, strikes and lot size below with values for the expiry you want to study. The numbers show the command format. Run it from the project folder. The app prompts for your access token privately, or reads `UPSTOX_TOKEN` if you already set it in your shell.

```bash
python lab.py upstox --index NIFTY --expiry 2026-11-24 \
  --short-put 24900 --short-call 25100 --lot-size 65
```

The defaults are a 10:00 IST entry and a 15:15 IST exit on expiry day, with two lots. Pass `--entry-date YYYY-MM-DD` to enter on the previous trading session. NIFTY defaults to three strikes per hedge at 50-point spacing. SENSEX defaults to four strikes at 100-point spacing. Use `--wing-steps` and `--strike-step` to change them. Use `python lab.py upstox --help` for the other inputs.

Start with one recent expiry and a spread whose strikes were trading. The [Upstox expiry-list docs](https://upstox.com/developer/api-documentation/get-expiries/) describe up to six months of expiry discovery. This app takes an expiry date directly, and older coverage depends on what the contract and candle endpoints return. The downloaded data and the HTML report are for private use under the [Upstox data policy](https://upstox.com/developer/api-documentation/api-usage-policy/). The report embeds the session's market data, so use the synthetic report for sharing.

## How the prices are handled

- The opening and scheduled closing times are explicit. A touch is observed after the spot candle finishes. The next minute's option opens are the simulated fill prices.
- At a fill, every leg being traded needs a matching candle with positive volume. Option candles with no usable mark leave a gap in the P&L chart. Missing spot minutes inside a returned trading session stop the run.
- The default fill assumptions are ₹20 per leg order and 0.5 option points per fill. Both are configurable. The lowest mark is the lowest observed P&L before hypothetical liquidation costs, or the final realised P&L if it is lower.
- This first version uses manual short strikes and a supplied lot size. It models candle-level fills and flat costs. It excludes bid–ask depth, partial fills, taxes, and margin. One session shows how the rules behave on that path. Comparing policies across a set of expiries would be the next research question.

## Where to read the code

- `lab.py` takes the inputs and runs the replay.
- `market.py` makes the demo data or fetches historical candles.
- `replay.py` changes positions, applies costs, and tracks P&L.
- `report.py` and `report.html` put the trade and its fills on one page.

```bash
python3 -m unittest -v
```

The Upstox connection uses the historical data client from [Bhav by Raj Maurya and contributors](https://github.com/rajmaurya0904/bhav), released under the [MIT licence](https://github.com/rajmaurya0904/bhav/blob/main/LICENSE). The three-way replay and report are implemented here.
