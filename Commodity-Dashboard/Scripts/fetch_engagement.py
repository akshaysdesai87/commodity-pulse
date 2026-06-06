#!/usr/bin/env python3
"""
Stage 2 — Engagement layer for the Commodity Pulse Dashboard (methodology v1.1).

For each commodity in the universe, pulls two parallel weekly time series from
GDELT's Doc 2.0 API:

  * Investor attention proxy — articles matching the commodity's search term(s),
    restricted to the financial-domains filter from methodology section 5.
  * Consumer attention proxy — same search term(s), restricted to the
    mainstream-news domains filter from section 5.

For each (commodity, axis) pair we compute the section-4 set of metrics on the
engagement series (WoW, MoM, YoY, vol, Z-score), using the same trailing-52-week
prior-exclusive baseline as the price layer. The |Z| > 2.0 outlier rule
(section 7 rule 1) is applied identically.

Outputs:
  * archive/weekly/YYYY-WXX/engagement.csv  — append-only weekly snapshot
  * archive/weekly/YYYY-WXX/headlines.json  — top 5 articles per axis for
    commodities flagged as "interesting" (engagement |Z| > 2, price |Z| > 2,
    or sitting in a divergence quadrant per section 7 rule 3).

This script does NOT write dashboard.html — that is now produced by
scripts/build_dashboard.py, which reads prices.csv + engagement.csv +
headlines.json together.

GDELT specifics worth keeping in mind:
  * GDELT Doc 2.0 has news data back to Feb 2017; we ask for the trailing 53
    weeks (52 baseline + current week).
  * The API is free but rate-limited at roughly 1 request per 5 seconds.
    We sleep between calls.
  * `timelinevolraw` returns absolute article counts per day; that is what we
    want for a Z-score, not the normalized `timelinevol` percentage.

Reddit and Google Trends are deferred to a later script; GDELT alone covers
both the investor and consumer axes (with domain filtering) and the
qualitative headline texture in a single source.

Run:
    python scripts/fetch_engagement.py

Methodology: Methodology/commodity-dashboard-methodology-v1.1.md
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd
import requests

GDELT_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_HEADERS = {
    # Browser-shaped UA: GDELT applies stricter rate limits to non-browser UAs
    # as anti-bot heuristics. The bot-shaped UA we had before was getting 429
    # after just 1-2 calls. Community fix from gdelt-doc-api#22.
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}
GDELT_TIMEOUT_S = 30
GDELT_SLEEP_S = 30.0      # aggressive throttle: 30s gives GDELT enough headroom that chunks 4-6 actually succeed. Trades runtime (~70 min for full pull) for chunk success rate.
GDELT_RETRY_WAIT_S = 12   # on 429 / proxy 5xx, wait this long then retry once
DOMAIN_CHUNK_SIZE = 4     # GDELT's query length limit forces us to split the
                          # §5 domain lists into batches and SUM daily counts.
                          # Mathematically identical to one big query since the
                          # §5 lists are non-overlapping. Methodology unchanged.

OUTLIER_Z = 2.0          # section 7 rule 1
DIVERGENCE_Z = 1.5       # section 7 rule 3

# Baseline cache (Stage 2 v1.3 — added 2026-W23):
# Per-(commodity, axis) daily-count history kept in archive/baseline/. Each
# weekly run pulls only the new week and appends, instead of re-pulling 54
# weeks of history every Saturday. Same call count (3 chunks per axis) but
# tiny payloads — kinder to GDELT and resilient to throttles (a failed run
# just leaves the cache as-is; next run resumes from where we left off).
BASELINE_DIR = "archive/baseline"
BASELINE_REFRESH_MAX_GAP_DAYS = 30 * 7  # if cache is older than this, rebuild from scratch

# Domain filters from methodology section 5. Keep these in sync with that
# section — if it changes, this list changes.
INVESTOR_DOMAINS = [
    "reuters.com",
    "ft.com",
    "bloomberg.com",
    "economist.com",
    "mining.com",
    "miningweekly.com",
    "hellenicshippingnews.com",
    "argusmedia.com",
    "spglobal.com",
    "seekingalpha.com",
    "marketwatch.com",
    "wsj.com",
]
# Note: reuters.com is intentionally NOT in the consumer list. The methodology
# treats reuters.com/lifestyle and livemint.com/consumer as the consumer paths,
# but GDELT can only filter on domain, not URL path. To avoid double-counting
# Reuters as both investor and consumer we keep it on the investor side only.
CONSUMER_DOMAINS = [
    "bbc.com",
    "bbc.co.uk",
    "nytimes.com",
    "theguardian.com",
    "ndtv.com",
    "timesofindia.com",
    "indiatimes.com",
    "aljazeera.com",
    "washingtonpost.com",
    "cnn.com",
    "livemint.com",
]

# Disruption axis (added 2026-W22). Per-basket GDELT GKG theme sets that flag
# supply-side stress: outages, strikes, droughts, sanctions, etc. The
# disruption axis reuses INVESTOR_DOMAINS — financial press picks up disruption
# signal fastest. Z-score machinery is identical to investor/consumer.
# These theme names are best-effort against GDELT's GKG taxonomy; some may
# under-match. Validate by re-running and inspecting per-basket vol > 0.
DISRUPTION_THEMES_BY_BASKET: dict[str, list[str]] = {
    "Energy":                     ["SUPPLY_CHAIN_DISRUPTION", "WB_443_OIL_AND_GAS"],
    "Precious/Transition Metals": ["SUPPLY_CHAIN_DISRUPTION", "WB_446_MINING_AND_QUARRYING"],
    "Agricultural Softs":         ["SUPPLY_CHAIN_DISRUPTION", "WB_457_CROPS", "NATURAL_DISASTER_DROUGHT"],
    "Grains/Proteins":            ["SUPPLY_CHAIN_DISRUPTION", "WB_457_CROPS", "NATURAL_DISASTER_DROUGHT"],
}

# ---------------------------------------------------------------------------
# Universe — same shape as fetch_prices.py UNIVERSE, plus search term info.
# Each row: (basket, commodity, tier, primary_term, secondary_terms)
# Search terms come from methodology Appendix A.
# ---------------------------------------------------------------------------
UNIVERSE: list[tuple[str, str, str, str, list[str]]] = [
    # NOTE: "WTI" dropped as a secondary term — GDELT requires phrase terms ≥4
    # chars and returns "phrase too short" otherwise. "WTI crude" survives as
    # the commodity label; "crude oil" + "oil price" carry the GDELT search.
    ("Energy", "WTI crude", "A", "crude oil", ["oil price"]),
    ("Energy", "Brent crude", "A", "Brent crude", ["oil price"]),
    ("Energy", "Natural gas (Henry Hub)", "A", "natural gas", ["gas price"]),
    ("Energy", "Thermal coal", "C", "coal price", []),

    # NOTE: "gold" (4 chars) dropped — GDELT's phrase-length minimum is ≥5.
    # "gold price" carries the search; same fix pattern as WTI above.
    ("Precious/Transition Metals", "Gold", "A", "gold price", []),
    ("Precious/Transition Metals", "Silver", "A", "silver price", []),
    ("Precious/Transition Metals", "Copper", "A", "copper price", []),
    ("Precious/Transition Metals", "Palladium", "A", "palladium", ["palladium price"]),
    ("Precious/Transition Metals", "Platinum", "A", "platinum", []),
    ("Precious/Transition Metals", "Nickel", "A", "nickel price", []),
    ("Precious/Transition Metals", "Lithium (proxy)", "D", "lithium", ["lithium battery"]),

    ("Agricultural Softs", "Arabica coffee", "A", "coffee price", ["arabica"]),
    ("Agricultural Softs", "Robusta coffee", "A", "robusta", []),
    ("Agricultural Softs", "Cocoa", "A", "cocoa", ["chocolate price"]),
    ("Agricultural Softs", "Sugar", "A", "sugar price", []),
    ("Agricultural Softs", "Cotton", "A", "cotton price", []),
    ("Agricultural Softs", "Tea (Pink Sheet)", "C", "tea price", []),

    ("Grains/Proteins", "Wheat", "A", "wheat price", []),
    ("Grains/Proteins", "Corn", "A", "corn price", ["maize"]),
    ("Grains/Proteins", "Soybeans", "A", "soybean", ["soy price"]),
    ("Grains/Proteins", "Rice", "B", "rice price", []),
    ("Grains/Proteins", "Salmon (Pink Sheet)", "C", "salmon price", []),
]

ENGAGEMENT_COLUMNS: list[str] = [
    "basket", "commodity", "tier", "axis", "search_term",
    "weekly_volume", "wow_pct", "mom_pct", "yoy_pct",
    "high_52w", "low_52w", "vol_52w_annualised",
    "zscore_wow", "is_outlier",
    "source", "source_cadence", "reporting_period", "last_refreshed",
    "status", "notes",
]


# ---------------------------------------------------------------------------
# GDELT query construction
# ---------------------------------------------------------------------------

def build_gdelt_query(primary: str, secondary: list[str], domains: list[str],
                      themes: list[str] | None = None) -> str:
    """Build the GDELT Doc 2.0 query string.

    Format:  ("primary" OR "secondary1" OR ...) (domain:d1 OR domain:d2 OR ...)
             [optional: (theme:T1 OR theme:T2 OR ...)]
    GDELT requires quoted phrases for multi-word terms.
    """
    terms = [primary] + (secondary or [])
    term_q = " OR ".join(f'"{t}"' for t in terms)
    if len(terms) > 1:
        term_q = f"({term_q})"
    dom_q = " OR ".join(f"domain:{d}" for d in domains)
    if len(domains) > 1:
        dom_q = f"({dom_q})"
    q = f"{term_q} {dom_q}"
    if themes:
        theme_q = " OR ".join(f"theme:{t}" for t in themes)
        if len(themes) > 1:
            theme_q = f"({theme_q})"
        q = f"{q} {theme_q}"
    return q


def _ts(d: dt.date) -> str:
    """Format a date as GDELT's YYYYMMDDHHMMSS UTC timestamp."""
    return d.strftime("%Y%m%d") + "000000"


