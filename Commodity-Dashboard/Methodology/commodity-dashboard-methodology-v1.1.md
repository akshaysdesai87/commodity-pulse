# Commodity Pulse Dashboard — Methodology (v1.1)

**Author:** Akshay Desai
**Version:** 1.1 (draft)
**Status:** Working document. Every definition will require revision after 12 weeks of operation.
**Review cadence:** Methodology to be re-examined every 12 weeks. Definitions that stop matching observed reality must be updated, not patched.

---

## 1. Purpose and scope

This dashboard is a private analytical tool tracking a defined universe of global commodities weekly. For each commodity, it captures price movement, behavioural engagement signals (split between investor and consumer proxies), and on a slower cadence, actual trade flow data. It produces a weekly snapshot, archives it permanently, and generates a short analytical note.

**Primary use:** Idea generation and situational awareness for flagship writing.
**Secondary use:** Empirical backbone for book-length work.
**Not for:** Trading decisions, forecasting, or anything beyond personal research and writing.

The dashboard exists to answer one question each week: *which commodities show the largest divergence between fundamental movement and public attention, and what does that divergence suggest?*

It is a structured companion to reading the world, not a substitute for it.

## 2. Core principle — the dashboard is a proxy, not a measurement

Every engagement metric in this dashboard is a proxy for something it cannot directly measure. Attention, sentiment, investor interest, consumer concern — none of these exist as clean quantitative signals in the world. They are inferred from observable traces: search volumes, news mentions, forum activity, publication frequency.

Every trade flow number is a proxy for commercial reality. Reported customs data lags and occasionally mismatches between exporter and importer reporting.

This means every finding from the dashboard is *directionally suggestive, not quantitatively precise*. The dashboard can reliably say that coffee attention rose sharply this week relative to last week. It cannot reliably say by exactly how much, nor that the rise is statistically significant, nor that it is driven by a specific cause.

Findings from this dashboard should always be framed in language that respects this limitation. When cited in public writing, the proxy nature of the measurement must be acknowledged — not necessarily in every sentence, but in the substrate document the public writing links to.

## 3. The commodity universe

### Selection principles

The dashboard tracks commodities that satisfy three criteria:

1. **Priced transparently** in a public, reliable source at at least weekly frequency.
2. **Discussed publicly** in a measurable way — appearing in news, search queries, or forum activity.
3. **Structurally interesting** — tied to geopolitics, climate, trade, consumption patterns, or cultural narratives worth writing about.

### Universe organised by basket (v1.1)

The universe is deliberately organised into baskets of **roughly equal methodological weight**, not equal economic importance. Oil moves more global value than cocoa, but cocoa is allocated comparable attention in the dashboard because narrative value, not economic value, is the dashboard's unit of interest.

This is a hedge against the author's own attractor bias toward high-volatility baskets (energy and metals) at the expense of agricultural softs where his best writing originates.

**Energy (4)** — WTI crude, Brent crude, Natural gas (Henry Hub), Thermal coal
**Precious and transition metals (7)** — Gold, Silver, Copper, Palladium, Platinum, Nickel, Lithium (proxy)
**Agricultural softs (6)** — Arabica coffee, Robusta coffee, Cocoa, Sugar, Cotton, Tea (via Pink Sheet)
**Grains and proteins (5)** — Wheat, Corn, Soybeans, Rice, Salmon (via Pink Sheet)

**Total: 22 commodities across 4 baskets.**

### Data availability tiering

Commodities are tagged by data availability so that the dashboard is honest about which ones have clean daily data and which depend on monthly Pink Sheet or proxy sources.

