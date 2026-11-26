"""Render the race timeline from ``Finding.timeline`` (task S2-E-02).

    uv run python design/report-mock/timeline.py

Writes the figure between the "timeline" markers in index.html. ``render`` is a pure function,
so the Jinja2 template (S2-E-03) can follow it step by step, and check.py can prove the page
still matches the fixture. To try other data, pass ``--timeline events.json --out copy.html``.

The events are one ordered list, in time order, so a screen reader reads them in that order.
CSS places the same list on lanes on wide screens and as rows on phones.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from html import escape
from math import floor, log10
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PAGE = HERE / "index.html"
FIXTURE = HERE.parents[1] / "tests" / "fixtures" / "scan_report_bookshop.json"
BEGIN, END = "<!-- timeline: begin -->", "<!-- timeline: end -->"

INKS = "abcd"  # buyer A, buyer B, A tint, B tint, then repeat
PLOT_PX = 900  # the width labels are measured against
CHAR_PX = 7.2  # average width of one character of --text-sm
Event = dict[str, Any]


@dataclass(frozen=True)
class Lane:
    request: int
    name: str
    ink: str
    start: float  # the read
    end: float  # the save (commit)
    last: float  # the last event, usually the response


def fmt_ms(t: float) -> str:
    return f"{t:g} ms"


def lanes_of(events: list[Event]) -> list[Lane]:
    lanes = []
    for i, request in enumerate(sorted({e["request"] for e in events})):
        own = [e for e in events if e["request"] == request]
        reads = [e["t_ms"] for e in own if e["action"] == "read"]
        ends = [e["t_ms"] for e in own if e["action"] == "commit"]
        writes = [e["t_ms"] for e in own if e["action"] == "write"]
        times = [e["t_ms"] for e in own]
        start = min(reads or times)
        end = min(ends) if ends else max(writes or times)
        lanes.append(Lane(request, f"Buyer {chr(65 + i)}", INKS[i % 4], start, end, max(times)))
    return lanes


def overlaps(windows: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Return the spans of time when at least two windows are open at once."""
    points = sorted(
        [(a, 1) for a, _ in windows] + [(b, -1) for _, b in windows], key=lambda p: (p[0], p[1])
    )
    spans, open_now, since = [], 0, 0.0
    for t, step in points:
        before, open_now = open_now, open_now + step
        if before < 2 <= open_now:
            since = t
        elif before >= 2 > open_now and t > since:
            spans.append((since, t))
    return spans


def ticks(end: float) -> list[float]:
    """Return round axis values from 0, about four of them."""
    if end <= 0:
        return [0.0]
    raw = end / 4
    power = 10 ** floor(log10(raw))
    step = next(m * power for m in (1, 2, 5, 10) if m * power >= raw)
    count = int(end / step + 1e-9)
    return [round(i * step, 10) for i in range(count + 1)]


def _label(event: Event) -> str:
    return "saved" if event["action"] == "commit" else str(event["detail"])


def _place(events: list[Event], end: float) -> dict[int, tuple[str, bool]]:
    """Give each event's label a free slot above or below its lane's bar.

    Returns ``{index: (slot, anchored_at_end)}``. The slot is "up", "down" or "quiet"; a
    quiet label is drawn only on focus, because neither side had room for it.
    """
    placed: dict[int, tuple[str, bool]] = {}
    taken: dict[tuple[int, str], list[tuple[float, float]]] = {}
    for i, event in enumerate(events):
        t = event["t_ms"] / end
        width = len(_label(event)) * CHAR_PX / PLOT_PX
        at_end = t + width > 1
        span = (t - width, t) if at_end else (t, t + width)
        first = "up" if event["action"] in ("read", "write") else "down"
        order = (first, "down" if first == "up" else "up")
        for slot in order:
            used = taken.setdefault((event["request"], slot), [])
            if all(span[1] + 0.012 < a or b + 0.012 < span[0] for a, b in used):
                used.append(span)
                placed[i] = (slot, at_end)
                break
        else:
            placed[i] = ("quiet", at_end)
    return placed


def _axis_and_bars(lanes: list[Lane], spans: list[tuple[float, float]], end: float) -> str:
    both = (
        "both have read, neither has saved"
        if len(lanes) == 2
        else ("two or more have read, and have not saved")
    )
    out = []
    for a, b in spans:
        far = " far" if (a + b) / 2 / end > 0.6 else ""
        out.append(
            f'<div class="tl-band" style="--a:{a / end:.4f};--b:{b / end:.4f}">'
            f'<span class="tl-band-label{far}">The bug happens here: {both}</span></div>'
        )
    for i, lane in enumerate(lanes):
        out.append(
            f'<span class="tl-name" style="--lane:{i}">{lane.name}</span>'
            f'<i class="tl-tail" style="--lane:{i};--a:{lane.end / end:.4f};'
            f'--b:{lane.last / end:.4f}"></i>'
            f'<i class="tl-bar ink-{lane.ink}" style="--lane:{i};--a:{lane.start / end:.4f};'
            f'--b:{lane.end / end:.4f}"></i>'
        )
    for t in ticks(end):
        out.append(f'<span class="tl-tick" style="--t:{t / end:.4f}">{fmt_ms(t)}</span>')
    return "".join(out)