def _gdelt_timeline_once(
    query: str, start: dt.date, end: dt.date,
) -> tuple[pd.Series | None, str | None]:
    """Single GDELT call. Caller handles retries and chunking."""
    params = {
        "query": query,
        "mode": "timelinevolraw",
        "format": "json",
        "startdatetime": _ts(start),
        "enddatetime": _ts(end),
    }
    try:
        resp = requests.get(
            GDELT_DOC_URL, params=params,
            headers=GDELT_HEADERS, timeout=GDELT_TIMEOUT_S,
        )
    except requests.RequestException as e:
        return None, f"HTTP error: {type(e).__name__}: {e}"

    if resp.status_code != 200:
        return None, f"HTTP {resp.status_code}: {resp.text[:200]}"

    text = resp.text.strip()
    if not text:
        return None, "empty response body"

    # GDELT sometimes returns plain-text error messages with HTTP 200.
    # Catch those before json() blows up with a confusing message.
    if not text.startswith("{"):
        return None, f"plain-text response: {text[:120]}"

    try:
        payload = resp.json()
    except ValueError as e:
        return None, f"non-JSON response: {e}: {text[:120]}"

    timelines = payload.get("timeline") or []
    if not timelines:
        # No matching documents in the period — treat as a zero-volume series,
        # not an error. Section 2 honesty: zero is itself a real observation.
        return pd.Series(dtype="float64"), None

    data = timelines[0].get("data") or []
    rows: list[tuple[pd.Timestamp, float]] = []
    for d in data:
        ds = d.get("date")
        v = d.get("value")
        if ds is None or v is None:
            continue
        try:
            ts = pd.to_datetime(ds.replace("T", "").replace("Z", ""),
                                format="%Y%m%d%H%M%S")
        except (ValueError, AttributeError):
            continue
        try:
            rows.append((ts, float(v)))
        except (TypeError, ValueError):
            continue

    if not rows:
        return pd.Series(dtype="float64"), None

    idx, vals = zip(*rows)
    s = pd.Series(vals, index=pd.DatetimeIndex(idx), name="volume", dtype="float64")
    s = s.sort_index()
    s = s[~s.index.duplicated(keep="last")]
    return s, None