| Tier | Cadence | Commodities |
|---|---|---|
| A — Daily futures, clean | Daily (weekly snapshots Friday close) | WTI, Brent, Gold, Silver, Copper, Palladium, Platinum, Nickel, Arabica coffee, Robusta coffee, Cocoa, Sugar, Cotton, Wheat, Corn, Soybeans, Natural gas |
| B — Daily futures, thin | Weekly snapshots, note on liquidity | Rice (CBOT rough rice) |
| C — Monthly only | Monthly refresh from World Bank Pink Sheet | Tea, Salmon, Thermal coal |
| D — Proxy or derived | Weekly via proxy benchmark | Lithium (lithium carbonate China spot, 1-week lag) |

This tiering is shown in the dashboard so the author always knows the confidence level of each row.

### What is deliberately excluded from v1.1

- Equity-traded commodity producers (company shares)
- Currency pairs
- Cryptocurrencies
- Regional-only commodities (specific Indian spices, Japanese rice varieties) — v2 candidates
- Freight indices (Baltic Dry, shipping rates) — v2 candidate
- Cut flowers — data is too fragmented, covered through qualitative investigation only

## 4. Price metrics

### Data sources and refresh cadence

| Source | Type | Refresh cadence | Typical lag | Use |
|---|---|---|---|---|
| yfinance | Futures settlement prices | Daily (weekly pull) | Same-day | Primary for Tier A commodities |
| World Bank Pink Sheet | Monthly commodity prices | Monthly (typically first week of following month) | 1 month | Primary for Tier C commodities |
| FRED | US macro and commodity series | Daily/weekly/monthly depending on series | Varies | Fallback and context |
| Alpha Vantage | Spot and futures | Daily | Same-day | Fallback if yfinance fails |

Each commodity in the universe specifies its primary source. Fallbacks are used only if the primary fails. Missing data is never interpolated — it is flagged as a gap in the weekly note.

### Metrics captured per commodity per week

- **Weekly close** — Friday's closing price (or last available if Friday is a market holiday)
- **WoW % change** — week-over-week percentage change
- **MoM % change** — compared to 4 weeks prior
- **YoY % change** — compared to 52 weeks prior
- **1-year high and low** — for baseline context
- **Rolling 52-week volatility** — standard deviation of weekly returns, annualised
- **Z-score of this week's move** — (WoW % change − trailing 52-week mean) / trailing 52-week SD

**The Z-score is the most important of these.** It answers *"is this week's movement unusual relative to this commodity's own history?"* A 3% move in coffee may be routine (low Z). A 3% move in gold may be exceptional (high Z). The dashboard uses Z-score, not raw percentage, to flag price outliers.

### Cutoff convention

All weekly snapshots use **Friday close in the commodity's home exchange timezone**. The weekly run happens Saturday morning India time. Snapshots are identified by ISO week number.

### Definition reference per metric

Every metric in the dashboard carries a definition hoverable or linked to this section. The intent is that no number in the dashboard is presented without the reader (including the author, six months later) being able to immediately recall what it means and when it was sourced.

Each metric record in the dashboard includes:
- Metric name and definition
- Source
- Source cadence
- Last refresh timestamp for this metric in this row
- The period the metric represents (e.g., "week ending Friday 17 April 2026")

## 5. Engagement metrics

This section exists in tension with the preceding one. Prices are measured; engagement is inferred. Everything in this section should be read with that asymmetry in mind.

### The fundamental split: investors vs consumers

The dashboard distinguishes two types of attention based on **source channel**, not content.

**Investor attention proxy** — mentions of a commodity in channels primarily used by financial market participants.

**Consumer attention proxy** — mentions of a commodity in channels primarily used by the general public.

A retail investor reading a consumer news site is classified as a consumer in that moment. A commodity trader searching on Google is classified as a consumer in that moment. This is a known limitation. It is accepted because alternative methods (classifying individual mentions by user identity or intent) are not feasible at scale without paid tools.

The aggregate signal remains useful because *aggregate behaviour differs by channel even if individual behaviour does not*. Financial trade press activity rises when markets are reacting. Google Trends rises when consumers are reacting. **The divergence between the two is the diagnostically interesting signal, not the absolute level of either.**

