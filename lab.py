"""Run the example or replay one expired options position."""

import argparse
from datetime import date, datetime, time
from getpass import getpass
import os
from pathlib import Path

from market import IST, INDEX_KEYS, demo, fetch_upstox
from replay import Setup, compare
from report import write_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("reports/replay.html"))
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("demo", help="Replay an invented NIFTY session.")
    broker = modes.add_parser("upstox", help="Fetch expired candles privately through Bhav.")
    broker.add_argument("--index", choices=INDEX_KEYS, default="NIFTY")
    broker.add_argument("--expiry", type=date.fromisoformat, required=True)
    broker.add_argument("--entry-date", type=date.fromisoformat, help="Defaults to the expiry day.")
    broker.add_argument("--entry", type=time.fromisoformat, default=time(10))
    broker.add_argument("--exit", type=time.fromisoformat, default=time(15, 15))
    broker.add_argument("--short-put", type=int, required=True)
    broker.add_argument("--short-call", type=int, required=True)
    broker.add_argument("--strike-step", type=int)
    broker.add_argument("--wing-steps", type=int)
    broker.add_argument("--lot-size", type=int, required=True, help="Lot size for the selected expiry.")
    broker.add_argument("--lots", type=int, default=2)
    broker.add_argument("--fee", type=float, default=20, help="Assumed rupees per leg order.")
    broker.add_argument("--slippage", type=float, default=0.5, help="Assumed option points per fill.")
    args = parser.parse_args()

    try:
        if args.mode == "demo":
            spot, market, setup, entry, exit_time = demo()
            source = "Synthetic NIFTY session"
        else:
            try:
                from bhav.data.upstox_client import UpstoxClient, UpstoxError
            except ImportError:
                parser.exit(2, "Install the broker adapter with python -m pip install -r requirements-upstox.txt\n")
            start = args.entry_date or args.expiry
            if not 0 <= (args.expiry - start).days <= 7:
                raise ValueError("Choose an entry date up to seven days before expiry.")
            if args.expiry >= datetime.now(IST).date():
                raise ValueError("Choose a past expiry date.")
            for clock in (args.entry, args.exit):
                if clock.tzinfo or clock.second or clock.microsecond or not time(9, 15) <= clock <= time(15, 29):
                    raise ValueError("Use HH:MM between 09:15 and 15:29 IST.")
            entry = datetime.combine(start, args.entry, IST)
            exit_time = datetime.combine(args.expiry, args.exit, IST)
            if exit_time <= entry:
                raise ValueError("Choose an exit after entry.")
            default_step, default_wings = (50, 3) if args.index == "NIFTY" else (100, 4)
            step = default_step if args.strike_step is None else args.strike_step
            wings = default_wings if args.wing_steps is None else args.wing_steps
            setup = Setup(args.short_put, args.short_call, step, wings,
                          args.lot_size, args.lots, args.fee, args.slippage)
            token = os.environ.get("UPSTOX_TOKEN") or getpass("Upstox API access token: ")
            try:
                with UpstoxClient(token.strip()) as client:
                    spot, market = fetch_upstox(client, args.index, args.expiry, start, args.expiry, setup)
            except UpstoxError as error:
                raise ValueError(str(error)) from error
            source = f"{args.index} · Upstox historical candles"

        replay = compare(spot, market, setup, entry, exit_time)
        write_report(args.output, source, setup, replay)
    except (ValueError, OSError, EOFError) as error:
        parser.exit(2, f"Replay stopped: {error}\n")

    for result in replay.results:
        print(f"{result.name:<25} ₹{result.cash:,.2f}")
    print(f"Open {args.output} in a browser.")


if __name__ == "__main__":
    main()