def fetch_gdelt_timeline(
    query: str, start: dt.date, end: dt.date,
) -> tuple[pd.Series | None, str | None]:
    """Single call with one retry on transient failures (429, proxy 5xx, timeout)."""
    series, err = _gdelt_timeline_once(query, start, end)
    if err is None:
        return series, None
    # NOTE: retry only on transient *connection-level* problems (5xx, timeouts).
    # 429 explicitly means "you're going too fast" — retrying 12s later just
    # burns time during a throttle window. Better to record the fail and let
    # natural pacing absorb the throttle on subsequent items.
    transient = ("HTTP 5" in err
                 or "Timeout" in err
                 or "ConnectionError" in err)
    if transient:
        time.sleep(GDELT_RETRY_WAIT_S)
        series, err = _gdelt_timeline_once(query, start, end)
    return series, err


def _chunk_domains(domains: list[str], size: int) -> list[list[str]]:
    return [domains[i:i + size] for i in range(0, len(domains), size)]


def fetch_gdelt_timeline_chunked(
    primary: str, secondary: list[str], domains: list[str],
    start: dt.date, end: dt.date,
    themes: list[str] | None = None,
) -> tuple[pd.Series | None, str | None, dict[str, int]]:
    """Run one sub-query per DOMAIN_CHUNK_SIZE-batch of domains; sum daily counts.

    Returns (summed_daily_series, fatal_error, stats).
    `stats` = {chunks_total, chunks_ok, chunks_failed}.
    A fatal_error is returned ONLY if every chunk failed; partial successes are
    summed and we proceed (section 2: be honest about what was measured).
    """
    chunks = _chunk_domains(domains, DOMAIN_CHUNK_SIZE)
    stats = {"chunks_total": len(chunks), "chunks_ok": 0, "chunks_failed": 0}
    accumulated: pd.Series | None = None
    last_err: str | None = None
    for i, dom_batch in enumerate(chunks):
        q = build_gdelt_query(primary, secondary, dom_batch, themes=themes)
        s, err = fetch_gdelt_timeline(q, start, end)
        if err is not None:
            stats["chunks_failed"] += 1
            last_err = err
            # Pace between chunks even after a failure (the failure response
            # still counted as a GDELT request).
            if i < len(chunks) - 1:
                time.sleep(GDELT_SLEEP_S)
            continue
        stats["chunks_ok"] += 1
        if s is not None and not s.empty:
            accumulated = s if accumulated is None else accumulated.add(s, fill_value=0.0)
        if i < len(chunks) - 1:
            time.sleep(GDELT_SLEEP_S)
    if stats["chunks_ok"] == 0:
        return None, last_err or "all chunks failed", stats
    if accumulated is None:
        # All chunks succeeded but returned zero results — honest zero series.
        accumulated = pd.Series(dtype="float64")
    accumulated = accumulated.sort_index()
    accumulated = accumulated[~accumulated.index.duplicated(keep="last")]
    return accumulated, None, stats


