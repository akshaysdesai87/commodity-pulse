#!/usr/bin/env python3
"""
Stage 2 — Dashboard renderer for the Commodity Pulse Dashboard (methodology v1.1).

Reads (for the latest ISO week with files on disk):
  archive/weekly/YYYY-WXX/prices.csv       (from scripts/fetch_prices.py)
  archive/weekly/YYYY-WXX/engagement.csv   (from scripts/fetch_engagement.py)
  archive/weekly/YYYY-WXX/headlines.json   (from scripts/fetch_engagement.py)

Writes:
  outputs/dashboard.html

The dashboard has four sections, top to bottom:
  1. Price table — colour-coded WoW/MoM/YoY per commodity, Z-score, status pill.
     (Identical content to the Stage 1 dashboard, kept for continuity.)
  2. Two quadrant scatter charts — Price Z vs Investor Engagement Z, and Price Z
     vs Consumer Engagement Z. The four quadrants are labelled per methodology
     section 7 rule 3 (divergence flag).
  3. Engagement table — per-commodity weekly counts and Z-scores for both axes.
  4. Top headlines — for each "interesting" commodity (engagement |Z| > 2,
     price |Z| > 2, or divergence flag), top 5 investor articles vs top 5
     consumer articles side-by-side. Section 5 explicitly cites this as the
     manually-reviewed qualitative direction layer.

If engagement.csv or headlines.json are missing, the corresponding sections
are skipped with a visible "data not yet available" note — section 2 honesty.

Run:
    python scripts/build_dashboard.py
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import math
import re
from pathlib import Path
from typing import Any

OUTLIER_Z = 2.0
DIVERGENCE_Z = 1.5

BASKET_COLOURS = {
    "Energy":                     "#BA7517",
    "Precious/Transition Metals": "#185FA5",
    "Agricultural Softs":         "#993C1D",
    "Grains/Proteins":            "#3B6D11",
}


# ---------------------------------------------------------------------------
# IO helpers
# ---------------------------------------------------------------------------

def latest_week_dir(root: Path) -> Path | None:
    base = root / "archive" / "weekly"
    if not base.exists():
        return None
    weeks = sorted(
        [p for p in base.iterdir() if p.is_dir() and re.match(r"^\d{4}-W\d{2}$", p.name)],
        key=lambda p: p.name,
    )
    return weeks[-1] if weeks else None


def load_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def to_float(v: Any) -> float | None:
    if v in ("", None):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f):
        return None
    return f


# ---------------------------------------------------------------------------
# Formatting helpers (mirrored from fetch_prices.py)
# ---------------------------------------------------------------------------

def fmt_pct(v: Any) -> str:
    f = to_float(v)
    return "—" if f is None else f"{f * 100:+.2f}%"


def fmt_num(v: Any, dp: int = 2) -> str:
    f = to_float(v)
    return "—" if f is None else f"{f:,.{dp}f}"


def fmt_z(v: Any) -> str:
    f = to_float(v)
    return "—" if f is None else f"{f:+.2f}"


def pct_colour(pct: float | None, max_abs: float = 0.10) -> str:
    if pct is None or math.isnan(pct):
        return "background-color:#fafafa;color:#999"
    intensity = min(abs(pct) / max_abs, 1.0)
    if pct >= 0:
        r = int(240 - 160 * intensity); g = int(248 - 30 * intensity); b = int(240 - 160 * intensity)
    else:
        r = int(248 - 30 * intensity); g = int(240 - 160 * intensity); b = int(240 - 160 * intensity)
    return f"background-color:rgb({r},{g},{b})"


# ---------------------------------------------------------------------------
# Price-table renderer (kept compatible with fetch_prices.py output)
# ---------------------------------------------------------------------------

def render_price_table(price_rows: list[dict[str, str]]) -> str:
    parts: list[str] = [
        "<table class='dash'>",
        "<thead><tr>",
        "<th class='l'>Commodity</th><th>Tier</th>",
        "<th>Close</th><th>WoW</th><th>MoM</th><th>YoY</th>",
        "<th>52w high</th><th>52w low</th><th>Vol (ann.)</th>",
        "<th>Z (WoW)</th><th>Status</th>",
        "</tr></thead><tbody>",
    ]
    current_basket: str | None = None
    for row in price_rows:
        if row["basket"] != current_basket:
            current_basket = row["basket"]
            parts.append(f"<tr class='basket-hdr'><td colspan='11'>{html.escape(current_basket)}</td></tr>")
        classes: list[str] = []
        if str(row.get("is_outlier")) == "true":
            classes.append("outlier")
        status = row.get("status") or ""
        if status in {"stub", "failed"}:
            classes.append(status)
        cls = f" class='{' '.join(classes)}'" if classes else ""
        parts.append(f"<tr{cls}>")

        name = html.escape(row["commodity"])
        if row.get("ticker"):
            name += f" <span class='tk'>({html.escape(row['ticker'])})</span>"
        parts.append(f"<td class='l'>{name}</td>")
        parts.append(f"<td>{html.escape(row['tier'])}</td>")
        parts.append(f"<td>{fmt_num(row.get('weekly_close'))}</td>")
        for key in ("wow_pct", "mom_pct", "yoy_pct"):
            v = to_float(row.get(key))
            parts.append(f"<td style='{pct_colour(v)}'>{fmt_pct(v)}</td>")
        parts.append(f"<td>{fmt_num(row.get('high_52w'))}</td>")
        parts.append(f"<td>{fmt_num(row.get('low_52w'))}</td>")
        parts.append(f"<td>{fmt_pct(to_float(row.get('vol_52w_annualised')))}</td>")
        z = to_float(row.get("zscore_wow"))
        z_style = "font-weight:700;color:#b8860b" if z is not None and abs(z) > OUTLIER_Z else ""
        parts.append(f"<td style='{z_style}'>{fmt_z(z)}</td>")
        pill = status or "ok"
        parts.append(f"<td><span class='pill {html.escape(pill)}'>{html.escape(pill)}</span></td>")
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Quadrant SVG renderer — the centrepiece chart
# ---------------------------------------------------------------------------

def render_quadrant_svg(
    title: str,
    subtitle: str,
    axis_label_y: str,
    points: list[tuple[str, str, float, float]],   # (commodity, basket, x_z, y_z)
    quadrant_labels: dict[str, str],               # tl, tr, bl, br -> "Label\nSub-label"
) -> str:
    """Render a quadrant scatter as inline SVG.

    Axes both run -3 to +3. Plot area: x in [70, 630], y in [80, 440].
    Dashed grey lines at axes through origin; dashed red bands at ±1.5σ
    on both axes (the section 7 rule 3 divergence threshold).
    """
    def x_px(z: float) -> float:
        z = max(-3.0, min(3.0, z))
        return 70 + (z + 3) * (560 / 6)

    def y_px(z: float) -> float:
        z = max(-3.0, min(3.0, z))
        return 440 - (z + 3) * (360 / 6)

    parts: list[str] = []
    parts.append('<svg viewBox="0 0 700 540" xmlns="http://www.w3.org/2000/svg" '
                 'role="img" aria-label="' + html.escape(title) + '">')
    parts.append(f'<title>{html.escape(title)}</title>')

    # Title + subtitle
    parts.append(f'<text x="350" y="30" text-anchor="middle" '
                 f'font-family="-apple-system, system-ui, sans-serif" font-size="15" '
                 f'font-weight="500" fill="#222">{html.escape(title)}</text>')
    parts.append(f'<text x="350" y="50" text-anchor="middle" '
                 f'font-family="-apple-system, system-ui, sans-serif" font-size="12" '
                 f'fill="#666">{html.escape(subtitle)}</text>')

    # Quadrant background tints
    parts.append('<rect x="70" y="80" width="280" height="180" fill="#F0E8DC" fill-opacity="0.35"/>')
    parts.append('<rect x="350" y="80" width="280" height="180" fill="#E8EDD8" fill-opacity="0.45"/>')
    parts.append('<rect x="70" y="260" width="280" height="180" fill="#F5F5F5" fill-opacity="0.6"/>')
    parts.append('<rect x="350" y="260" width="280" height="180" fill="#EEEDFE" fill-opacity="0.35"/>')

    # Quadrant labels
    def qlabel(x: float, y: float, anchor: str, lines: list[str], colour: str) -> str:
        out: list[str] = []
        for i, line in enumerate(lines):
            weight = "500" if i == 0 else "400"
            opacity = "1.0" if i == 0 else "0.8"
            size = "11" if i == 0 else "10"
            out.append(
                f'<text x="{x}" y="{y + i * 14}" text-anchor="{anchor}" '
                f'font-family="-apple-system, system-ui, sans-serif" '
                f'font-size="{size}" font-weight="{weight}" '
                f'fill="{colour}" fill-opacity="{opacity}">{html.escape(line)}</text>'
            )
        return "".join(out)

    parts.append(qlabel(80, 100, "start",
                        quadrant_labels["tl"].split("\n"), "#854F0B"))
    parts.append(qlabel(620, 100, "end",
                        quadrant_labels["tr"].split("\n"), "#3B6D11"))
    parts.append(qlabel(80, 425, "start",
                        quadrant_labels["bl"].split("\n"), "#5F5E5A"))
    parts.append(qlabel(620, 425, "end",
                        quadrant_labels["br"].split("\n"), "#534AB7"))

    # Plot bounding box
    parts.append('<line x1="70" y1="80" x2="70" y2="440" stroke="#666" stroke-width="0.5"/>')
    parts.append('<line x1="70" y1="440" x2="630" y2="440" stroke="#666" stroke-width="0.5"/>')

    # Axes through zero
    parts.append('<line x1="350" y1="80" x2="350" y2="440" stroke="#999" '
                 'stroke-width="0.5" stroke-dasharray="2,3"/>')
    parts.append('<line x1="70" y1="260" x2="630" y2="260" stroke="#999" '
                 'stroke-width="0.5" stroke-dasharray="2,3"/>')

    # ±1.5σ divergence bands
    for z in (-1.5, 1.5):
        parts.append(f'<line x1="{x_px(z)}" y1="80" x2="{x_px(z)}" y2="440" '
                     f'stroke="#E24B4A" stroke-width="0.5" stroke-dasharray="4,4" opacity="0.45"/>')
        parts.append(f'<line x1="70" y1="{y_px(z)}" x2="630" y2="{y_px(z)}" '
                     f'stroke="#E24B4A" stroke-width="0.5" stroke-dasharray="4,4" opacity="0.45"/>')
    parts.append('<text x="495" y="170" font-family="-apple-system, system-ui, sans-serif" '
                 'font-size="9" fill="#A32D2D" opacity="0.7">±1.5σ divergence</text>')

    # Axis tick labels
    for z, label in [(-3, "−3"), (-1.5, "−1.5"), (0, "0"), (1.5, "+1.5"), (3, "+3")]:
        parts.append(f'<text x="62" y="{y_px(z) + 3}" text-anchor="end" '
                     f'font-family="-apple-system, system-ui, sans-serif" font-size="10" '
                     f'fill="#666">{label}</text>')
        parts.append(f'<text x="{x_px(z)}" y="458" text-anchor="middle" '
                     f'font-family="-apple-system, system-ui, sans-serif" font-size="10" '
                     f'fill="#666">{label}</text>')

    parts.append('<text x="350" y="478" text-anchor="middle" '
                 'font-family="-apple-system, system-ui, sans-serif" font-size="11" '
                 'font-weight="500" fill="#222">Price Z (this week)</text>')
    parts.append(f'<text x="22" y="260" text-anchor="middle" '
                 f'font-family="-apple-system, system-ui, sans-serif" font-size="11" '
                 f'font-weight="500" fill="#222" '
                 f'transform="rotate(-90 22 260)">{html.escape(axis_label_y)}</text>')

    # Data points
    parts.append('<g font-family="-apple-system, system-ui, sans-serif" font-size="10">')
    for commodity, basket, px_z, py_z in points:
        if px_z is None or py_z is None:
            continue
        cx, cy = x_px(px_z), y_px(py_z)
        colour = BASKET_COLOURS.get(basket, "#888")
        is_div = abs(px_z) > DIVERGENCE_Z and abs(py_z) > DIVERGENCE_Z and px_z * py_z < 0
        stroke = ';stroke:#222;stroke-width:1.5' if is_div else ''
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5" '
                     f'style="fill:{colour}{stroke}"/>')
        # Label to the right if there's room, otherwise to the left
        lx = cx + 8 if cx < 580 else cx - 8
        anchor = "start" if cx < 580 else "end"
        # Pick a darker text shade for legibility
        text_colour = colour
        if colour == "#BA7517": text_colour = "#854F0B"
        elif colour == "#185FA5": text_colour = "#0C447C"
        elif colour == "#993C1D": text_colour = "#712B13"
        elif colour == "#3B6D11": text_colour = "#27500A"
        parts.append(f'<text x="{lx:.1f}" y="{cy + 3:.1f}" text-anchor="{anchor}" '
                     f'fill="{text_colour}">{html.escape(commodity)}</text>')
    parts.append('</g>')

    # Basket legend
    parts.append('<g font-family="-apple-system, system-ui, sans-serif" font-size="11" transform="translate(70, 500)">')
    parts.append('<text x="0" y="0" fill="#666" font-size="10" font-weight="500">Basket</text>')
    x_off = 50
    for label, hexc in [
        ("Energy", "#BA7517"),
        ("Metals", "#185FA5"),
        ("Softs",  "#993C1D"),
        ("Grains", "#3B6D11"),
    ]:
        parts.append(f'<circle cx="{x_off}" cy="-3" r="4" fill="{hexc}"/>')
        parts.append(f'<text x="{x_off + 8}" y="0" fill="#222">{label}</text>')
        x_off += 70

    parts.append('<text x="380" y="0" fill="#666" font-size="10">'
                 'Methodology v1.1 §7 rule 3 — outside ±1.5σ on both axes flags divergence'
                 '</text>')
    parts.append('</g>')

    parts.append('</svg>')
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Engagement-table renderer
# ---------------------------------------------------------------------------

def render_engagement_table(eng_rows: list[dict[str, str]]) -> str:
    """v1.4: only render axis-column groups where some commodity has status='ok'.

    Avoids the dashboard becoming a wall of em-dashes when only one engagement
    layer is alive. Header text matches the canonical labels.
    """
    by_commodity: dict[str, dict[str, dict[str, str]]] = {}
    basket_of: dict[str, str] = {}
    order: list[str] = []
    for r in eng_rows:
        c = r.get("commodity") or ""
        if not c:
            continue
        if c not in by_commodity:
            by_commodity[c] = {}
            basket_of[c] = r.get("basket") or ""
            order.append(c)
        by_commodity[c][r.get("axis") or ""] = r

    active_axes = detect_engagement_axes(eng_rows)
    if not active_axes:
        return ("<p class='note'>No engagement axis has any status='ok' rows yet — "
                "engagement layer not active for this week.</p>")

    axis_label = {
        "investor":   "Investor",
        "consumer":   "Consumer",
        "disruption": "Disrupt",
        "wikipedia":  "Wiki",
        "trends":     "Search",
    }

    head: list[str] = [
        "<table class='dash'>",
        "<thead><tr>",
        "<th class='l'>Commodity</th><th>Tier</th>",
    ]
    for a in active_axes:
        head.append(f"<th>{html.escape(axis_label.get(a, a))} vol</th>"
                    f"<th>{html.escape(axis_label.get(a, a))} WoW</th>"
                    f"<th>{html.escape(axis_label.get(a, a))} Z</th>")
    head.append("<th>Status</th>")
    head.append("</tr></thead><tbody>")
    parts: list[str] = head

    col_count = 2 + 3 * len(active_axes) + 1
    current_basket: str | None = None
    for c in order:
        b = basket_of[c]
        if b != current_basket:
            current_basket = b
            parts.append(f"<tr class='basket-hdr'><td colspan='{col_count}'>{html.escape(b)}</td></tr>")
        row_axes = {a: (by_commodity[c].get(a) or {}) for a in active_axes}
        zs = {a: to_float(row_axes[a].get("zscore_wow")) for a in active_axes}

        classes: list[str] = []
        if any(z is not None and abs(z) > OUTLIER_Z for z in zs.values()):
            classes.append("outlier")
        statuses = {row_axes[a].get("status", "") for a in active_axes}
        if "failed" in statuses:
            status_label = "failed"
            classes.append("failed")
        elif "no_data" in statuses:
            status_label = "no_data"
            classes.append("stub")
        elif "insufficient_history" in statuses:
            status_label = "insufficient_history"
        else:
            status_label = "ok"
        cls = f" class='{' '.join(classes)}'" if classes else ""
        parts.append(f"<tr{cls}>")

        tier = ""
        for a in active_axes:
            t = row_axes[a].get("tier") or ""
            if t:
                tier = t
                break
        parts.append(f"<td class='l'>{html.escape(c)}</td>")
        parts.append(f"<td>{html.escape(tier)}</td>")
        for a in active_axes:
            r = row_axes[a]
            parts.append(f"<td>{fmt_num(r.get('weekly_volume'), 0)}</td>")
            v = to_float(r.get("wow_pct"))
            parts.append(f"<td style='{pct_colour(v)}'>{fmt_pct(v)}</td>")
            z = zs[a]
            z_style = "font-weight:700;color:#b8860b" if z is not None and abs(z) > OUTLIER_Z else ""
            parts.append(f"<td style='{z_style}'>{fmt_z(z)}</td>")

        parts.append(f"<td><span class='pill {html.escape(status_label)}'>{html.escape(status_label)}</span></td>")
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "\n".join(parts)


def render_headlines(headlines_payload: dict[str, Any]) -> str:
    commodities = headlines_payload.get("commodities") or {}
    if not commodities:
        return ("<p class='note'>No commodities triggered the 'interesting' "
                "threshold this week — no headline pull. (Triggers: engagement "
                "|Z| &gt; 2, price |Z| &gt; 2, or divergence flag.)</p>")

    def render_col(heading: str, articles: list[dict[str, Any]],
                   error: str | None) -> str:
        out: list[str] = ["<div class='hl-col'>", f"<h4>{html.escape(heading)}</h4>"]
        if error:
            out.append(f"<p class='hl-err'>GDELT error: {html.escape(error)}</p>")
        elif not articles:
            out.append("<p class='hl-empty'>No matching articles this week.</p>")
        else:
            out.append("<ul>")
            for a in articles:
                t = html.escape(a.get("title") or "(untitled)")
                u = html.escape(a.get("url") or "")
                dom = html.escape(a.get("domain") or "")
                out.append(f"<li><a href='{u}' target='_blank' rel='noopener'>{t}</a>"
                           f"<span class='hl-src'>{dom}</span></li>")
            out.append("</ul>")
        out.append("</div>")
        return "".join(out)

    parts: list[str] = []
    for commodity, body in commodities.items():
        reason = body.get("reason") or ""
        investor = body.get("investor") or []
        consumer = body.get("consumer") or []
        disruption = body.get("disruption") or []
        errors = body.get("errors") or {}

        parts.append("<div class='hl-card'>")
        parts.append(f"<h3>{html.escape(commodity)}</h3>")
        if reason:
            parts.append(f"<p class='hl-reason'>Flagged because: {html.escape(reason)}</p>")
        parts.append("<div class='hl-grid hl-grid-3'>")
        parts.append(render_col("Investors are reading", investor, errors.get("investor")))
        parts.append(render_col("Consumers are reading", consumer, errors.get("consumer")))
        parts.append(render_col("Disruption signals", disruption, errors.get("disruption")))
        parts.append("</div>")  # hl-grid
        parts.append("</div>")  # hl-card
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------



# ---------------------------------------------------------------------------
# v1.4 layout helpers — narrative + KPI strip + watchlist
# ---------------------------------------------------------------------------

def collect_signals(prices: list[dict[str, str]],
                    eng_by_commodity: dict[str, dict[str, dict[str, str]]]
                    ) -> list[tuple[str, str, str, float, str]]:
    """Return ranked (commodity, basket, signal_type, magnitude, blurb) tuples.

    Detects outlier movements (|Z| > 2) and divergence patterns across all axes
    that have data. Sorted by magnitude descending — biggest stories first.
    """
    out: list[tuple[str, str, str, float, str]] = []
    axis_labels = {
        "investor":   "Investor press",
        "consumer":   "Mainstream press",
        "disruption": "Disruption signal",
        "wikipedia":  "Public awareness",
        "trends":     "Search interest",
    }
    for r in prices:
        if r.get("status") != "ok":
            continue
        c = r.get("commodity", "")
        b = r.get("basket", "")
        p_z = to_float(r.get("zscore_wow"))
        wow = to_float(r.get("wow_pct"))
        # Skip the Rice/ZR=F Yahoo data artifact (known -28σ contract roll)
        if c == "Rice" and p_z is not None and abs(p_z) > 10:
            continue
        if p_z is not None and abs(p_z) > OUTLIER_Z:
            direction = "rose" if p_z > 0 else "fell"
            out.append((c, b, "price_outlier", abs(p_z),
                        f"Price {direction} {fmt_pct(wow)} this week (Z={p_z:+.2f}σ)"))
        eng = eng_by_commodity.get(c, {})
        for ax_name, ax_label in axis_labels.items():
            ax = eng.get(ax_name) or {}
            if ax.get("status") != "ok":
                continue
            ax_z = to_float(ax.get("zscore_wow"))
            ax_wow = to_float(ax.get("wow_pct"))
            if ax_z is None or abs(ax_z) <= OUTLIER_Z:
                continue
            direction = "up" if ax_z > 0 else "down"
            out.append((c, b, f"{ax_name}_outlier", abs(ax_z),
                        f"{ax_label} {direction} {fmt_pct(ax_wow)} (Z={ax_z:+.2f}σ)"))
        # Divergence patterns
        if p_z is not None and abs(p_z) > DIVERGENCE_Z:
            for ax_name in ("wikipedia", "investor", "consumer"):
                ax = eng.get(ax_name) or {}
                if ax.get("status") != "ok":
                    continue
                ax_z = to_float(ax.get("zscore_wow"))
                if ax_z is None or abs(ax_z) <= DIVERGENCE_Z or p_z * ax_z >= 0:
                    continue
                label = axis_labels[ax_name].lower()
                out.append((c, b, f"divergence_{ax_name}", abs(p_z) + abs(ax_z),
                            f"Price {p_z:+.2f}σ while {label} {ax_z:+.2f}σ — divergence"))
    out.sort(key=lambda x: -x[3])
    return out


def render_narrative(signals: list[tuple[str, str, str, float, str]],
                     reporting_period: str) -> str:
    """Auto-generate the 1-3 sentence 'story this week' callout."""
    if not signals:
        return (
            "<p class='narrative-text'>Quiet week — no commodities crossed the "
            "|Z|>2 outlier threshold on price or any engagement axis. "
            f"Reporting period: <strong>{html.escape(reporting_period)}</strong>.</p>"
        )
    seen: set[str] = set()
    chosen: list[tuple[str, str, str, float, str]] = []
    for s in signals:
        if s[0] in seen:
            continue
        seen.add(s[0])
        chosen.append(s)
        if len(chosen) >= 3:
            break
    parts = []
    for c, b, _, _, blurb in chosen:
        parts.append(f"<strong>{html.escape(c)}</strong> ({html.escape(b)}): {html.escape(blurb)}.")
    text = " ".join(parts)
    return f"<p class='narrative-text'>{text}</p>"


def render_kpi_strip(prices: list[dict[str, str]],
                     eng_by_commodity: dict[str, dict[str, dict[str, str]]],
                     signals: list[tuple[str, str, str, float, str]]) -> str:
    universe = sum(1 for r in prices)
    outliers = len({s[0] for s in signals if s[3] > OUTLIER_Z})
    wiki: list[tuple[str, float]] = []
    for c, eng in eng_by_commodity.items():
        w = eng.get("wikipedia") or {}
        if w.get("status") != "ok":
            continue
        wz = to_float(w.get("zscore_wow"))
        if wz is None:
            continue
        wiki.append((c, wz))
    wiki.sort(key=lambda x: -x[1])
    most_curious = wiki[0] if wiki else None
    most_forgotten = wiki[-1] if wiki and wiki[-1][1] < 0 else None
    def box(big: str, label: str, sub: str) -> str:
        return (f"<div class='kpi'>"
                f"<div class='kpi-num'>{html.escape(str(big))}</div>"
                f"<div class='kpi-label'>{html.escape(label)}</div>"
                f"<div class='kpi-sub'>{html.escape(sub)}</div>"
                f"</div>")
    parts = ["<div class='kpi-strip'>"]
    parts.append(box(str(universe), "Commodities tracked", "Across 4 baskets"))
    parts.append(box(str(outliers), "Outliers this week", "|Z| > 2.0 in any axis"))
    if most_curious:
        parts.append(box(most_curious[0], "Most curious", f"Wiki Z {most_curious[1]:+.2f}σ"))
    else:
        parts.append(box("—", "Most curious", "No data"))
    if most_forgotten:
        parts.append(box(most_forgotten[0], "Most forgotten", f"Wiki Z {most_forgotten[1]:+.2f}σ"))
    else:
        parts.append(box("—", "Most forgotten", "No data"))
    parts.append("</div>")
    return "\n".join(parts)


def render_watchlist(signals: list[tuple[str, str, str, float, str]], n: int = 5) -> str:
    if not signals:
        return ("<p class='note'>No commodities reached the watchlist threshold "
                "(|Z| > 2 on price or any engagement axis, or a divergence flag) this week.</p>")
    parts = ["<div class='watchlist'>"]
    seen: set[str] = set()
    for c, b, sig, mag, blurb in signals:
        if c in seen:
            continue
        seen.add(c)
        if len(seen) > n:
            break
        colour = BASKET_COLOURS.get(b, "#888")
        parts.append("<div class='wl-card'>")
        parts.append(f"<div class='wl-bar' style='background:{colour}'></div>")
        parts.append("<div class='wl-body'>")
        parts.append(
            f"<div class='wl-head'><strong>{html.escape(c)}</strong>"
            f"<span class='wl-basket'>{html.escape(b)}</span></div>"
        )
        parts.append(f"<div class='wl-blurb'>{html.escape(blurb)}</div>")
        parts.append("</div></div>")
    parts.append("</div>")
    return "\n".join(parts)


def detect_engagement_axes(engagement: list[dict[str, str]]) -> list[str]:
    """Return the list of engagement axes that have ANY status='ok' rows.

    Used to hide all-empty axis columns in the engagement table.
    """
    ax_seen: set[str] = set()
    for r in engagement:
        if r.get("status") == "ok":
            ax = r.get("axis", "")
            if ax:
                ax_seen.add(ax)
    # Preserve canonical order
    canonical = ["investor", "consumer", "disruption", "wikipedia", "trends"]
    return [a for a in canonical if a in ax_seen]




# ---------------------------------------------------------------------------
# v1.5 — Joint price × engagement classifier ("Signal Matrix")
# ---------------------------------------------------------------------------

def classify_commodity(price_z: float | None,
                       eng_z: float | None) -> tuple[str, str]:
    """Classify a commodity by the joint pattern of (price Z, engagement Z).

    Returns (bucket_key, short_label).
    """
    if price_z is None and eng_z is None:
        return ("no_data", "No data")
    pz = price_z if price_z is not None else 0.0
    ez = eng_z if eng_z is not None else 0.0

    OUT = OUTLIER_Z       # 2.0
    DIV = DIVERGENCE_Z    # 1.5
    SMALL = 0.5

    # Divergent — opposite signs, both ≥1.5σ (the §7 rule 3 case)
    if abs(pz) > DIV and abs(ez) > DIV and pz * ez < 0:
        return ("divergent", "Divergent")
    # Story brewing — engagement spiking but price flat
    if abs(ez) > DIV and abs(pz) < SMALL:
        return ("brewing", "Story brewing")
    # Insider move — price moving but no engagement
    if abs(pz) > DIV and abs(ez) < SMALL:
        return ("insider", "Insider move")
    # Aligned up — both positive and ≥0.5σ
    if pz > SMALL and ez > SMALL:
        return ("aligned_up", "Aligned up")
    # Aligned down — both negative and ≥0.5σ
    if pz < -SMALL and ez < -SMALL:
        return ("aligned_down", "Aligned down")
    # Otherwise — quiet
    return ("quiet", "Quiet")


def get_composite_engagement_z(eng_by_axis: dict[str, dict[str, str]]) -> float | None:
    """Average Z across all engagement axes with status='ok'.

    Wiki + Press + Disruption + Search all contribute equally if present.
    Returns None if no axis has a usable Z.
    """
    zs: list[float] = []
    for ax in ("investor", "consumer", "disruption", "wikipedia", "trends"):
        a = eng_by_axis.get(ax) or {}
        if a.get("status") != "ok":
            continue
        z = to_float(a.get("zscore_wow"))
        if z is not None:
            zs.append(z)
    if not zs:
        return None
    return sum(zs) / len(zs)


def render_signal_matrix(prices: list[dict[str, str]],
                         eng_by_commodity: dict[str, dict[str, dict[str, str]]]
                         ) -> str:
    """Render commodities grouped by their joint price×engagement pattern.

    This is the v1.5 'unified lens' — instead of separate price and engagement
    sections, every commodity gets classified by what STORY it tells when you
    look at both together. The reader sees narrative groups, not raw tables.
    """
    bucket_order = [
        ("brewing",     "🌱 Story brewing",   "Engagement spiking, price hasn't moved yet"),
        ("divergent",   "⚡ Divergent",       "Price and attention pulling opposite ways"),
        ("insider",     "🔇 Insider move",    "Price moving on no public attention"),
        ("aligned_up",  "↗ Aligned up",       "Price and attention rising together"),
        ("aligned_down","↘ Aligned down",     "Price and attention falling together"),
        ("quiet",       "💤 Quiet",           "Nothing crossed the noise floor"),
        ("no_data",     "— Insufficient data","Not yet measurable on this lens"),
    ]
    buckets: dict[str, list[dict[str, Any]]] = {k: [] for k, _, _ in bucket_order}

    for r in prices:
        if r.get("status") not in ("ok", "stub"):
            continue
        c = r.get("commodity", "")
        b = r.get("basket", "")
        p_z = to_float(r.get("zscore_wow"))
        # Skip the Rice/ZR=F Yahoo artifact from the lens too
        if c == "Rice" and p_z is not None and abs(p_z) > 10:
            p_z = None
        eng = eng_by_commodity.get(c, {})
        e_z = get_composite_engagement_z(eng)
        bucket_key, _ = classify_commodity(p_z, e_z)
        buckets[bucket_key].append({
            "commodity": c, "basket": b,
            "price_z": p_z, "eng_z": e_z,
            "price_wow": to_float(r.get("wow_pct")),
        })

    parts: list[str] = ["<div class='signal-matrix'>"]
    for key, title, sub in bucket_order:
        rows = buckets.get(key) or []
        if not rows:
            continue
        # Sort within bucket by magnitude descending
        def mag(r):
            return max(abs(r["price_z"] or 0), abs(r["eng_z"] or 0))
        rows.sort(key=mag, reverse=True)
        parts.append(f"<div class='sm-group sm-{key}'>")
        parts.append(
            f"<div class='sm-head'>"
            f"<span class='sm-title'>{html.escape(title)}</span>"
            f"<span class='sm-count'>{len(rows)}</span>"
            f"<span class='sm-sub'>{html.escape(sub)}</span>"
            f"</div>"
        )
        parts.append("<div class='sm-rows'>")
        for r in rows:
            colour = BASKET_COLOURS.get(r["basket"], "#888")
            pz_txt = fmt_z(r["price_z"])
            ez_txt = fmt_z(r["eng_z"])
            pz_cls = "sm-pos" if (r["price_z"] or 0) > 0 else ("sm-neg" if (r["price_z"] or 0) < 0 else "sm-flat")
            ez_cls = "sm-pos" if (r["eng_z"] or 0) > 0 else ("sm-neg" if (r["eng_z"] or 0) < 0 else "sm-flat")
            parts.append("<div class='sm-row'>")
            parts.append(f"<span class='sm-dot' style='background:{colour}' title='{html.escape(r['basket'])}'></span>")
            parts.append(f"<span class='sm-name'>{html.escape(r['commodity'])}</span>")
            parts.append(f"<span class='sm-basket'>{html.escape(r['basket'])}</span>")
            parts.append(f"<span class='sm-metric'><span class='sm-lbl'>Price</span> <span class='{pz_cls}'>{pz_txt}σ</span></span>")
            parts.append(f"<span class='sm-metric'><span class='sm-lbl'>Engagement</span> <span class='{ez_cls}'>{ez_txt}σ</span></span>")
            parts.append("</div>")
        parts.append("</div>")  # sm-rows
        parts.append("</div>")  # sm-group
    parts.append("</div>")  # signal-matrix
    return "\n".join(parts)


STYLE = """
body { font-family: -apple-system, system-ui, "Segoe UI", Helvetica, Arial, sans-serif;
       max-width: 1280px; margin: 2em auto; padding: 0 1.25em; color: #222; }
h1 { margin-bottom: 0.2em; }
h2 { margin: 2.5em 0 0.4em; font-size: 1.25em; }
h3 { margin: 0.6em 0 0.3em; font-size: 1.05em; }
h4 { margin: 0 0 0.4em; font-size: 0.92em; color: #444; }
.sub { color: #666; margin: 0 0 1.25em; font-size: 0.92em; }
.note { color: #666; font-size: 0.9em; font-style: italic; }
table.dash { border-collapse: collapse; width: 100%; font-size: 0.87em; margin-top: 0.5em; }
table.dash th, table.dash td { text-align: right; padding: 6px 9px; border-bottom: 1px solid #eee; white-space: nowrap; }
table.dash th.l, table.dash td.l { text-align: left; }
table.dash thead th { background: #f4f4f4; border-bottom: 2px solid #ccc; font-weight: 600; }
table.dash tr.basket-hdr td { background: #2d2d2d; color: #fff; font-weight: 600; text-align: left;
                               padding: 8px 10px; letter-spacing: 0.02em; }
table.dash tr.outlier td:first-child { box-shadow: inset 4px 0 0 0 #f2b800; padding-left: 12px; }
table.dash tr.outlier td { background-color: #fffbea; }
table.dash tr.stub td, table.dash tr.failed td { color: #555; font-style: italic; background: #fbfbfb; }
.pill { display: inline-block; padding: 1px 7px; border-radius: 10px; font-size: 0.78em;
        background: #eee; color: #333; font-style: normal; }
.pill.ok { background: #d3efd0; color: #1d6b1d; }
.pill.stub, .pill.no_data { background: #e0e0e0; color: #555; }
.pill.failed { background: #f4c7c7; color: #8a1a1a; }
.pill.insufficient_history { background: #ffd9a8; color: #7a4a00; }
.tk { color: #aaa; font-size: 0.88em; }
.charts { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 0.5em; }
.charts svg { width: 100%; height: auto; max-width: 720px; }
.hl-card { border: 1px solid #e6e6e6; border-radius: 8px; padding: 0.9em 1.1em; margin-top: 1em;
           background: #fff; }
.hl-reason { color: #b8860b; font-size: 0.85em; margin: 0 0 0.6em; }
.hl-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1.25em; }
.hl-grid-3 { grid-template-columns: 1fr 1fr 1fr; }
.hl-col { min-width: 0; }
.hl-col ul { padding-left: 1.1em; margin: 0; font-size: 0.9em; line-height: 1.45; }
.hl-col li { margin-bottom: 6px; }
.hl-col a { color: #1a4d80; text-decoration: none; }
.hl-col a:hover { text-decoration: underline; }
.hl-src { display: inline-block; color: #888; font-size: 0.82em; margin-left: 8px; }
.hl-empty { color: #888; font-style: italic; font-size: 0.9em; }
.hl-err { color: #8a1a1a; font-style: italic; font-size: 0.85em; }
.footer { margin-top: 2em; color: #666; font-size: 0.85em; line-height: 1.5; }
.legend { margin: 0.5em 0 1em; color: #666; font-size: 0.82em; }
.legend .swatch { display: inline-block; width: 14px; height: 10px; border: 1px solid #ccc;
                  vertical-align: middle; margin: 0 4px 0 10px; }
@media (max-width: 900px) {
  .charts { grid-template-columns: 1fr; }
  .hl-grid, .hl-grid-3 { grid-template-columns: 1fr; }
  .kpi-strip { grid-template-columns: 1fr 1fr; }
}

/* v1.4: executive summary + KPI strip + watchlist */
.narrative {
  background: #FAF7F0;
  border-left: 4px solid #B8860B;
  padding: 1.1em 1.3em;
  margin: 1.4em 0 0.6em;
  border-radius: 4px;
}
.narrative-head {
  font-size: 0.78em;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: #8B6F1C;
  font-weight: 600;
  margin-bottom: 0.5em;
}
.narrative-text {
  margin: 0;
  font-size: 1.02em;
  line-height: 1.5;
  color: #333;
}
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 14px;
  margin: 1.2em 0 0.8em;
}
.kpi {
  background: #fff;
  border: 1px solid #e6e6e6;
  border-radius: 6px;
  padding: 1em 1.1em;
}
.kpi-num {
  font-size: 2.1em;
  font-weight: 700;
  line-height: 1.0;
  color: #1a1a1a;
}
.kpi-label {
  font-size: 0.78em;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: #555;
  font-weight: 600;
  margin-top: 0.5em;
}
.kpi-sub {
  font-size: 0.85em;
  color: #888;
  margin-top: 0.25em;
}
.watchlist {
  margin: 1em 0 1.6em;
}
.wl-card {
  display: flex;
  background: #fff;
  border: 1px solid #e6e6e6;
  border-radius: 6px;
  margin-bottom: 8px;
  overflow: hidden;
}
.wl-bar {
  width: 4px;
  flex-shrink: 0;
}
.wl-body {
  flex: 1;
  padding: 0.7em 1em;
}
.wl-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 0.2em;
}
.wl-head strong {
  font-size: 1.05em;
  color: #1a1a1a;
}
.wl-basket {
  font-size: 0.78em;
  color: #888;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}
.wl-blurb {
  font-size: 0.92em;
  color: #444;
  line-height: 1.45;
}

/* v1.5: Signal matrix — joint price × engagement classification */
.signal-matrix {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin: 1em 0 1.8em;
}
.sm-group {
  background: #fff;
  border: 1px solid #e6e6e6;
  border-radius: 8px;
  padding: 0.9em 1.1em;
}
.sm-brewing      { border-top: 4px solid #4A9E5D; }
.sm-divergent    { border-top: 4px solid #B8860B; }
.sm-insider      { border-top: 4px solid #8A6CC4; }
.sm-aligned_up   { border-top: 4px solid #3B6D11; }
.sm-aligned_down { border-top: 4px solid #993C1D; }
.sm-quiet        { border-top: 4px solid #b8b8b8; }
.sm-no_data      { border-top: 4px solid #d8d8d8; opacity: 0.7; }
.sm-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 0.6em;
  border-bottom: 1px solid #f0f0f0;
  padding-bottom: 0.5em;
}
.sm-title {
  font-weight: 700;
  font-size: 1em;
  color: #1a1a1a;
}
.sm-count {
  background: #f3f3f3;
  color: #555;
  font-size: 0.75em;
  font-weight: 600;
  padding: 1px 8px;
  border-radius: 10px;
}
.sm-sub {
  font-size: 0.82em;
  color: #888;
  margin-left: auto;
  font-style: italic;
}
.sm-rows { display: flex; flex-direction: column; gap: 4px; }
.sm-row {
  display: grid;
  grid-template-columns: 14px 1.4fr 1fr 1fr 1fr;
  align-items: center;
  gap: 8px;
  font-size: 0.88em;
  padding: 4px 0;
  border-bottom: 1px dashed #f4f4f4;
}
.sm-row:last-child { border-bottom: none; }
.sm-dot {
  width: 9px; height: 9px;
  border-radius: 50%;
  display: inline-block;
}
.sm-name { font-weight: 600; color: #222; }
.sm-basket {
  font-size: 0.78em;
  color: #888;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.sm-metric {
  font-variant-numeric: tabular-nums;
  font-size: 0.86em;
}
.sm-lbl {
  font-size: 0.72em;
  color: #999;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-right: 4px;
}
.sm-pos  { color: #2D7A3F; font-weight: 600; }
.sm-neg  { color: #A32D2D; font-weight: 600; }
.sm-flat { color: #888; }

@media (max-width: 900px) {
  .signal-matrix { grid-template-columns: 1fr; }
}
"""


def build_dashboard(root: Path) -> Path:
    week_dir = latest_week_dir(root)
    if week_dir is None:
        raise SystemExit("No archive/weekly/YYYY-WXX folder found — run fetch_prices.py first.")

    prices = load_csv(week_dir / "prices.csv")
    engagement = load_csv(week_dir / "engagement.csv")
    # Union Wikipedia + Google Trends rows into engagement — same schema, with
    # axis="wikipedia" / axis="trends". Render path treats them like any other axis.
    wikipedia = load_csv(week_dir / "wikipedia.csv")
    trends = load_csv(week_dir / "trends.csv")
    engagement = engagement + wikipedia + trends
    headlines_payload = load_json(week_dir / "headlines.json")

    if not prices:
        raise SystemExit(f"prices.csv missing or empty in {week_dir}")

    # Pull reporting period from the first OK price row
    reporting_period = ""
    for r in prices:
        if r.get("status") == "ok" and r.get("reporting_period"):
            reporting_period = r["reporting_period"]
            break
    if not reporting_period:
        reporting_period = f"week of {week_dir.name}"

    # Build points for the two quadrant charts
    eng_by_commodity: dict[str, dict[str, dict[str, str]]] = {}
    for r in engagement:
        c = r.get("commodity") or ""
        if not c:
            continue
        eng_by_commodity.setdefault(c, {})[r.get("axis") or ""] = r

    investor_points: list[tuple[str, str, float, float]] = []
    consumer_points: list[tuple[str, str, float, float]] = []
    wiki_points: list[tuple[str, str, float, float]] = []
    trends_points: list[tuple[str, str, float, float]] = []
    for r in prices:
        if r.get("status") != "ok":
            continue
        c = r["commodity"]
        b = r["basket"]
        p_z = to_float(r.get("zscore_wow"))
        if p_z is None:
            continue
        # Skip the Rice data-quality artifact from the chart (per the earlier
        # call-out — it's a Yahoo contract-roll, not a real -28σ move).
        if c == "Rice" and abs(p_z) > 10:
            continue
        inv = eng_by_commodity.get(c, {}).get("investor") or {}
        con = eng_by_commodity.get(c, {}).get("consumer") or {}
        wiki = eng_by_commodity.get(c, {}).get("wikipedia") or {}
        trd = eng_by_commodity.get(c, {}).get("trends") or {}
        inv_z = to_float(inv.get("zscore_wow"))
        con_z = to_float(con.get("zscore_wow"))
        wiki_z = to_float(wiki.get("zscore_wow"))
        trd_z = to_float(trd.get("zscore_wow"))
        if inv_z is not None:
            investor_points.append((c, b, p_z, inv_z))
        if con_z is not None:
            consumer_points.append((c, b, p_z, con_z))
        if wiki_z is not None:
            wiki_points.append((c, b, p_z, wiki_z))
        if trd_z is not None:
            trends_points.append((c, b, p_z, trd_z))

    investor_chart = render_quadrant_svg(
        title="Price vs investor engagement",
        subtitle=f"{reporting_period} · {len(investor_points)} commodities",
        axis_label_y="Investor engagement Z",
        points=investor_points,
        quadrant_labels={
            "tl": "Story brewing\nInvestors talking, price not yet",
            "tr": "Consensus rally\nMarkets and trade press agree",
            "bl": "Calm\nNeither moving",
            "br": "Quiet bull\nPrice moves, trade press silent",
        },
    ) if investor_points else ""

    consumer_chart = render_quadrant_svg(
        title="Price vs consumer engagement",
        subtitle=f"{reporting_period} · {len(consumer_points)} commodities",
        axis_label_y="Consumer engagement Z",
        points=consumer_points,
        quadrant_labels={
            "tl": "Story brewing\nPublic talking, price not yet",
            "tr": "Consensus rally\nMarkets and public agree",
            "bl": "Calm\nNeither moving",
            "br": "Quiet bull\nPrice moves, public silent",
        },
    ) if consumer_points else ""

    wiki_chart = render_quadrant_svg(
        title="Price vs Wikipedia awareness",
        subtitle=f"{reporting_period} · {len(wiki_points)} commodities",
        axis_label_y="Wikipedia views Z",
        points=wiki_points,
        quadrant_labels={
            "tl": "Curiosity spike\nReaders looking it up, price calm",
            "tr": "Mainstream moment\nPrice and awareness in sync",
            "bl": "Forgotten\nNo price action, no curiosity",
            "br": "Insider move\nPrice moves, public unaware",
        },
    ) if wiki_points else ""

    trends_chart = render_quadrant_svg(
        title="Price vs Google search interest",
        subtitle=f"{reporting_period} · {len(trends_points)} commodities",
        axis_label_y="Google Trends Z",
        points=trends_points,
        quadrant_labels={
            "tl": "Search-led\nPeople Googling, price flat",
            "tr": "Hot topic\nPrice and search in agreement",
            "bl": "Cold\nNo one searching, no movement",
            "br": "Quiet repricing\nPrice moves, no Google buzz",
        },
    ) if trends_points else ""

    # Assemble HTML
    parts: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        "<title>Commodity Pulse — Stage 2</title>",
        f"<style>{STYLE}</style>",
        "</head><body>",
        "<h1>Commodity Pulse — Stage 2 (price + engagement)</h1>",
        f"<p class='sub'>Reporting period: <strong>{html.escape(reporting_period)}</strong>"
        f" · Methodology v1.1 · Archive: <code>{html.escape(week_dir.name)}</code></p>",
    ]

    # v1.4: top-level signal detection + narrative + KPI strip + watchlist
    signals = collect_signals(prices, eng_by_commodity)
    parts.append("<div class='narrative'>")
    parts.append("<div class='narrative-head'>Signal this week</div>")
    parts.append(render_narrative(signals, reporting_period))
    parts.append("</div>")
    parts.append(render_kpi_strip(prices, eng_by_commodity, signals))

    # v1.5: The Signal Matrix — joint price × engagement classification.
    # Every commodity is grouped by what STORY its (price Z, engagement Z)
    # pair tells. This is the unified lens that replaces the price-vs-engagement
    # section split — one view, narrative-first.
    parts.append("<h2>Signal Matrix</h2>")
    parts.append("<p class='legend'>Every commodity grouped by the joint pattern of its price move and engagement signal. "
                 "Engagement Z = average across active axes (Wiki, Press, Disruption, Search). Read top groups first — "
                 "they tell this week's story without the table scrolling.</p>")
    parts.append(render_signal_matrix(prices, eng_by_commodity))

    parts.append("<h2>Watchlist</h2>")
    parts.append("<p class='legend'>Commodities ranked by outlier magnitude or divergence flag — read these first.</p>")
    parts.append(render_watchlist(signals, n=5))

    # Section 1: price table
    parts.append("<h2>Prices</h2>")
    parts.append("<p class='legend'>Colours: WoW/MoM/YoY cells scale from "
                 "<span class='swatch' style='background:rgb(248,210,210)'></span>red (down) to "
                 "<span class='swatch' style='background:rgb(210,218,210)'></span>neutral to "
                 "<span class='swatch' style='background:rgb(80,218,80)'></span>green (up), clipped at ±10%. "
                 "Outlier rows (|Z| &gt; 2.0) are highlighted yellow.</p>")
    parts.append(render_price_table(prices))

    # Section 2: quadrant charts
    if investor_chart or consumer_chart:
        parts.append("<h2>Divergence quadrants</h2>")
        parts.append("<p class='legend'>Each dot is a commodity at "
                     "(price Z, engagement Z). Dots in the top-left or bottom-right "
                     "corners — outside the ±1.5σ bands on both axes — are the "
                     "divergence flags from methodology §7 rule 3.</p>")
        parts.append("<div class='charts'>")
        parts.append(investor_chart or "<p class='note'>Investor chart unavailable — no engagement data.</p>")
        parts.append(consumer_chart or "<p class='note'>Consumer chart unavailable — no engagement data.</p>")
        parts.append(wiki_chart or "<p class='note'>Wikipedia chart unavailable — wikipedia.csv missing or empty.</p>")
        parts.append(trends_chart or "<p class='note'>Trends chart unavailable — trends.csv missing or empty.</p>")
        parts.append("</div>")
    else:
        parts.append("<h2>Divergence quadrants</h2>")
        parts.append("<p class='note'>Engagement data not yet available — engagement.csv is missing "
                     "or empty for this week. Run scripts/fetch_engagement.py once GDELT egress is open.</p>")

    # Section 3: engagement table
    parts.append("<h2>Engagement</h2>")
    if engagement:
        parts.append("<p class='legend'>Weekly article counts and Z-scores from GDELT, split by domain "
                     "filter (investor = financial trade press per §5; consumer = mainstream news per §5). "
                     "Z-score baseline is the prior 52 weeks, same as the price layer.</p>")
        parts.append(render_engagement_table(engagement))
    else:
        parts.append("<p class='note'>No engagement.csv for this week — Stage 2 fetch hasn't run yet.</p>")

    # Section 4: headlines
    parts.append("<h2>Top headlines for interesting commodities</h2>")
    if headlines_payload:
        parts.append("<p class='legend'>For each commodity flagged as interesting "
                     "(price |Z| &gt; 2, engagement |Z| &gt; 2, or divergence), GDELT's top 5 articles "
                     "from the past 7 days, ranked by hybrid relevance, split by investor vs "
                     "consumer domain filter. Per §5, qualitative direction comes from reading these "
                     "headlines — the dashboard does not classify sentiment.</p>")
        parts.append(render_headlines(headlines_payload))
    else:
        parts.append("<p class='note'>No headlines.json yet — Stage 2 fetch hasn't run.</p>")

    parts.append(
        f"<p class='footer'>Sources: Yahoo Finance v8 chart (prices), GDELT Doc 2.0 (engagement + headlines), "
        f"Wikipedia REST (awareness), Google Trends via pytrends (search). "
        f"Generated: {dt.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}. "
        f"Archive: <code>archive/weekly/{week_dir.name}/</code>. "
        f"Stage 3 (Comtrade trade flows) is not yet wired.</p>"
    )
    parts.append("</body></html>")

    out_path = root / "outputs" / "dashboard.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")
    return out_path


def main() -> int:
    p = argparse.ArgumentParser(description="Render the Stage 2 dashboard.html")
    p.add_argument("--root", default=None,
                   help="Project root (defaults to parent of scripts/)")
    args = p.parse_args()
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    out_path = build_dashboard(root)
    print(f"dashboard: {out_path}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
