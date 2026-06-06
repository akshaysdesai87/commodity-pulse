#!/usr/bin/env python3
"""
Stage 2 — Google Trends engagement layer.

Pulls 14 months of weekly relative search interest (0-100) per commodity from
Google Trends via the unofficial `pytrends` library. Computes the same Z-score
metrics as fetch_engagement.py and writes `archive/weekly/YYYY-WXX/trends.csv`.

Throttle reality:
  * Google Trends has no official API. pytrends scrapes the web UI.
  * Google rate-limits aggressively and stickily. The protections here:
      - 8-12 second random jitter between calls
      - Cool-off + retry on 429 (60s wait, single retry)
      - Hard abort after 5 consecutive failures (IP is flagged; stop now)
      - cat=12 (Business & Industrial) to nudge disambiguation
  * Expect occasional empty responses even on healthy pulls. The script marks
    those `no_data` and continues — §2 honesty.

Methodology v1.2 addition (Google Trends not in original §5 spec).

Run:
    python scripts/fetch_trends.py
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import random
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

# pytrends import is gated so the script gives a clear error if it's missing
try:
    from pytrends.request import TrendReq
    from pytrends.exceptions import TooManyRequestsError, ResponseError
except ImportError:
    print("ERROR: pytrends not installed. Run: pip install pytrends",
          file=sys.stderr)
    sys.exit(2)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_engagement import (  # noqa: E402
    compute_engagement_metrics, _fmt_csv_value, ENGAGEMENT_COLUMNS,
    OUTLIER_Z, resolve_week_label, UNIVERSE,
)

TRENDS_TIMEFRAME = "today 14-m"   # gives weekly granularity, ~60 buckets
TRENDS_CATEGORY = 12              # "Business & Industrial" — disambiguates
TRENDS_GEO = ""                   # global (don't restrict by country)
SLEEP_MIN_S = 8.0
SLEEP_MAX_S = 12.0
COOL_OFF_S = 60.0                 # wait this long on 429 before retry
ABORT_AFTER_CONSEC_FAILS = 5      # bail if Google is fully blocking us


def jitter_sleep() -> None:
    """Random sleep between SLEEP_MIN_S and SLEEP_MAX_S."""
    time.sleep(random.uniform(SLEEP_MIN_S, SLEEP_MAX_S))


def make_trend_client() -> TrendReq:
    """TrendReq with built-in retry/backoff + a modern browser UA.

    Google deprecated the older request shape pytrends ships with — they now
    return HTTP 400 on requests that don't carry a recent browser User-Agent
    and matching Accept-Language. Override here as a workaround.
    """
    return TrendReq(
        hl="en-US",
        tz=360,
        timeout=(10, 30),
        retries=2,
        backoff_factor=0.5,
        requests_args={
            "headers": {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/119.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "en-US,en;q=0.9",
                "Accept": "application/json, text/plain, */*",
            }
        },
    )


def fetch_trend_weekly(py: TrendReq, term: str
                       ) -> tuple[pd.Series | None, str | None]:
    """Pull weekly relative-interest series for `term`.

    Returns (series, error). On success, series is weekly 0-100 values.
    """
    try:
        py.build_payload(
            kw_list=[term],
            cat=TRENDS_CATEGORY,
            timeframe=TRENDS_TIMEFRAME,
            geo=TRENDS_GEO,
            gprop="",
        )
    except TooManyRequestsError:
        return None, "HTTP 429 rate-limited (build_payload)"
    except ResponseError as e:
        return None, f"ResponseError: {e}"
    except Exception as e:
        return None, f"build_payload error: {type(e).__name__}: {e}"

    try:
        df = py.interest_over_time()
    except TooManyRequestsError:
        return None, "HTTP 429 rate-limited (interest_over_time)"
    except Exception as e:
        return None, f"interest_over_time error: {type(e).__name__}: {e}"

    if df is None or df.empty or term not in df.columns:
        return pd.Series(dtype="float64"), None  # honest zero — Google returned nothing

    # Drop the auto-added 'isPartial' column if present; pull just the term col.
    s = df[term].astype("float64")
    s.name = "search_interest"
    s = s.sort_index()
    s = s[~s.index.duplicated(keep="last")]
    return s, None


def build_trends_rows(now: dt.datetime) -> list[dict[str, Any]]:
    refreshed = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows: list[dict[str, Any]] = []

    py = make_trend_client()
    total = len(UNIVERSE)
    run_start = time.time()
    consec_fails = 0

    print(
        f"Trends pull starting: {total} commodities at ~{int((SLEEP_MIN_S+SLEEP_MAX_S)/2)}s pacing. "
        f"Estimated ~{int(total * (SLEEP_MIN_S+SLEEP_MAX_S)/2 / 60) + 1} min.",
        file=sys.stderr,
    )

    for idx, (basket, commodity, tier, primary, secondary) in enumerate(UNIVERSE, start=1):
        elapsed = (time.time() - run_start) / 60.0
        eta = (elapsed / max(idx - 1, 1)) * (total - idx + 1) if idx > 1 else 0.0

        row: dict[str, Any] = {c: "" for c in ENGAGEMENT_COLUMNS}
        row.update({
            "basket": basket, "commodity": commodity, "tier": tier,
            "axis": "trends",
            "search_term": primary,
            "source": "Google Trends via pytrends (cat=12 Business)",
            "source_cadence": "Weekly relative search interest (0-100 scale)",
            "last_refreshed": refreshed,
            "is_outlier": False,
        })

        print(f"[{idx:3d}/{total}] {commodity:32s} term={primary!r:25s} "
              f"(elapsed {elapsed:4.1f}m, ETA {eta:4.1f}m) ...",
              file=sys.stderr, end=" ")
        sys.stderr.flush()

        series, err = fetch_trend_weekly(py, primary)

        # If 429, cool off and retry once
        if err and "429" in err:
            print(f"429; cooling {COOL_OFF_S:.0f}s & retry", file=sys.stderr, end=" ")
            time.sleep(COOL_OFF_S)
            series, err = fetch_trend_weekly(py, primary)

        if err:
            print(f"FAILED: {err[:100]}", file=sys.stderr)
            row["status"] = "failed"
            row["notes"] = err[:200]
            consec_fails += 1
        else:
            metrics = compute_engagement_metrics(series)
            row.update(metrics)
            n_pts = len(series) if series is not None else 0
            print(f"ok (pts={n_pts}, vol={metrics.get('weekly_volume')}, "
                  f"Z={metrics.get('zscore_wow')})", file=sys.stderr)
            consec_fails = 0

        rows.append(row)

        # Abort if Google is hard-blocking us
        if consec_fails >= ABORT_AFTER_CONSEC_FAILS:
            print(f"\nABORTING: {consec_fails} consecutive failures — "
                  f"Google appears to be blocking. {idx} of {total} processed.",
                  file=sys.stderr)
            # Fill remaining rows as 'failed' so the CSV has a row per commodity
            for basket2, commodity2, tier2, primary2, _ in UNIVERSE[idx:]:
                skip = {c: "" for c in ENGAGEMENT_COLUMNS}
                skip.update({
                    "basket": basket2, "commodity": commodity2, "tier": tier2,
                    "axis": "trends", "search_term": primary2,
                    "source": "Google Trends via pytrends (cat=12 Business)",
                    "source_cadence": "Weekly relative search interest (0-100 scale)",
                    "last_refreshed": refreshed,
                    "is_outlier": False,
                    "status": "failed",
                    "notes": "skipped after consecutive-failure abort",
                })
                rows.append(skip)
            break

        if idx < total:
            jitter_sleep()

    return rows


def write_trends_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ENGAGEMENT_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt_csv_value(k, r.get(k, "")) for k in ENGAGEMENT_COLUMNS})


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description="Stage 2 Google Trends engagement (v1.2)")
    p.add_argument("--root", default=None)
    args = p.parse_args()
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    now = dt.datetime.utcnow()

    rows = build_trends_rows(now)
    week_label, reporting_period = resolve_week_label(rows, now)
    trends_csv = root / "archive" / "weekly" / week_label / "trends.csv"
    write_trends_csv(trends_csv, rows)

    total = len(rows)
    ok = sum(1 for r in rows if r.get("status") == "ok")
    failed = sum(1 for r in rows if r.get("status") == "failed")
    insuf = sum(1 for r in rows if r.get("status") == "insufficient_history")
    no_data = sum(1 for r in rows if r.get("status") == "no_data")
    outliers = sum(1 for r in rows if r.get("is_outlier") is True)

    print()
    print(f"Trends engagement run -- {week_label} ({reporting_period})")
    print(f"  rows={total}  ok={ok}  failed={failed}  insufficient_history={insuf}  no_data={no_data}")
    print(f"  outliers (|Z| > {OUTLIER_Z}) = {outliers}")
    print(f"  CSV: {trends_csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