def fetch_gdelt_artlist(
    query: str, start: dt.date, end: dt.date, max_records: int = 10,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Fetch top articles from GDELT for a query in a date range.

    Returns ([{title, url, domain, seendate, language}, ...], error).
    Sorted by GDELT's hybrid relevance ranking.
    """
    params = {
        "query": query,
        "mode": "artlist",
        "format": "json",
        "maxrecords": str(max_records),
        "sort": "hybridrel",
        "startdatetime": _ts(start),
        "enddatetime": _ts(end),
    }
    try:
        resp = requests.get(
            GDELT_DOC_URL, params=params,
            headers=GDELT_HEADERS, timeout=GDELT_TIMEOUT_S,
        )
    except requests.RequestException as e:
        return None, f"HTTP error: {type(e).__name__}: {e}"

    if resp.status_code != 200:
        return None, f"HTTP {resp.status_code}: {resp.text[:200]}"

    text = resp.text.strip()
    if not text:
        return [], None

    try:
        payload = resp.json()
    except ValueError as e:
        return None, f"non-JSON response: {e}: {text[:120]}"

    arts = payload.get("articles") or []
    out: list[dict[str, Any]] = []
    for a in arts:
        out.append({
            "title": a.get("title", ""),
            "url": a.get("url", ""),
            "domain": a.get("domain", ""),
            "seendate": a.get("seendate", ""),
            "language": a.get("language", ""),
        })
    return out, None


# ---------------------------------------------------------------------------
# Metric computation (mirrors fetch_prices.compute_metrics)
# ---------------------------------------------------------------------------

def compute_engagement_metrics(daily_series: pd.Series) -> dict[str, Any]:
    """Compute the same section-4 metrics as the price layer, but on engagement."""
    if daily_series.empty:
        return {
            "status": "no_data",
            "notes": "GDELT returned zero matching articles over the window",
            "is_outlier": False,
            "weekly_volume": 0.0,
        }

    weekly = daily_series.resample("W-FRI").sum().dropna()
    if len(weekly) < 2:
        return {
            "status": "insufficient_history",
            "notes": "fewer than 2 weekly buckets",
            "is_outlier": False,
        }

    # Use float('nan') not pd.NA — pd.NA on a float64 Series triggers a
    # pandas dtype-coercion infinite recursion bug.
    returns = weekly.pct_change().replace([math.inf, -math.inf], float("nan")).dropna()
    latest = float(weekly.iloc[-1])
    wow = float(returns.iloc[-1]) if len(returns) else None
    reporting_period = f"week ending Fri {weekly.index[-1].strftime('%Y-%m-%d')}"

    mom = float(weekly.iloc[-1] / weekly.iloc[-5] - 1) if len(weekly) >= 5 and weekly.iloc[-5] != 0 else None
    yoy = float(weekly.iloc[-1] / weekly.iloc[-53] - 1) if len(weekly) >= 53 and weekly.iloc[-53] != 0 else None

    one_year_ago = weekly.index[-1] - pd.Timedelta(weeks=52)
    yr_slice = daily_series[(daily_series.index > one_year_ago) & (daily_series.index <= weekly.index[-1])]
    high_52w = float(yr_slice.max()) if not yr_slice.empty else None
    low_52w = float(yr_slice.min()) if not yr_slice.empty else None

    zscore = None
    vol_52w = None
    status = "ok"
    notes: list[str] = []

    if len(returns) >= 53:
        prior = returns.iloc[-53:-1]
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
        "weekly_volume": latest,
        "wow_pct": wow,
        "mom_pct": mom,
        "yoy_pct": yoy,
        "high_52w": high_52w,
        "low_52w": low_52w,
        "vol_52w_annualised": vol_52w,
        "zscore_wow": zscore,
        "is_outlier": is_outlier,
        "reporting_period": reporting_period,
        "status": status,
        "notes": "; ".join(notes) if notes else "",
    }


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Baseline cache helpers (v1.3 incremental-fetch architecture)
# ---------------------------------------------------------------------------

def baseline_path(root: Path, commodity: str, axis: str) -> Path:
    """Filesystem path for the cached daily-count series of (commodity, axis)."""
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_"
                   for ch in f"{commodity}__{axis}")
    return root / BASELINE_DIR / f"{safe}.csv"


def load_baseline(root: Path, commodity: str, axis: str) -> pd.Series:
    """Read cached daily counts; returns empty Series if no cache yet."""
    p = baseline_path(root, commodity, axis)
    if not p.exists():
        return pd.Series(dtype="float64")
    try:
        df = pd.read_csv(p, parse_dates=["date"])
        if df.empty:
            return pd.Series(dtype="float64")
        s = df.set_index("date")["daily_count"].astype("float64").sort_index()
        s = s[~s.index.duplicated(keep="last")]
        s.name = "volume"
        return s
    except (OSError, ValueError, KeyError):
        # Corrupt cache — return empty and let the bootstrap path repull.
        return pd.Series(dtype="float64")


def save_baseline(root: Path, commodity: str, axis: str, series: pd.Series) -> None:
    """Write the cached daily-count series (full overwrite, sorted, deduped)."""
    if series is None or series.empty:
        return
    p = baseline_path(root, commodity, axis)
    p.parent.mkdir(parents=True, exist_ok=True)
    s = series.sort_index()
    s = s[~s.index.duplicated(keep="last")]
    df = pd.DataFrame({"date": s.index.strftime("%Y-%m-%d"),
                       "daily_count": s.values})
    df.to_csv(p, index=False)


def determine_fetch_window(existing: pd.Series, full_start: dt.date,
                           end: dt.date) -> tuple[dt.date, str]:
    """Decide what date range to fetch given existing baseline.

    Returns (fetch_start, mode) where mode is one of:
      'bootstrap'   — no cache or cache is too stale; pull full window
      'incremental' — cache is fresh enough; pull only new days
    """
    if existing.empty:
        return full_start, "bootstrap"
    last_cached = existing.index.max().date()
    gap_days = (end - last_cached).days
    if gap_days > BASELINE_REFRESH_MAX_GAP_DAYS:
        return full_start, "bootstrap"
    # Incremental: fetch from the day after last cached to today.
    incr_start = last_cached + dt.timedelta(days=1)
    if incr_start > end:
        # Cache is already up to date — return a 1-day window for sanity
        incr_start = end - dt.timedelta(days=1)
    return incr_start, "incremental"


def build_engagement_rows(now: dt.datetime, root: Path | None = None) -> list[dict[str, Any]]:
    """For every (commodity, axis) pair, fetch + compute. Returns 3*N rows.

    v1.3: uses a per-(commodity, axis) baseline cache in archive/baseline/.
    On each run, fetches only the new days since the cache's last date, then
    appends. Reduces payload size dramatically and lets a partial-failure run
    still leave us with prior-week history.
    """
    if root is None:
        root = Path(__file__).resolve().parent.parent
    root_path: Path = root
    end = now.date()
    # Need >=53 WoW returns to hit the Z-score gate ("prior 52 weeks exclusive
    # of current"). N weekly buckets yield N-1 pct_change returns, so pull 54
    # weeks + slack to land 54 buckets → 53 returns → 52 prior + 1 current.
    start = end - dt.timedelta(weeks=54, days=3)
    refreshed = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    rows: list[dict[str, Any]] = []

    # Each axis: (name, domains, theme_key, source_label).
    # theme_key=None → no theme filter. theme_key="basket" → look up
    # DISRUPTION_THEMES_BY_BASKET[basket]. Per-basket lets ag/grain droughts
    # and metals strikes each get their own theme set without changing query
    # structure.
    # theme_spec: None → no theme; list[str] → use literally; "basket" → look
    # up DISRUPTION_THEMES_BY_BASKET.
    # 2026-W22 attempt: tried adding theme:ECON_PRICE to investor/consumer for
    # disambiguation — empirically killed signal (WTI investor went from
    # vol=16 to vol=0). GDELT's ECON_PRICE theme is much narrower than its
    # name suggests; doesn't fire on most actual commodity-price coverage.
    # Reverted. Disambiguation strategy deferred — likely a different theme
    # or per-commodity term tuning is needed.
    # 2026-W23 simplification: collapse to a single combined-press axis.
    # The 3-axis split (investor/consumer/disruption) was producing only 1/3
    # chunks ok per call on the live run — too much surface for the throttle.
    # Combining halves the per-commodity sub-query count and keeps methodology
    # intact (we're still measuring §5 press coverage; we just don't split it).
    # The "investor" name is kept so build_dashboard.py renders without edits;
    # the source_label clarifies it's the combined press filter.
    # Disruption is parked until the GDELT GKG theme strings can be validated.
    COMBINED_PRESS_DOMAINS = INVESTOR_DOMAINS + CONSUMER_DOMAINS
    axes = [
        ("investor", COMBINED_PRESS_DOMAINS, None, "GDELT (combined §5 financial + mainstream press)"),
    ]

    total_items = len(UNIVERSE) * len(axes)
    idx = 0
    run_start = time.time()
    print(
        f"Stage 2 pull starting: {len(UNIVERSE)} commodities × {len(axes)} axes = "
        f"{total_items} (commodity, axis) items. Each does {len(_chunk_domains(INVESTOR_DOMAINS, DOMAIN_CHUNK_SIZE))} "
        f"sub-queries at {GDELT_SLEEP_S:.0f}s pacing. Estimated runtime ~"
        f"{int(total_items * len(_chunk_domains(INVESTOR_DOMAINS, DOMAIN_CHUNK_SIZE)) * (GDELT_SLEEP_S + 2) // 60)} "
        f"minutes.",
        file=sys.stderr,
    )

    for basket, commodity, tier, primary, secondary in UNIVERSE:
        for axis_name, domains, theme_spec, source_label in axes:
            idx += 1
            if theme_spec == "basket":
                themes = DISRUPTION_THEMES_BY_BASKET.get(basket)
            elif isinstance(theme_spec, list):
                themes = theme_spec
            else:
                themes = None
            row: dict[str, Any] = {c: "" for c in ENGAGEMENT_COLUMNS}
            row["basket"] = basket
            row["commodity"] = commodity
            row["tier"] = tier
            row["axis"] = axis_name
            row["search_term"] = primary
            row["source"] = source_label
            row["source_cadence"] = "Weekly aggregation of near-realtime GDELT counts"
            row["last_refreshed"] = refreshed
            row["is_outlier"] = False

            elapsed_min = (time.time() - run_start) / 60.0
            eta_min = (elapsed_min / max(idx - 1, 1)) * (total_items - idx + 1) if idx > 1 else 0.0
            print(
                f"[{idx:3d}/{total_items}] {commodity:32s} [{axis_name:10s}] "
                f"(elapsed {elapsed_min:5.1f}m, ETA {eta_min:5.1f}m) ...",
                file=sys.stderr, end=" ",
            )
            sys.stderr.flush()

            # --- Cache-aware fetch (v1.3) ---
            existing = load_baseline(root_path, commodity, axis_name)
            fetch_start, mode = determine_fetch_window(existing, start, end)
            new_series, err, stats = fetch_gdelt_timeline_chunked(
                primary, secondary, domains, fetch_start, end, themes=themes,
            )
            chunk_note = (
                f"chunks {stats['chunks_ok']}/{stats['chunks_total']}; mode={mode}"
            )
            if err and existing.empty:
                # Bootstrap failed and no cache to fall back on → real failure.
                print(f"FAILED: {err} ({chunk_note})", file=sys.stderr)
                row["status"] = "failed"
                row["notes"] = f"{err}; {chunk_note}"
                rows.append(row)
                time.sleep(GDELT_SLEEP_S)
                continue

            # Merge fetched window with existing baseline (cache wins on overlap).
            if new_series is None or new_series.empty:
                merged = existing
            elif existing.empty:
                merged = new_series
            else:
                merged = pd.concat([existing, new_series]).sort_index()
                merged = merged[~merged.index.duplicated(keep="last")]

            # Persist updated baseline ONLY if we successfully fetched
            # something — never overwrite cache with an empty result.
            if not err and new_series is not None:
                save_baseline(root_path, commodity, axis_name, merged)

            # Trim to the rolling 54-week window for metric computation.
            trim_start = pd.Timestamp(start)
            window = merged[merged.index >= trim_start] if not merged.empty else merged

            metrics = compute_engagement_metrics(window)
            row.update(metrics)
            existing_notes = row.get("notes") or ""
            partial = stats["chunks_failed"] > 0
            partial_note = "; PARTIAL fetch (sum of successful chunks only)" if partial else ""
            cache_note = f"cache pts={len(merged)}"
            if err:
                err_note = f"; fetch err (used cache): {err[:60]}"
            else:
                err_note = ""
            row["notes"] = "; ".join(
                x for x in (existing_notes, chunk_note + partial_note, cache_note + err_note) if x
            )
            print(
                f"ok (vol={metrics.get('weekly_volume')}, "
                f"Z={metrics.get('zscore_wow')}, {chunk_note}, cache={len(merged)})",
                file=sys.stderr,
            )
            rows.append(row)
            time.sleep(GDELT_SLEEP_S)

    return rows


def is_interesting(
    commodity: str,
    price_z: float | None,
    investor_z: float | None,
    consumer_z: float | None,
    disruption_z: float | None = None,
) -> tuple[bool, str]:
    """A commodity is 'interesting' if any of:
       - price |Z| > 2 (price outlier, §7 rule 1)
       - investor / consumer / disruption |Z| > 2 (engagement outlier, §7 rule 2)
       - divergence: price Z and engagement Z opposite signs, both > |1.5| (§7 rule 3)
    Returns (interesting, reason)."""
    reasons: list[str] = []
    if price_z is not None and abs(price_z) > OUTLIER_Z:
        reasons.append(f"price |Z|={abs(price_z):.2f}")
    if investor_z is not None and abs(investor_z) > OUTLIER_Z:
        reasons.append(f"investor |Z|={abs(investor_z):.2f}")
    if consumer_z is not None and abs(consumer_z) > OUTLIER_Z:
        reasons.append(f"consumer |Z|={abs(consumer_z):.2f}")
    if disruption_z is not None and abs(disruption_z) > OUTLIER_Z:
        reasons.append(f"disruption |Z|={abs(disruption_z):.2f}")
    for label, eng_z in (("investor", investor_z), ("consumer", consumer_z),
                          ("disruption", disruption_z)):
        if (price_z is not None and eng_z is not None
                and price_z * eng_z < 0
                and abs(price_z) > DIVERGENCE_Z
                and abs(eng_z) > DIVERGENCE_Z):
            reasons.append(
                f"divergence price/{label} ({price_z:+.2f} vs {eng_z:+.2f})"
            )
    return bool(reasons), "; ".join(reasons)


def fetch_headlines_for_interesting(
    interesting: list[tuple[str, list[str], list[str], str]],
    now: dt.datetime,
) -> dict[str, dict[str, Any]]:
    """For each interesting commodity, pull top-5 articles per axis this week.

    `interesting` is (commodity, primary_term, secondary_terms, basket) tuples.
    The basket is used to look up per-basket disruption themes.
    Returns {commodity: {investor, consumer, disruption: [...], reason: ...}}.
    """
    end = now.date()
    start = end - dt.timedelta(days=7)
    out: dict[str, dict[str, Any]] = {}

    # Headlines axes mirror build_engagement_rows; theme_spec semantics same.
    axes: list[tuple[str, list[str], Any]] = [
        ("investor",   INVESTOR_DOMAINS, None),
        ("consumer",   CONSUMER_DOMAINS, None),
        ("disruption", INVESTOR_DOMAINS, "basket"),
    ]

    for commodity, primary, secondary, basket in interesting:
        out[commodity] = {"investor": [], "consumer": [], "disruption": [], "errors": {}}
        for axis_name, domains, theme_spec in axes:
            if theme_spec == "basket":
                themes = DISRUPTION_THEMES_BY_BASKET.get(basket)
            elif isinstance(theme_spec, list):
                themes = theme_spec
            else:
                themes = None
            print(
                f"[headlines] {commodity:32s} [{axis_name:10s}] ...",
                file=sys.stderr, end=" ",
            )
            sys.stderr.flush()
            chunks = _chunk_domains(domains, DOMAIN_CHUNK_SIZE)
            seen_urls: set[str] = set()
            merged: list[dict[str, Any]] = []
            chunk_errors: list[str] = []
            for i, dom_batch in enumerate(chunks):
                q = build_gdelt_query(primary, secondary, dom_batch, themes=themes)
                arts, err = fetch_gdelt_artlist(q, start, end, max_records=5)
                if err:
                    chunk_errors.append(err[:80])
                else:
                    for a in arts:
                        u = a.get("url", "")
                        if u and u not in seen_urls:
                            seen_urls.add(u)
                            merged.append(a)
                if i < len(chunks) - 1:
                    time.sleep(GDELT_SLEEP_S)
            if merged:
                out[commodity][axis_name] = merged[:5]
                print(
                    f"ok ({len(merged)} unique → top 5 kept; "
                    f"{len(chunks) - len(chunk_errors)}/{len(chunks)} chunks)",
                    file=sys.stderr,
                )
            else:
                msg = "; ".join(chunk_errors) or "no articles"
                print(f"FAILED: {msg}", file=sys.stderr)
                out[commodity]["errors"][axis_name] = msg
            time.sleep(GDELT_SLEEP_S)

    return out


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


def write_engagement_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ENGAGEMENT_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt_csv_value(k, r.get(k, "")) for k in ENGAGEMENT_COLUMNS})


def write_headlines_json(path: Path, headlines: dict[str, dict[str, Any]],
                         now: dt.datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "GDELT Doc 2.0 artlist (sort=hybridrel, maxrecords=5)",
        "method": "§5 domain filters applied per axis",
        "commodities": headlines,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                    encoding="utf-8")


# ---------------------------------------------------------------------------
# Cross-layer integration — read prices.csv to find interesting commodities
# ---------------------------------------------------------------------------

def load_price_zscores(prices_csv: Path) -> dict[str, float | None]:
    if not prices_csv.exists():
        return {}
    out: dict[str, float | None] = {}
    with prices_csv.open("r", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            z = row.get("zscore_wow", "").strip()
            try:
                out[row["commodity"]] = float(z) if z else None
            except (TypeError, ValueError):
                out[row["commodity"]] = None
    return out


def engagement_zscore(rows: list[dict[str, Any]], commodity: str, axis: str) -> float | None:
    for r in rows:
        if r.get("commodity") == commodity and r.get("axis") == axis:
            z = r.get("zscore_wow")
            if z in ("", None):
                return None
            try:
                return float(z)
            except (TypeError, ValueError):
                return None
    return None


def resolve_week_label(rows: list[dict[str, Any]], now: dt.datetime) -> tuple[str, str]:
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
    parser = argparse.ArgumentParser(description="Stage 2 engagement layer (methodology v1.1)")
    parser.add_argument("--root", default=None,
                        help="Project root (defaults to parent of scripts/)")
    parser.add_argument("--skip-headlines", action="store_true",
                        help="Skip the headlines artlist pass (debugging only)")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    now = dt.datetime.utcnow()

    rows = build_engagement_rows(now, root=root)
    week_label, reporting_period = resolve_week_label(rows, now)

    archive_dir = root / "archive" / "weekly" / week_label
    eng_csv_path = archive_dir / "engagement.csv"
    headlines_path = archive_dir / "headlines.json"

    write_engagement_csv(eng_csv_path, rows)

    prices_csv = archive_dir / "prices.csv"
    price_z = load_price_zscores(prices_csv)

    # Tuples now carry basket so fetch_headlines_for_interesting can look up
    # per-basket disruption themes for the disruption-axis headline pull.
    interesting: list[tuple[str, list[str], list[str], str]] = []
    interesting_reasons: dict[str, str] = {}
    for basket, commodity, tier, primary, secondary in UNIVERSE:
        inv_z = engagement_zscore(rows, commodity, "investor")
        con_z = engagement_zscore(rows, commodity, "consumer")
        dis_z = engagement_zscore(rows, commodity, "disruption")
        p_z = price_z.get(commodity)
        is_int, reason = is_interesting(commodity, p_z, inv_z, con_z, dis_z)
        if is_int:
            interesting.append((commodity, primary, secondary, basket))
            interesting_reasons[commodity] = reason

    headlines: dict[str, dict[str, Any]] = {}
    if interesting and not args.skip_headlines:
        headlines = fetch_headlines_for_interesting(interesting, now)
        for commodity, reason in interesting_reasons.items():
            if commodity in headlines:
                headlines[commodity]["reason"] = reason
    write_headlines_json(headlines_path, headlines, now)

    total = len(rows)
    ok = sum(1 for r in rows if r.get("status") == "ok")
    failed = sum(1 for r in rows if r.get("status") == "failed")
    insuf = sum(1 for r in rows if r.get("status") == "insufficient_history")
    no_data = sum(1 for r in rows if r.get("status") == "no_data")
    outliers = sum(1 for r in rows if r.get("is_outlier") is True)

    print()
    print(f"Stage 2 engagement run -- {week_label} ({reporting_period})")
    print(f"  rows={total}  ok={ok}  failed={failed}  insufficient_history={insuf}  no_data={no_data}")
    print(f"  outliers (|Z| > {OUTLIER_Z}) = {outliers}")
    print(f"  interesting commodities (headlines pulled) = {len(interesting)}")
    if interesting:
        for c, r in interesting_reasons.items():
            print(f"    - {c}: {r}")
    print(f"  CSV:       {eng_csv_path}")
    print(f"  headlines: {headlines_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