def _rail(lanes: list[Lane], t: float, request: int) -> str:
    cells = []
    for lane in lanes:
        here = " here" if lane.request == request else ""
        state = " on" if lane.start <= t <= lane.end else ""
        cells.append(f'<i class="ink-{lane.ink}{state}{here}"></i>')
    return f'<span class="ev-rail" aria-hidden="true">{"".join(cells)}</span>'


def _event(
    i: int,
    event: Event,
    lanes: list[Lane],
    spans: list[tuple[float, float]],
    end: float,
    place: tuple[str, bool],
    prefix: str,
) -> str:
    t = event["t_ms"]
    index = next(n for n, lane in enumerate(lanes) if lane.request == event["request"])
    lane = lanes[index]
    slot, at_end = place
    race = any(a <= t <= b for a, b in spans)
    classes = [
        "ev",
        f"ev-{escape(str(event['action']))}",
        f"ink-{lane.ink}",
        slot,
        *(["at-end"] if at_end else []),
        *(["race"] if race else []),
    ]
    what = escape(_label(event))
    words = f'<span class="ev-who">{lane.name}</span> <span class="ev-what">{what}</span>'
    site = event.get("call_site")
    if site:
        code_id = f"{prefix}-ev-{i}"
        where = escape(f"{site['file']}:{site['line']}")
        body = (
            f'<button class="ev-text" type="button" aria-describedby="{code_id}">{words}</button>'
            f'<code class="ev-code" id="{code_id}" role="tooltip">{where}</code>'
        )
    else:
        body = f'<span class="ev-text">{words}</span>'
    return (
        f'<li class="{" ".join(classes)}" style="--t:{t / end:.4f};--lane:{index}">'
        f'<i class="ev-dot" aria-hidden="true"></i>{_rail(lanes, t, event["request"])}'
        f"<time>{fmt_ms(t)}</time>{body}</li>"
    )


def render(events: list[Event], burst: int, prefix: str = "ws-001") -> str:
    ordered = sorted(events, key=lambda e: e["t_ms"])
    end = max(e["t_ms"] for e in ordered) or 1.0
    lanes = lanes_of(ordered)
    spans = overlaps([(lane.start, lane.end) for lane in lanes])
    place = _place(ordered, end)
    if len(lanes) == burst:
        shown = "Showing both buyers" if burst == 2 else f"Showing all {burst} buyers"
    else:
        shown = f"Showing {len(lanes)} of the {burst} buyers"
    items = "\n".join(
        "            " + _event(i, e, lanes, spans, end, place[i], prefix)
        for i, e in enumerate(ordered)
    )
    return f"""<figure class="timeline" aria-labelledby="{prefix}-tl">
        <div class="tl-head">
          <span class="label" id="{prefix}-tl">The race, on one time axis</span>
          <span class="muted tl-key-bars">Each bar is one buyer's race window: from its read to its save.</span>
          <span class="muted tl-key-rows">Hatched rows: at least two buyers have read and not saved. That is where the bug happens.</span>
        </div>
        <div class="tl" style="--lanes:{len(lanes)}">
          <div class="tl-art" aria-hidden="true">{_axis_and_bars(lanes, spans, end)}</div>
          <ol class="tl-events" aria-label="What happened, in time order">
{items}
          </ol>
        </div>
        <figcaption>{shown} in the burst. Times are from the first read. Select a read or a write to see its line of code.</figcaption>
      </figure>"""  # noqa: E501


def splice(html: str, fragment: str) -> str:
    pattern = re.escape(BEGIN) + r".*?" + re.escape(END)
    return re.sub(pattern, lambda _: f"{BEGIN}\n      {fragment}\n      {END}", html, flags=re.S)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeline", type=Path, help="a JSON list of events, to try other data")
    parser.add_argument("--burst", type=int, default=20)
    parser.add_argument("--out", type=Path, default=PAGE)
    args = parser.parse_args()
    finding = json.loads(FIXTURE.read_text())["findings"][0]
    if args.timeline:
        events, burst = json.loads(args.timeline.read_text()), args.burst
    else:
        events, burst = finding["timeline"], finding["n"]
    args.out.write_text(splice(PAGE.read_text(), render(events, burst)))


if __name__ == "__main__":
    main()