### Investor attention — definition and sources

*Definition:* Weekly volume of new mentions of a commodity in financial trade publications and investment forums, where each publication or forum is classified as investor-oriented based on its audience.

*Sources for v1.1:*

| Source | Access | Refresh cadence | Lag |
|---|---|---|---|
| GDELT (financial domains filter) | Free API | Near real-time | 1-24 hours |
| Reddit (r/investing, r/commodities, r/wallstreetbets) | Free API with key | Near real-time | Minutes |
| Google Trends (Finance category) | Free via pytrends | Weekly | 1-3 days |

*Financial domains for GDELT filter (v1.1 list, revisable):*
reuters.com, ft.com, bloomberg.com, economist.com, mining.com, miningweekly.com, hellenicshippingnews.com, argusmedia.com, spglobal.com, seekingalpha.com, marketwatch.com, wsj.com

*Aggregation:* Each source reports its own weekly mention count. The investor engagement index combines them with equal weighting in v1.1. Weighting will be revisited after 12 weeks of observation.

*Known limitations:*
- Bloomberg and FT article bodies are paywalled. Only headlines and openings are captured via GDELT.
- Reddit data is noisy and subject to manipulation during volatile periods.
- Financial trade press mentions are lagged 1-3 days from the events they cover.
- Spikes caused by non-commodity news happening to mention a commodity (e.g., "coffee shops surge" mentioning coffee without being about coffee) are not filtered in v1.1.

### Consumer attention — definition and sources

*Definition:* Weekly change in public search interest and mainstream news mention volume for a commodity.

*Sources for v1.1:*

| Source | Access | Refresh cadence | Lag |
|---|---|---|---|
| Google Trends | Free via pytrends | Weekly | 1-3 days |
| GDELT (mainstream news filter) | Free API | Near real-time | 1-24 hours |

*Mainstream news domains for GDELT filter (v1.1 list, revisable):*
bbc.com, nytimes.com, theguardian.com, ndtv.com, timesofindia.com, aljazeera.com, washingtonpost.com, cnn.com, reuters.com/lifestyle, livemint.com/consumer

*Aggregation:* Google Trends (weekly search interest index) and GDELT consumer mention volume are combined into a single consumer engagement index.

*Weighting:* 60% Google Trends, 40% GDELT consumer. This is a judgement call. The reasoning: search behaviour more directly reflects consumer concern than news consumption, but news coverage captures consumer-relevant events that people may not search for. Weighting will be revisited after 12 weeks.

*Known limitations:*
- Search terms matter enormously. "Coffee" captures curiosity; "coffee futures" captures investor behaviour. Search term selection per commodity is documented in Appendix A.
- Google Trends is indexed 0-100 relative to its own history. Absolute comparability across commodities is not possible. Only within-commodity WoW changes are valid.
- News domain list over-weights English-language and Anglo/Indian sources. Geographic bias acknowledged.

### Search term mapping (v1.1)

Listed in Appendix A. Every commodity has a declared primary search term and optional secondary terms. Changes to search terms are logged in the revision history because they alter what the metric measures.

### Sentiment — explicitly deferred to v2

The v1.1 dashboard does not classify engagement as positive or negative. Sentiment classification on financial and commodity text is a known-hard problem with commercial error rates of 20-30%. Commodity-specific language ("glut," "squeeze," "premium," "shortage") is particularly prone to misclassification.

Until a reliable method is developed, the dashboard reports *volume of attention only*. When an outlier is flagged, the weekly note includes manually-reviewed headlines to establish qualitative direction.

Any use of "positive" or "negative" engagement in public writing derived from this dashboard must be flagged as a human judgement based on reading underlying articles, not as automated classification.

### Themes and story context

For each commodity flagged as an engagement outlier in a given week, the dashboard extracts the top 10 headlines from GDELT across all classified sources. Headlines are clustered into themes using topic similarity (LLM-based clustering in v1.1).

