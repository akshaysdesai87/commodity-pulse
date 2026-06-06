#!/usr/bin/env python3
"""
Stage 1 — Price layer for the Commodity Pulse Dashboard (methodology v1.1).

For each commodity in the universe:
  * pull daily closes from Yahoo Finance's v8 chart endpoint (Tier A/B),
  * resample to Fri-to-Fri weekly closes,
  * compute the six section-4 metrics + Z-score of this week's WoW move,
  * flag outliers per section 7 rule 1 (|Z| > 2.0),
  * write a row to archive/weekly/YYYY-WXX/prices.csv with the section-10
    metadata columns (source, source_cadence, reporting_period, last_refreshed).

Tier C (Pink Sheet: Tea, Salmon, Thermal coal) and Tier D (Lithium proxy)
are left as stubs for Stage 2 source wiring — see UNIVERSE below.

Also writes:
  * archive/weekly/YYYY-WXX/notes.md — placeholder weekly note (top 3
    Z-score movers + data-gap list).
  * outputs/dashboard.html — colour-coded single-file table.

Dependencies: pandas, requests (both standard in Anaconda; no yfinance needed).

Run:
    python scripts/fetch_prices.py

Methodology: Methodology/commodity-dashboard-methodology-v1.1.md
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import requests

# Yahoo Finance v8 chart endpoint. Public, no auth, no crumb required for
# daily history of futures contracts. Used by the yfinance library under the
# hood; we call it directly to keep the dependency footprint tiny so the
# script runs in any constrained sandbox (Cowork, scheduled tasks, etc.).
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
YAHOO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (commodity-pulse-dashboard/1.1; "
        "akshaysdesai87@gmail.com)"
    ),
    "Accept": "application/json",
}
YAHOO_TIMEOUT_S = 15

# ---------------------------------------------------------------------------
# Universe — keyed off commodity_universe.csv, tickers added by hand.
# Tuple: (basket, commodity, tier, ticker, source_cadence, pre_note)
# ticker=None means "stubbed, no automated source wired yet".
# ---------------------------------------------------------------------------
UNIVERSE: list[tuple[str, str, str, str | None, str, str | None]] = [
    ("Energy", "WTI crude", "A", "CL=F", "Daily (weekly Fri close)", None),
    ("Energy", "Brent crude", "A", "BZ=F", "Daily (weekly Fri close)", None),
    ("Energy", "Natural gas (Henry Hub)", "A", "NG=F", "Daily (weekly Fri close)", None),
    ("Energy", "Thermal coal", "C", None, "Monthly (Pink Sheet)",
     "TODO: automate World Bank Pink Sheet ingestion (monthly)"),

    ("Precious/Transition Metals", "Gold", "A", "GC=F", "Daily (weekly Fri close)", None),
    ("Precious/Transition Metals", "Silver", "A", "SI=F", "Daily (weekly Fri close)", None),
    ("Precious/Transition Metals", "Copper", "A", "HG=F", "Daily (weekly Fri close)", None),
    ("Precious/Transition Metals", "Palladium", "A", "PA=F", "Daily (weekly Fri close)", None),
    ("Precious/Transition Metals", "Platinum", "A", "PL=F", "Daily (weekly Fri close)", None),
    ("Precious/Transition Metals", "Nickel", "A", None, "Daily (weekly Fri close)",
     "TODO: LME nickel not available on yfinance; wire Alpha Vantage or LME API in Stage 2"),
    ("Precious/Transition Metals", "Lithium (proxy)", "D", None, "Weekly proxy (1-week lag)",
     "TODO: no free lithium-carbonate spot feed; wire Trading Economics / SMM in Stage 2"),

    ("Agricultural Softs", "Arabica coffee", "A", "KC=F", "Daily (weekly Fri close)", None),
    ("Agricultural Softs", "Robusta coffee", "A", None, "Daily (weekly Fri close)",
     "TODO: ICE Robusta not available on yfinance; wire Alpha Vantage in Stage 2"),
    ("Agricultural Softs", "Cocoa", "A", "CC=F", "Daily (weekly Fri close)", None),
    ("Agricultural Softs", "Sugar", "A", "SB=F", "Daily (weekly Fri close)", None),
    ("Agricultural Softs", "Cotton", "A", "CT=F", "Daily (weekly Fri close)", None),
    ("Agricultural Softs", "Tea (Pink Sheet)", "C", None, "Monthly (Pink Sheet)",
     "TODO: automate World Bank Pink Sheet ingestion (monthly)"),

    ("Grains/Proteins", "Wheat", "A", "ZW=F", "Daily (weekly Fri close)", None),
    ("Grains/Proteins", "Corn", "A", "ZC=F", "Daily (weekly Fri close)", None),
    ("Grains/Proteins", "Soybeans", "A", "ZS=F", "Daily (weekly Fri close)", None),
    ("Grains/Proteins", "Rice", "B", "ZR=F", "Daily (weekly Fri close) — thin liquidity",
     "Tier B — CBOT rough rice, thin contract, treat numbers with caution"),
    ("Grains/Proteins", "Salmon (Pink Sheet)", "C", None, "Monthly (Pink Sheet)",
     "TODO: automate World Bank Pink Sheet ingestion (monthly)"),
]

COLUMNS: list[str] = [
    "basket", "commodity", "tier", "ticker",
    "weekly_close", "wow_pct", "mom_pct", "yoy_pct",
    "high_52w", "low_52w", "vol_52w_annualised",
    "zscore_wow", "is_outlier",
    "source", "source_cadence", "reporting_period", "last_refreshed",
    "status", "notes",
]

OUTLIER_Z = 2.0  # section 7 rule 1


# ---------------------------------------------------------------------------
# Fetch + compute
# ---------------------------------------------------------------------------

def fetch_daily_close(ticker: str, now: dt.datetime) -> tuple[pd.Series | None, str | None]:
    """Return (daily_close_series, error). error is None on success.

    Calls Yahoo Finance's v8 chart endpoint directly:
        GET query1.finance.yahoo.com/v8/finance/chart/{ticker}
            ?period1=<unix>&period2=<unix>&interval=1d

    The response shape we rely on:
        chart.result[0].timestamp        -> list[int]  (unix seconds, UTC)
        chart.result[0].indicators.quote[0].close -> list[float|None]
        chart.error                       -> null on success
    """
    period1 = int((now - dt.timedelta(days=430)).timestamp())
    period2 = int(now.timestamp())
    url = YAHOO_CHART_URL.format(ticker=ticker)
    params = {
        "period1": period1,
        "period2": period2,
        "interval": "1d",
        "includePrePost": "false",
        "events": "div,splits",
    }
    try:
        resp = requests.get(url, params=params, headers=YAHOO_HEADERS, timeout=YAHOO_TIMEOUT_S)
    except requests.RequestException as e:
        return None, f"HTTP error: {type(e).__name__}: {e}"

    if resp.status_code != 200:
        return None, f"HTTP {resp.status_code}: {resp.text[:200]}"

    try:
        payload = resp.json()
    except ValueError as e:
        return None, f"non-JSON response: {e}"

    chart = (payload or {}).get("chart") or {}
    err = chart.get("error")
    if err:
        return None, f"yahoo error: {err.get('code')}: {err.get('description')}"

    results = chart.get("result") or []
    if not results:
        return None, "empty result array"
    result = results[0]

    timestamps = result.get("timestamp") or []
    quote_list = ((result.get("indicators") or {}).get("quote")) or []
    if not quote_list or not timestamps:
        return None, "missing timestamp or quote arrays"
    closes = quote_list[0].get("close") or []
    if not closes:
        return None, "missing close array"

    # Build a pandas Series indexed by date
    idx = pd.to_datetime(timestamps, unit="s", utc=True).tz_convert(None).normalize()
    s = pd.Series(closes, index=idx, name="Close", dtype="float64")
    s = s.dropna()
    if s.empty:
        return None, "no non-null close values after dropna"

    # Yahoo occasionally returns intraday duplicates for the latest day; keep last
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s, None


def compute_metrics(daily_close: pd.Series) -> dict[str, Any]:
    """Compute the six section-4 metrics + Z-score from a daily close series."""
    weekly = daily_close.resample("W-FRI").last().dropna()
    if len(weekly) < 2:
        return {
            "status": "insufficient_history",
            "notes": "fewer than 2 weekly closes",
            "is_outlier": False,
        }

    returns = weekly.pct_change().dropna()
    latest_close = float(weekly.iloc[-1])
    wow = float(returns.iloc[-1]) if len(returns) else None
    reporting_period = f"week ending Fri {weekly.index[-1].strftime('%Y-%m-%d')}"

    # MoM and YoY on weekly series (4 and 52 weeks prior)
    mom_pct = float(weekly.iloc[-1] / weekly.iloc[-5] - 1) if len(weekly) >= 5 else None
    yoy_pct = float(weekly.iloc[-1] / weekly.iloc[-53] - 1) if len(weekly) >= 53 else None

    # 52-week high/low on daily closes within the trailing year
    one_year_ago = weekly.index[-1] - pd.Timedelta(weeks=52)
    yr_slice = daily_close[(daily_close.index > one_year_ago) & (daily_close.index <= weekly.index[-1])]
    high_52w = float(yr_slice.max()) if not yr_slice.empty else None
    low_52w = float(yr_slice.min()) if not yr_slice.empty else None

    # Z-score: (r_t - mean_52_prior) / sd_52_prior, using the 52 returns
    # immediately preceding this week (exclusive of r_t itself).
    # Volatility: sd of those 52 weekly returns * sqrt(52).
    zscore = None
    vol_52w = None
    status = "ok"
    notes: list[str] = []

    if len(returns) >= 53:
        prior = returns.iloc[-53:-1]  # exactly 52 values, excluding current week
        mean_prior = float(prior.mean())
        sd_prior = float(prior.std(ddof=1))
        vol_52w = sd_prior * math.sqrt(52)
        if sd_prior > 0 and wow is not None:
            zscore = (wow - mean_prior) / sd_prior
        else:
            notes.append("zero SD in prior 52 weeks")
    else:
        status = "insufficient_history"
        notes.append(f"only {len(returns)} weekly returns available")

    is_outlier = bool(zscore is not None and abs(zscore) > OUTLIER_Z)

    return {
        "weekly_close": latest_close,
        "wow_pct": wow,
        "mom_pct": mom_pct,
        "yoy_pct": yoy_pct,
        "high_52w": high_52w,
        "low_52w": low_52w,
        "vol_52w_annualised": vol_52w,
        "zscore_wow": zscore,
        "is_outlier": is_outlier,
        "reporting_period": reporting_period,
        "status": status,
        "notes": "; ".join(notes) if notes else "",
    }


def build_rows(now: dt.datetime) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    refreshed = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    for basket, commodity, tier, ticker, cadence, pre_note in UNIVERSE:
        row: dict[str, Any] = {c: "" for c in COLUMNS}
        row["basket"] = basket
        row["commodity"] = commodity
        row["tier"] = tier
        row["ticker"] = ticker or ""
        row["source_cadence"] = cadence
        row["last_refreshed"] = refreshed
        row["is_outlier"] = False

        if ticker is None:
            row["source"] = (
                "World Bank Pink Sheet (not yet automated)"
                if "Pink Sheet" in cadence
                else "Proxy source (not yet automated)"
            )
            row["status"] = "stub"
            row["notes"] = pre_note or ""
            rows.append(row)
            continue

        print(f"[fetch] {commodity:32s} ({ticker}) ...", file=sys.stderr, end=" ")
        sys.stderr.flush()
        close, err = fetch_daily_close(ticker, now)
        row["source"] = f"yfinance:{ticker}"
        if err:
            print(f"FAILED: {err}", file=sys.stderr)
            row["status"] = "failed"
            row["notes"] = err
            rows.append(row)
            continue

        metrics = compute_metrics(close)
        row.update(metrics)
        # Merge in any pre_note with computed notes
        if pre_note:
            existing = str(row.get("notes") or "")
            row["notes"] = (existing + "; " + pre_note).strip("; ") if existing else pre_note

        print(f"ok (Z={metrics.get('zscore_wow')})", file=sys.stderr)
        rows.append(row)

    return rows


# ---------------------------------------------------------------------------
# Output writers
# ---------------------------------------------------------------------------

def _fmt_csv_value(key: str, v: Any) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        if key in {"wow_pct", "mom_pct", "yoy_pct", "vol_52w_annualised"}:
            return f"{v:.6f}"
        if key == "zscore_wow":
            return f"{v:.4f}"
        return f"{v:.4f}"
    return str(v)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt_csv_value(k, r.get(k, "")) for k in COLUMNS})


def _pct_colour(pct: float | None, max_abs: float = 0.10) -> str:
    if pct is None or (isinstance(pct, float) and math.isnan(pct)):
        return "background-color:#fafafa;color:#999"
    intensity = min(abs(pct) / max_abs, 1.0)
    if pct >= 0:
        r = int(240 - 160 * intensity)
        g = int(248 - 30 * intensity)
        b = int(240 - 160 * intensity)
    else:
        r = int(248 - 30 * intensity)
        g = int(240 - 160 * intensity)
        b = int(240 - 160 * intensity)
    return f"background-color:rgb({r},{g},{b})"


def _fmt_pct(v: Any) -> str:
    if v in ("", None):
        return "—"
    try:
        vf = float(v)
    except (TypeError, ValueError):
        return "—"
    if math.isnan(vf):
        return "—"
    return f"{vf * 100:+.2f}%"


def _fmt_num(v: Any, dp: int = 2) -> str:
    if v in ("", None):
        return "—"
    try:
        vf = float(v)
    except (TypeError, ValueError):
        return "—"
    if math.isnan(vf):
        return "—"
    return f"{vf:,.{dp}f}"


def _fmt_z(v: Any) -> str:
    if v in ("", None):
        return "—"
    try:
        vf = float(v)
    except (TypeError, ValueError):
        return "—"
    if math.isnan(vf):
        return "—"
    return f"{vf:+.2f}"


def _to_float(v: Any) -> float | None:
    if v in ("", None):
        return None
    try:
        vf = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(vf):
        return None
    return vf


def write_html(path: Path, rows: list[dict[str, Any]], now: dt.datetime, reporting_period: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    style = """
body { font-family: -apple-system, system-ui, "Segoe UI", Helvetica, Arial, sans-serif;
       max-width: 1280px; margin: 2em auto; padding: 0 1.25em; color: #222; }
h1 { margin-bottom: 0.2em; }
.sub { color: #666; margin: 0 0 1.25em; font-size: 0.92em; }
table { border-collapse: collapse; width: 100%; font-size: 0.87em; }
th, td { text-align: right; padding: 6px 9px; border-bottom: 1px solid #eee; white-space: nowrap; }
th.l, td.l { text-align: left; }
thead th { background: #f4f4f4; border-bottom: 2px solid #ccc; font-weight: 600; }
tr.basket-hdr td { background: #2d2d2d; color: #fff; font-weight: 600; text-align: left;
                   padding: 8px 10px; letter-spacing: 0.02em; }
tr.outlier td:first-child { box-shadow: inset 4px 0 0 0 #f2b800; padding-left: 12px; }
tr.outlier td { background-color: #fffbea; }
tr.stub td, tr.failed td { color: #999; font-style: italic; background: #fbfbfb; }
.pill { display: inline-block; padding: 1px 7px; border-radius: 10px; font-size: 0.78em;
        background: #eee; color: #333; font-style: normal; }
.pill.ok { background: #d3efd0; color: #1d6b1d; }
.pill.stub { background: #e0e0e0; color: #555; }
.pill.failed { background: #f4c7c7; color: #8a1a1a; }
.pill.insufficient_history { background: #ffd9a8; color: #7a4a00; }
.footer { margin-top: 1.75em; color: #666; font-size: 0.85em; line-height: 1.5; }
.legend { margin: 0.5em 0 1em; color: #666; font-size: 0.82em; }
.legend .swatch { display: inline-block; width: 14px; height: 10px; border: 1px solid #ccc;
                  vertical-align: middle; margin: 0 4px 0 10px; }
"""

    html: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        "<title>Commodity Pulse — Stage 1</title>",
        f"<style>{style}</style>",
        "</head><body>",
        "<h1>Commodity Pulse — Stage 1 (price layer)</h1>",
        f"<p class='sub'>Reporting period: <strong>{reporting_period}</strong> · Methodology v1.1</p>",
        "<p class='legend'>Colours: WoW/MoM/YoY cells scale from",
        "<span class='swatch' style='background:rgb(248,210,210)'></span>red (down)",
        "to <span class='swatch' style='background:rgb(210,218,210)'></span>neutral",
        "to <span class='swatch' style='background:rgb(80,218,80)'></span>green (up),",
        "clipped at ±10%. Outlier rows (|Z| &gt; 2.0) are highlighted yellow.</p>",
        "<table>",
        "<thead><tr>",
        "<th class='l'>Commodity</th><th>Tier</th>",
        "<th>Close</th><th>WoW</th><th>MoM</th><th>YoY</th>",
        "<th>52w high</th><th>52w low</th><th>Vol (ann.)</th>",
        "<th>Z (WoW)</th><th>Status</th>",
        "</tr></thead><tbody>",
    ]

    current_basket: str | None = None
    for row in rows:
        if row["basket"] != current_basket:
            current_basket = row["basket"]
            html.append(f"<tr class='basket-hdr'><td colspan='11'>{current_basket}</td></tr>")

        classes: list[str] = []
        is_out = row.get("is_outlier")
        if is_out is True or is_out == "true":
            classes.append("outlier")
        status = str(row.get("status") or "")
        if status in {"stub", "failed"}:
            classes.append(status)

        cls_attr = f" class='{' '.join(classes)}'" if classes else ""
        html.append(f"<tr{cls_attr}>")

        name = row["commodity"]
        if row.get("ticker"):
            name += f" <span style='color:#aaa;font-size:0.88em'>({row['ticker']})</span>"
        html.append(f"<td class='l'>{name}</td>")
        html.append(f"<td>{row['tier']}</td>")

        html.append(f"<td>{_fmt_num(row.get('weekly_close'))}</td>")

        for key in ("wow_pct", "mom_pct", "yoy_pct"):
            v = _to_float(row.get(key))
            style_str = _pct_colour(v)
            html.append(f"<td style='{style_str}'>{_fmt_pct(v)}</td>")

        html.append(f"<td>{_fmt_num(row.get('high_52w'))}</td>")
        html.append(f"<td>{_fmt_num(row.get('low_52w'))}</td>")

        vol = _to_float(row.get("vol_52w_annualised"))
        html.append(f"<td>{_fmt_pct(vol)}</td>")

        z = _to_float(row.get("zscore_wow"))
        z_style = ""
        if z is not None and abs(z) > OUTLIER_Z:
            z_style = "font-weight:700;color:#b8860b"
        html.append(f"<td style='{z_style}'>{_fmt_z(z)}</td>")

        pill_class = status if status else "ok"
        html.append(f"<td><span class='pill {pill_class}'>{status or 'ok'}</span></td>")
        html.append("</tr>")

    html.append("</tbody></table>")
    html.append(
        f"<p class='footer'>Source: yfinance (Tier A/B futures closes). "
        f"Last refreshed: {now.strftime('%Y-%m-%d %H:%M UTC')}. "
        f"Tier C (Pink Sheet monthly) and Tier D (lithium proxy) rows are stubbed "
        f"pending Stage 2 source wiring. See archive/weekly/ for the permanent CSV "
        f"and the weekly note.</p>"
    )
    html.append("</body></html>")

    path.write_text("\n".join(html), encoding="utf-8")


def write_notes(path: Path, rows: list[dict[str, Any]], reporting_period: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    # Top 3 by |Z|
    scored: list[tuple[float, float, dict[str, Any]]] = []
    for r in rows:
        z = _to_float(r.get("zscore_wow"))
        if z is None:
            continue
        scored.append((abs(z), z, r))
    scored.sort(reverse=True, key=lambda x: x[0])
    top3 = scored[:3]

    problems = [r for r in rows if str(r.get("status")) in {"failed", "stub", "insufficient_history"}]

    lines: list[str] = []
    lines.append(f"# Weekly note — {reporting_period}")
    lines.append("")
    lines.append("_Stage 1 placeholder — price layer only. Engagement, Comtrade, "
                 "themes, and wildcard sections will be added in later stages._")
    lines.append("")
    lines.append("## Largest Z-score movers (price)")
    lines.append("")
    if not top3:
        lines.append("_No commodities with a computable Z-score this week._")
    else:
        for _, zf, r in top3:
            direction = "up" if zf >= 0 else "down"
            wow = _to_float(r.get("wow_pct"))
            wow_s = f"{wow * 100:+.2f}%" if wow is not None else "—"
            flag = " **[outlier, |Z| > 2]**" if abs(zf) > OUTLIER_Z else ""
            lines.append(
                f"- **{r['commodity']}** _(basket: {r['basket']})_: "
                f"Z = {zf:+.2f}, WoW {wow_s} {direction}.{flag}"
            )
    lines.append("")

    lines.append("## Data gaps and stubbed sources")
    lines.append("")
    if not problems:
        lines.append("_No data gaps this week._")
    else:
        for r in problems:
            note = r.get("notes") or r.get("source") or ""
            lines.append(
                f"- **{r['commodity']}** ({r['tier']}) — status `{r['status']}`: {note}"
            )
    lines.append("")

    lines.append("## Wildcard")
    lines.append("")
    lines.append("_Pending — section 9 wildcard slot is filled in a later stage._")
    lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def resolve_week_label(rows: list[dict[str, Any]], now: dt.datetime) -> tuple[str, str]:
    """Pick the ISO-week folder name and a human-readable reporting period."""
    for r in rows:
        if str(r.get("status")) == "ok" and r.get("reporting_period"):
            rp = str(r["reporting_period"])
            try:
                date_str = rp.split(" ")[-1]
                friday = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
                iso = friday.isocalendar()
                return f"{iso[0]}-W{iso[1]:02d}", rp
            except (ValueError, IndexError):
                continue
    iso = now.date().isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}", "week ending (no data)"


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 1 price layer (methodology v1.1)")
    parser.add_argument("--root", default=None,
                        help="Project root (defaults to parent of scripts/)")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    now = dt.datetime.utcnow()

    rows = build_rows(now)
    week_label, reporting_period = resolve_week_label(rows, now)

    archive_dir = root / "archive" / "weekly" / week_label
    outputs_dir = root / "outputs"

    csv_path = archive_dir / "prices.csv"
    notes_path = archive_dir / "notes.md"
    html_path = outputs_dir / "dashboard.html"

    write_csv(csv_path, rows)
    write_notes(notes_path, rows, reporting_period)
    write_html(html_path, rows, now, reporting_period)

    total = len(rows)
    ok = sum(1 for r in rows if r.get("status") == "ok")
    stub = sum(1 for r in rows if r.get("status") == "stub")
    failed = sum(1 for r in rows if r.get("status") == "failed")
    insuf = sum(1 for r in rows if r.get("status") == "insufficient_history")
    outliers = sum(1 for r in rows if r.get("is_outlier") is True)

    print()
    print(f"Stage 1 run — {week_label} ({reporting_period})")
    print(f"  rows={total}  ok={ok}  stub={stub}  failed={failed}  insufficient_history={insuf}")
    print(f"  outliers (|Z| > {OUTLIER_Z}) = {outliers}")
    print(f"  CSV:   {csv_path}")
    print(f"  HTML:  {html_path}")
    print(f"  notes: {notes_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
