"""Write a local HTML report. The template needs no external assets."""

from html import escape
import json
from pathlib import Path
from string import Template

COLORS = ("#276d62", "#325d9d", "#ba541f")


def rupees(value):
    return f"₹{value:,.2f}" if value >= 0 else f"−₹{-value:,.2f}"


def write_report(path, source, setup, replay):
    summary = []
    ledgers = []
    for result, color in zip(replay.results, COLORS):
        observed = [mark for mark in result.marks if mark is not None]
        fees = sum(fill.fee for fill in result.fills)
        summary.append(f"""
          <tr><th scope="row"><span class="dot" style="background:{color}"></span>{result.name}</th>
            <td class="{'positive' if result.cash >= 0 else 'negative'}">{rupees(result.cash)}</td>
            <td>{rupees(min(observed))}</td><td>{rupees(fees)}</td><td>{len(result.fills)}</td>
            <td>{result.marks.count(None)}</td></tr>""")
        fills = []
        for fill in result.fills:
            fills.append(f"""
              <tr><td>{fill.time:%d %b, %H:%M}</td><td>{fill.action}</td>
                <td>{fill.strike:,} {fill.kind}</td><td>{fill.lots}</td>
                <td>{rupees(fill.price)}</td><td>{rupees(fill.fee)}</td></tr>""")
        ledgers.append(f"""
          <details><summary>{result.name}<span>{len(fills)} orders</span></summary>
            <div class="scroll"><table>
              <thead><tr><th>Time (IST)</th><th>Side</th><th>Contract</th><th>Lots</th>
                <th>Price</th><th>Fee</th></tr></thead>
              <tbody>{''.join(fills)}</tbody></table></div>
          </details>""")

    touch_text = "Spot stayed between the two short strikes."
    if replay.touch:
        touch_text = f"Spot touched {replay.strike:,} in the {replay.touch:%d %b, %H:%M} candle."
        if replay.action_time:
            touch_text += f" Close and adjustment fills use the {replay.action_time:%d %b, %H:%M} open."
        else:
            touch_text += " The scheduled exit came before a separate adjustment fill."

    data = {
        "times": [moment.strftime("%d %b %H:%M") for moment in replay.times],
        "days": [moment.date().isoformat() for moment in replay.times],
        "touch": replay.times.index(replay.touch) if replay.touch else None,
        "spot": replay.spot,
        "strikes": [setup.short_put, setup.short_call],
        "policies": [
            {"name": result.name, "color": color, "values": result.marks}
            for result, color in zip(replay.results, COLORS)
        ],
    }
    template = Template(Path(__file__).with_name("report.html").read_text(encoding="utf-8"))
    html = template.substitute(
        source=escape(source),
        window=f"{replay.times[0]:%d %b %Y, %H:%M} to {replay.times[-1]:%d %b %Y, %H:%M} IST",
        touch=touch_text,
        size=f"{setup.lots} lots of {setup.lot_size} · {setup.wing_steps} strikes to each hedge",
        costs=f"{rupees(setup.fee)} per order · {setup.slippage:g} points of slippage per fill",
        summary="".join(summary),
        ledgers="".join(ledgers),
        data=json.dumps(data, allow_nan=False),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