The weekly note reports the texture of attention, not just the volume. Example: *"This week's palladium spike is clustered around three themes: South African mining disruptions (5 headlines), EV transition analyst reports (3 headlines), Russia sanctions discussion (2 headlines)."*

### Hashtag tracking — deferred to v2

LinkedIn hashtag data is closed to automated access. Twitter/X API is paid and rate-limited to a degree that makes aggregate hashtag tracking impractical. This feature is deferred pending budget for a social listening tool, or acceptance that the signal cannot be captured without paid access.

## 6. Trade flow layer — Comtrade integration

This layer operates on a fundamentally different time lag than price or attention data, and is structurally different.

### Purpose

To surface structural supply and demand shifts that price and attention data cannot show. It answers questions about *who is trading with whom* rather than *what is the market doing this week*.

This is what makes a piece like the Pistachio investigation possible. Price data alone tells you Iranian pistachios cost $X. Flow data tells you Iran's share of global exports fell from 52% to 27% over a decade as the USA industrialised production. The second story is the more interesting one and it is invisible without Comtrade.

### Data source

| Source | Access | Refresh cadence | Lag |
|---|---|---|---|
| UN Comtrade | Free API (free key for higher limits) | Monthly refresh of full universe | 2-4 months from reporting period |

### Refresh cadence

**Monthly, not weekly.** On the first Saturday of each month, Cowork pulls the latest available Comtrade data for every commodity in the universe.

The latest available data on any given first Saturday is typically the reporting period from 3 months prior. This gap must be shown in the dashboard — every Comtrade figure displays its reporting period, not just the refresh date.

### Metrics captured per commodity per month

- **Top 5 exporters** — countries and their share of global export value
- **Top 5 importers** — countries and their share of global import value
- **YoY share change** — for each top exporter and importer, comparing to the same reporting period one year prior
- **Bilateral corridors larger than 5% of total trade** — country A to country B flows that exceed 5% of global trade in this commodity
- **Implied unit values** — total USD value divided by total quantity, broken down by exporting country (reveals premium vs discount corridors — Iranian pistachios priced higher than American in certain destinations, for example)
- **Herfindahl-Hirschman concentration index** — measures how concentrated global supply is. A commodity where one country has 80% of exports has an HHI near 6400; a commodity where 10 countries each have 10% has an HHI of 1000. High HHI indicates supply fragility.

### Integration with the weekly note

When a weekly note mentions a commodity flagged as an outlier in price or attention, it also checks the most recent Comtrade data for that commodity. If there is a structural shift underway (a major exporter losing share, a new bilateral corridor emerging, concentration rising or falling notably), the note surfaces that context.

Example: *"Coffee prices rose 4% this week on Brazilian drought headlines. Comtrade's latest available data (Q4 2025, three months lagged) shows Vietnam's coffee exports to China grew 38% year-over-year in 2025 while exports to Europe were flat. The price story is familiar; the flow story is less so."*

### Labelling convention

Comtrade findings are always labelled with their reporting period, not the refresh date. The weekly note distinguishes between "price and attention this week" and "flows as of [N months ago]."

## 7. Outlier flagging rules

Defining "outlier" is a methodological commitment, not a display choice. The dashboard flags a commodity as noteworthy when it meets any of the following:

1. **Price Z-score > |2.0|** — this week's price move is more than two standard deviations from its trailing 52-week mean.
2. **Engagement Z-score > |2.0|** on either investor or consumer axis.
3. **Divergence flag** — when price Z and engagement Z are of opposite sign and both exceed |1.5|. This captures markets moving one way while public attention moves another. Frequently the most interesting condition for a writer.
4. **Cross-commodity theme flag** — when three or more commodities in the same basket trigger outlier status in the same week, the basket theme is flagged.
5. **Comtrade structural shift** — when a monthly Comtrade refresh shows a change in exporter share > 5 percentage points YoY for any top-5 country, or a new bilateral corridor crossing the 5% threshold, the commodity is flagged for that month.

