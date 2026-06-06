#!/usr/bin/env python3
"""
Stage 2 — Wikipedia pageview engagement layer.

Pulls 54 weeks of daily pageviews per commodity from the Wikimedia REST API,
resamples to weekly Fri, and computes the same Z-score / outlier metrics as
fetch_engagement.py (methodology §4 / §7 rule 1). Output: a separate
`archive/weekly/YYYY-WXX/wikipedia.csv` with the same schema as engagement.csv
plus axis="wikipedia". build_dashboard.py reads it alongside engagement.csv.

The Wikipedia layer is methodologically additive — broad public-awareness
proxy that complements GDELT's press-coverage axes. Article slugs are chosen
to anchor on the commodity (e.g. "Petroleum" not "WTI_crude_(disambiguation)").

Wikimedia API: https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article
- No auth, no API key
- Returns daily {timestamp, views} per article
- Generous rate limits; we still space calls 1s apart out of politeness
- 1 call per commodity = 22 calls total = ~30 seconds wall time

Run:
    python scripts/fetch_wikipedia.py

Methodology: Methodology/commodity-dashboard-methodology-v1.1.md
Added 2026-W22 as v1.2 addition (Wikipedia not in original §5 spec).
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd
import requests

# Reuse the metric computation + CSV formatter from fetch_engagement so the
# math is identical to the press-coverage layer.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_engagement import (  # noqa: E402
    compute_engagement_metrics, _fmt_csv_value, ENGAGEMENT_COLUMNS,
    OUTLIER_Z, resolve_week_label, UNIVERSE,
)

WIKI_REST_URL = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
    "en.wikipedia.org/all-access/all-agents/{article}/daily/{start}/{end}"
)
WIKI_HEADERS = {
    "User-Agent": (
        "commodity-pulse-dashboard/1.2 (akshaysdesai87@gmail.com; "
        "https://github.com/akshay/commodity-dashboard)"
    ),
    "Accept": "application/json",
}
WIKI_TIMEOUT_S = 20
WIKI_SLEEP_S = 1.0   # generous limit on wikimedia side, still be polite

# Article slug per commodity — anchored on the commodity concept, not the
# trading instrument. Slugs follow Wikipedia URL convention (underscores).
# Validated by hand against en.wikipedia.org URLs as of 2026-05-29.
COMMODITY_TO_WIKI: dict[str, str] = {
    # Energy
    "WTI crude": "Petroleum",
    "Brent crude": "Brent_Crude",
    "Natural gas (Henry Hub)": "Natural_gas",
    "Thermal coal": "Coal",
    # Metals
    "Gold": "Gold",
    "Silver": "Silver",
    "Copper": "Copper",
    "Palladium": "Palladium",
    "Platinum": "Platinum",
    "Nickel": "Nickel",
    "Lithium (proxy)": "Lithium",
    # Ag softs
    "Arabica coffee": "Coffee",
    "Robusta coffee": "Robusta_coffee",
    "Cocoa": "Cocoa_bean",
    "Sugar": "Sugar",
    "Cotton": "Cotton",
    "Tea (Pink Sheet)": "Tea",
    # Grains / proteins
    "Wheat": "Wheat",
    "Corn": "Maize",
    "Soybeans": "Soybean",
    "Rice": "Rice",
    "Salmon (Pink Sheet)": "Salmon",
}


def fetch_wiki_daily(article: str, start: dt.date, end: dt.date
                     ) -> tuple[pd.Series | None, str | None]:
    """Fetch daily Wikipedia pageviews for an article.

    Returns (daily_series, error). error is None on success.
    """
    url = WIKI_REST_URL.format(
        article=article,
        start=start.strftime("%Y%m%d") + "00",
        end=end.strftime("%Y%m%d") + "00",
    )
    try:
        resp = requests.get(url, headers=WIKI_HEADERS, timeout=WIKI_TIMEOUT_S)
    except requests.RequestException as e:
        return None, f"HTTP error: {type(e).__name__}: {e}"

    if resp.status_code == 404:
        return None, f"article not found: {article}"
    if resp.status_code != 200:
        return None, f"HTTP {resp.status_code}: {resp.text[:200]}"

    try:
        payload = resp.json()
    except ValueError as e:
        return None, f"non-JSON: {e}"

    items = payload.get("items") or []
    if not items:
        return pd.Series(dtype="float64"), None

    rows: list[tuple[pd.Timestamp, float]] = []
    for it in items:
        ts_str = it.get("timestamp")
        views = it.get("views")
        if not ts_str or views is None:
            continue
        try:
            # timestamp format: YYYYMMDDHH
            ts = pd.to_datetime(ts_str[:8], format="%Y%m%d")
        except (ValueError, TypeError):
            continue
        try:
            rows.append((ts, float(views)))
        except (TypeError, ValueError):
            continue

    if not rows:
        return pd.Series(dtype="float64"), None

    idx, vals = zip(*rows)
    s = pd.Series(vals, index=pd.DatetimeIndex(idx),
                  name="views", dtype="float64").sort_index()
    s = s[~s.index.duplicated(keep="last")]
    return s, None


WIKI_COLUMNS = ENGAGEMENT_COLUMNS  # identical schema, simplifies dashboard merge


def build_wiki_rows(now: dt.datetime) -> list[dict[str, Any]]:
    end = now.date()
    start = end - dt.timedelta(weeks=54, days=3)
    refreshed = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows: list[dict[str, Any]] = []

    total = len(UNIVERSE)
    run_start = time.time()
    print(
        f"Wikipedia pull starting: {total} commodities, "
        f"~{int(total * (WIKI_SLEEP_S + 1.5) // 60) + 1} min estimated.",
        file=sys.stderr,
    )

    for idx, (basket, commodity, tier, primary, secondary) in enumerate(UNIVERSE, start=1):
        article = COMMODITY_TO_WIKI.get(commodity)
        elapsed = (time.time() - run_start) / 60.0
        eta = (elapsed / max(idx - 1, 1)) * (total - idx + 1) if idx > 1 else 0.0

        row: dict[str, Any] = {c: "" for c in WIKI_COLUMNS}
        row.update({
            "basket": basket, "commodity": commodity, "tier": tier,
            "axis": "wikipedia",
            "search_term": article or "(no article mapped)",
            "source": "Wikimedia REST (en.wikipedia.org pageviews)",
            "source_cadence": "Weekly aggregation of Wikimedia daily pageviews",
            "last_refreshed": refreshed,
            "is_outlier": False,
        })

        if not article:
            print(f"[{idx:3d}/{total}] {commodity:32s} -- no article mapped (skip)",
                  file=sys.stderr)
            row["status"] = "no_data"
            row["notes"] = "no COMMODITY_TO_WIKI entry"
            rows.append(row)
            continue

        print(f"[{idx:3d}/{total}] {commodity:32s} -> en.wp/{article:25s} "
              f"(elapsed {elapsed:4.1f}m, ETA {eta:4.1f}m) ...",
              file=sys.stderr, end=" ")
        sys.stderr.flush()

        series, err = fetch_wiki_daily(article, start, end)

        if err:
            print(f"FAILED: {err[:100]}", file=sys.stderr)
            row["status"] = "failed"
            row["notes"] = err[:200]
        else:
            metrics = compute_engagement_metrics(series)
            row.update(metrics)
            print(f"ok (vol={metrics.get('weekly_volume')}, "
                  f"Z={metrics.get('zscore_wow')})", file=sys.stderr)

        rows.append(row)
        time.sleep(WIKI_SLEEP_S)

    return rows


def write_wiki_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=WIKI_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt_csv_value(k, r.get(k, "")) for k in WIKI_COLUMNS})


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description="Stage 2 Wikipedia engagement (v1.2)")
    p.add_argument("--root", default=None)
    args = p.parse_args()
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    now = dt.datetime.utcnow()

    rows = build_wiki_rows(now)
    week_label, reporting_period = resolve_week_label(rows, now)
    wiki_csv = root / "archive" / "weekly" / week_label / "wikipedia.csv"
    write_wiki_csv(wiki_csv, rows)

    total = len(rows)
    ok = sum(1 for r in rows if r.get("status") == "ok")
    failed = sum(1 for r in rows if r.get("status") == "failed")
    insuf = sum(1 for r in rows if r.get("status") == "insufficient_history")
    no_data = sum(1 for r in rows if r.get("status") == "no_data")
    outliers = sum(1 for r in rows if r.get("is_outlier") is True)

    print()
    print(f"Wikipedia engagement run -- {week_label} ({reporting_period})")
    print(f"  rows={total}  ok={ok}  failed={failed}  insufficient_history={insuf}  no_data={no_data}")
    print(f"  outliers (|Z| > {OUTLIER_Z}) = {outliers}")
    print(f"  CSV: {wiki_csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