Routine movement below these thresholds is shown in the dashboard but not highlighted in the weekly note.

### Basket-balanced outlier surfacing

The weekly note does not simply list the top N outliers globally. That would over-represent energy and metals, which have higher typical volatility.

**The weekly note surfaces the single most noteworthy movement within each basket**, even if that movement is smaller in absolute Z-score than outliers in a different basket. A loud week in oil does not crowd out a quiet but interesting week in coffee from the analytical output.

This is a deliberate hedge against the author's writing drift toward always writing about the loudest commodities. The discipline is enforced at the dashboard level, not left to the author's weekly judgement.

## 8. Writing range discipline

The dashboard feeds a writing practice whose strength is range across systems. To protect this range:

**The rolling four-piece rule.** Over any four consecutive flagship pieces, at least two distinct commodity baskets must be represented. If three pieces in a row have drawn from the same basket, the next piece must draw from a different basket, even if the dashboard's strongest outlier that week is within the recently-used basket.

**The dashboard serves the writing range, not the inverse.** The dashboard may flag oil as the week's strongest outlier. If the writing range says this week's piece should draw from agricultural softs, the writing wins. The oil observation is archived and can feed future work when the range allows.

## 9. The wildcard

Each weekly note includes one curious fact, historical anecdote, geographic observation, or scientific note related to at least one commodity that appeared in the week's dashboard. Not necessarily the biggest outlier — any commodity.

### Purpose

- Serves the "Ordinary as Portal" pillar of the author's writing blueprint
- Keeps the Saturday-morning reading experience fresh over months
- Builds, over time, a curated folk-knowledge archive around commodities as a byproduct

### Categories of acceptable wildcard material

- **Historical** — the year coffee was banned in Mecca, when the London Metal Exchange was founded, how "bull market" originated in 1720s commodity trade
- **Scientific** — why palladium is specifically useful in catalytic converters, how salmon farming changes flesh colour, why Egyptian cotton has longer fibres than American
- **Geographic** — why Chilean copper supply depends on one specific port, why wheat prices are sensitive to the Kerch Strait
- **Cultural** — commodities in folk songs, religious rituals, place names
- **Etymological** — origin of "palladium," why salt gave us "salary," why "muslin" came from a specific Iraqi city

### Sources

Wikipedia's commodity and materials pages, FAO documents, USGS Mineral Commodity Summaries, Encyclopedia Britannica, peer-reviewed journals where accessible, historical atlases. The fact must be citable so the author can verify it before using it in writing.

### Constraint

The wildcard is a **one-paragraph factual nugget with a source citation, not a mini-essay**. It is never AI-generated prose. If the author uses the fact in a flagship piece, the prose around it is written by the author, not by Cowork.

Example format:

> **Wildcard this week:** Palladium's name comes from the asteroid Pallas, discovered in 1802 and named after the Greek goddess of wisdom. The element was isolated from the asteroid's mineral samples by William Hyde Wollaston the following year. Until the catalytic converter mandate of the 1970s, palladium was a chemical curiosity with almost no industrial use. Today roughly 80% of global demand comes from auto catalysts.
>
> *Source: USGS Mineral Commodity Summary 2024, Palladium entry; Wollaston, Phil. Trans. R. Soc., 1803.*

## 10. Data freshness and lag — consolidated reference

Every data point in the dashboard carries, alongside the value, the following metadata:

1. **What it means** — link to the metric definition
2. **Source** — specific provider
3. **Source cadence** — how often the source updates
4. **Reporting period** — what date range the value represents
5. **Last refreshed** — when Cowork last pulled it

This is the single most important discipline in the dashboard. Without it, the author can misread a 3-month-lagged Comtrade figure as current, or compare a stale Pink Sheet monthly price against a fresh weekly yfinance number. The metadata protects against that confusion.

Consolidated lag reference:

| Data type | Source | Cadence | Typical lag |
|---|---|---|---|
| Futures prices | yfinance | Daily; weekly snapshot Fri close | Same-day |
| Pink Sheet prices | World Bank | Monthly, first week of following month | 1 month |
| Google Trends | pytrends | Weekly | 1-3 days |
| GDELT | GDELT API | Near real-time | 1-24 hours |
| Reddit | Reddit API | Near real-time | Minutes |
| Comtrade | UN Comtrade API | Monthly pull | 2-4 months |

## 11. Archive — the non-negotiable commitment

Every weekly and monthly snapshot is permanently archived. The archive is the single most important output of this dashboard. It becomes the empirical backbone of book-length work.

### Structure

```
/archive/
  /weekly/
    2026-W17/
      prices.csv
      engagement_investor.csv
      engagement_consumer.csv
      themes.json
      headlines.json
      chart.png
      notes.md
      wildcard.md
      methodology-version.txt
      source-status.json
  /monthly/
    2026-M04/
      comtrade_top_exporters.csv
      comtrade_top_importers.csv
      comtrade_bilateral_corridors.csv
      comtrade_unit_values.csv
      comtrade_concentration.csv
      comtrade_summary.md
      methodology-version.txt
      source-status.json
```

All files are plain-text or standard formats. Nothing in proprietary binary. The archive must remain readable in ten years without specialised tools.

### Rules

- Archives are **append-only**. Once written, never modified. Corrections are added as separate files alongside the original.
- Archives are **versioned against methodology**. Each snapshot records which methodology version applied.
- Archives are **backed up weekly** to a second location (cloud, external drive, or Git).
- Archives never contain interpolated or estimated values. Missing data is marked as missing.

## 12. The weekly note

Each Saturday, Cowork produces an analytical note summarising the week's snapshot. Target length: 400-600 words.

### Purpose

1. **Forcing interpretation.** Reducing data to prose weekly builds pattern recognition over months.
2. **Creating the chronicle.** 52 notes in a year becomes a longitudinal record.
3. **Producing idea leads.** Flagged outliers become candidates for flagship pieces.

### Required sections

1. **Headline observation** — the single most noteworthy thing this week
2. **Basket-balanced rundown** — one flagged commodity per basket, with its Z-score, theme, and any Comtrade context if a monthly refresh happened recently
3. **Divergence flags** — any commodity where price and attention moved in opposite directions
4. **Wildcard** — one curious fact
5. **Data gaps** — explicit list of any source that failed or returned incomplete data this week

### Constraints

- Description separated from interpretation. "Palladium rose 4%" is description. "Palladium rose because of strikes" is interpretation and must be flagged as inference, not fact.
- Language respects statistical limits. "Unusual" is acceptable when Z-score > 2. "Significant" is not.
- Data gaps are always named explicitly. Silent gaps are forbidden.
- Comtrade references always carry their reporting period.

## 13. What this dashboard is NOT designed to do

- It is not a trading tool. Findings never inform investment decisions.
- It is not a forecast.
- It is not an academic study. Cannot be cited in peer-reviewed work without further validation.
- It is not a complete picture. Entire industries are absent (defence commodities, many rare earths, pharma intermediates).
- It is not journalism. Findings are leads, not stories. Every story requires further reporting before publication.
- It is not neutral. Every section above encodes judgement.

## 14. Biases this instrument likely has — stated explicitly

1. **Anglo-centric source selection.** English-language publications over-represented. Chinese, Arabic, Spanish, Portuguese commodity coverage under-weighted.

2. **Writer's selection bias.** Universe partially chosen because these are commodities the author finds interesting. Important but uninteresting-to-author commodities (potash, for example) may be absent. Biases output toward stories author already inclined to tell.

3. **Recency bias in engagement.** All proxies sensitive to recent news cycles. Better at catching spikes than sustained low-level interest.

4. **Proxy cascading.** Investor attention is a proxy for investor interest. Interest is a proxy for expectation. Expectation is a proxy for real-world impact. Each layer adds error.

5. **Attractor bias toward high-volatility baskets.** Even with basket balancing, the tendency to drift toward energy and metals remains. Requires quarterly audit of last N weekly notes for basket distribution.

6. **Availability heuristic in the weekly note.** Cowork-written notes will naturally emphasise most visible outliers, reinforcing attention to the already-attended. Consider periodic *anti-notes* reviewing commodities with no unusual movement.

7. **Selection on the dependent variable.** Flagged outliers inherit the threshold choices in section 7. Different thresholds would flag different stories.

8. **Comtrade reporting asymmetries.** Exporter-reported and importer-reported figures often mismatch. The dashboard uses exporter figures where available, importer as fallback, but the mismatch itself is sometimes the story.

## 15. Revision log

| Version | Date | Changes |
|---|---|---|
| 1.0 | [initial draft] | Initial methodology |
| 1.1 | [this draft] | Added basket-balanced outlier flagging; writing range discipline; Comtrade integration; wildcard slot; data availability tiering; consolidated lag reference; metadata requirements per data point |

---

## Appendix A — Search term mapping

Listed per commodity. Changes logged in revision history.

| Commodity | Primary Trends term | Secondary terms |
|---|---|---|
| WTI crude | "crude oil" | "oil price", "WTI" |
| Brent crude | "Brent crude" | "oil price" |
| Gold | "gold price" | "gold" |
| Silver | "silver price" | — |
| Copper | "copper price" | — |
| Palladium | "palladium" | "palladium price" |
| Platinum | "platinum" | — |
| Nickel | "nickel price" | — |
| Lithium | "lithium" | "lithium battery" |
| Arabica coffee | "coffee price" | "arabica" |
| Robusta coffee | "robusta" | — |
| Cocoa | "cocoa" | "chocolate price" |
| Sugar | "sugar price" | — |
| Cotton | "cotton price" | — |
| Tea | "tea price" | — |
| Wheat | "wheat price" | — |
| Corn | "corn price" | "maize" |
| Soybeans | "soybean" | "soy price" |
| Rice | "rice price" | — |
| Salmon | "salmon price" | — |
| Natural gas | "natural gas" | "gas price" |
| Thermal coal | "coal price" | — |

These terms are a first cut. Many are likely ambiguous (e.g., "gold" captures jewellery, "silver" captures precious metal colour references). Search term refinement is a quarterly review task.

## Appendix B — Outstanding methodological questions

1. Should the consumer/investor weighting (60/40 in section 5) be empirically derived rather than assumed?
2. Should Z-score thresholds for outlier flagging adapt to each commodity's volatility profile?
3. How should the dashboard handle commodities whose "common name" ambiguates with other meanings?
4. When a commodity is subject to sustained structural change (palladium during EV transition), should the trailing 52-week Z-score baseline be adjusted?
5. Should social media hashtag data be purchased from a third-party tool in v2?
6. What is the right schedule for methodology revision — 12 weeks as specified, or tied to observed drift?
7. Should Comtrade use exporter-reported or importer-reported figures when they diverge, and how large must divergence be before the mismatch itself is flagged?
8. Should the wildcard be constrained to commodities that appeared in the week's outlier list, or free to draw from any commodity in the universe?

## Appendix C — Stress tests to apply before v2

1. *The Harford test:* Could a skeptical reader follow this methodology transparently?
2. *The Kahneman test:* What biases have I failed to name?
3. *The Banerjee test:* What am I claiming causally? Where am I mistaking correlation for explanation?
4. *The econometrician's test:* What is the noise floor of each signal? At what Z-score does "outlier" represent real deviation rather than fluctuation?
5. *The journalist's test:* What prevents this dashboard from becoming a confirmation engine for stories I already want to tell?
6. *The author's test:* If a reader of my book interrogated this methodology, could I defend every choice?
