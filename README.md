# Atestar

A free, public site that answers "where is fuel cheapest for me right now?" in mainland Portugal, using DGEG's open price data.

Prices are collected every hour by GitHub Actions, and the site is set up to run on Render.

| Folder | What it holds |
|---|---|
| `pipeline/` | Collects DGEG prices and builds the history |
| `backend/` | FastAPI: reads the database, plans routes, serves the site |
| `frontend/` | The site: plain HTML, CSS and JavaScript, no build step |
| `.github/workflows/` | The hourly collection and the tests |

## Run the site

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
.venv/bin/python -m uvicorn backend.app:app --port 8010 --no-access-log
```

Open http://localhost:8010. Without a key in `.env`, everything works except the route screen. API documentation: `/api/docs`.

## Tests

The two suites run separately:

```bash
.venv/bin/python -m pytest pipeline/tests
.venv/bin/python -m pytest backend/tests
```

The four real test trips use 8 openrouteservice calls, so they only run on request:

```bash
ATESTAR_LIVE=1 .venv/bin/python -m pytest backend/tests/test_live_trips.py
```

## Data pipeline (`pipeline/`)

| File | Job |
|---|---|
| `publish.py` | Hourly: packs the database for storage and for the site |
| `collector.py` | Hourly: fetches all fuels from DGEG, updates stations, logs price changes |
| `daily.py` | Hourly, for the last 3 days: builds daily averages per station, brand and region |
| `weekly.py` | Hourly: weekly averages for the trends screen, from the daily tables |
| `dgeg_average.py` | Daily: copies DGEG's own national average, since 2015 |
| `enrich.py` | Hourly, a few stations at a time: opening hours, services, payment methods |
| `taxes.py` | Hourly: new ISP portarias from the Diário da República, and the ECB's euro-dollar rate |
| `common.py`, `schema.sql` | Shared helpers and the database schema (created automatically) |

It needs Python 3.9+ and nothing else, except `taxes.py`, which reads PDFs with `requirements-taxes.txt` (installed by the job only when a new portaria appears).

Data goes to `atestar.db` in this folder; every script takes `--db` to change that.

### Starting a new database

`samples/full_20261215T1340Z/` holds the first full snapshot. DGEG keeps no history, so load it before the first live run:

```bash
python3 pipeline/collector.py --from-file samples/full_20261215T1340Z --seen-at 2026-12-15T13:40:35Z
python3 pipeline/collector.py
python3 pipeline/daily.py --date "$(date +%F)"   # today so far
```

If a database already exists, copy it to the new machine instead.

### How it runs online

`.github/workflows/collect.yml` runs every hour on GitHub:

1. takes the database from the `data` branch;
2. runs `collector.py`, `daily.py --days 3 --today`, `weekly.py`, `dgeg_average.py` and `enrich.py --limit 150`;
3. puts it back with `publish.py`, which refuses if the price log got shorter.

- **An outside timer starts the job.** GitHub's own schedule proved unreliable, so a free cron service calls the workflow every hour (setup below).
- **GitHub may start late or skip an hour.** DGEG's own times keep most changes accurate. The collector skips a run if the previous one started under 50 minutes ago.
- **Storage:** the full price log is kept for ever. The daily tables grow about 3.5 MB a day, so only the last 14 days are kept online. Weekly averages are kept for ever, daily regional averages for 100 days. Rebuild any period from the log with `daily.py --start A --end B`.
- **Backups:** one copy a week, in the `backups` release.
- **To work on the live data:** `git fetch origin data && git show origin/data:atestar.db.gz | gunzip > atestar.db`
- **Do not run the collector locally for the history.** GitHub's copy is the real one.

### The hourly timer

Any cron service that can send a POST request works, e.g. cron-job.org:

1. On GitHub, create a fine-grained token limited to this repository, with **Actions: Read and write** and nothing else.
2. Create an hourly job, at minute 7:
   - URL: `https://api.github.com/repos/carlossilva1995pt-lang/atestar/actions/workflows/collect.yml/dispatches`
   - Method `POST`, body `{"ref":"main"}`
   - Headers: `Accept: application/vnd.github+json`, `Content-Type: application/json`, `Authorization: Bearer <token>`
3. A test run should answer 204, and a run appears under Actions.

The token expires: renew it before the date GitHub shows. It can only start workflows, and never goes in the repository.

### Checking for gaps

```sql
SELECT run_id, started_at, status, rows_fetched, changes_logged, discontinued, message
FROM collector_runs ORDER BY run_id DESC LIMIT 24;
```

`partial` means at least one fuel was incomplete; `message` says which.

### Weekly outlook (the site shows the direction only)

`articles.py` reads news articles for the fuel price outlook. It obeys robots.txt, skips sites that
block AI services and subscriber-only pages, and waits 1 second between requests. Article text is
never published: the accuracy test keeps a local copy in `.articles/`, which git ignores.

`evaluation/articles.json` holds the hand-made labels. To check them against the articles:
`.venv/bin/python pipeline/evaluation/check.py`

`extract.py` sends one article to an OpenAI model, which returns the forecasts as JSON, and then
checks every figure by rule. It needs `OPENAI_API_KEY` in `.env`. Run the accuracy test whenever
the prompt or model changes. It is paid (about $0.05 for all articles), but repeats are free:
`.venv/bin/python pipeline/evaluation/run.py --details`

`outlook.py` is the weekly job, run every hour by `collect.yml`:

- Thursday 12:00 to Sunday: `discover.py` searches the feeds in `sources.json`, `extract.py` reads new
  articles and `consensus.py` compares the publishers. At most 60 articles are read per week.
- Friday 18:00: it opens a GitHub issue with the evidence (`review.py`). Only the repository owner's
  comments count: `approve`, `reject`, or a figure such as `diesel +2.0`.
- Monday and Tuesday: it measures the real change from our own price log and closes the issue.

What the site shows: only whether prices should go up, down or stay the same next Monday
(`consensus.trend`, table `weekly_trend`), in a strip under the header on every screen
(`frontend/js/outlook.js`, `/api/outlook`). Each publisher's newest view counts once. A direction
is shown when more than half of the publishers with a view give it and none says the opposite; one
publisher is enough. Otherwise the strip says the news does not agree, and before Thursday that
there is no news yet. A `reject` comment on the week's issue hides it. The figures
(`weekly_outlook`) stay in the issue for review and are not published.

On 66 past fuel-weeks of labelled articles the direction was right 62 times; the 4 misses were all
real changes under 1.2 cents.

To try it without saving anything (paid, less than $0.01):
`.venv/bin/python pipeline/outlook.py --dry-run --at 2026-12-12T13:00`

## Portal decisions

- **No live DGEG calls.** The API keeps the current prices in memory and reloads them after each collector run.
- **Suspect prices:** over 25% from the national median (fuels sold at 30+ stations). Shown unaltered with a warning, left out of averages, answers and routes. The regional averages (daily and weekly) leave them out too; `daily_station_price` keeps them.
- **Near me:** the answer skips stations known to be closed; the list does not.
- **Detours:** never over 10 minutes (`MAX_DETOUR_MIN`); the slider only lowers it. Stops are ranked by net saving minus detour time at 10 €/hour (adjustable), and every stop within the limit is returned, best first; the page lists them by stretch of the trip. The saving shown is always the money alone.
- **Every station is measured:** all stations near the route (709 for Lisboa to Porto), not a shortlist, which used to leave only those near the two cities. Up to 55 stations take one square matrix call. Above that, two thin ones (origin to all, all to destination) do it.
- **Routes** (`planner.py`): one directions call and one or two matrix calls, cached for 3 hours. Check the daily matrix quota at account.heigit.org: long trips now use two. A service area counts as "on the route" (no detour) when DGEG's `Sentido` matches our direction of travel, or when the measured detour is at most 2 min and 1.5 km. Service areas on the other carriageway are left out when `Sentido` says so.
- **Routing provider:** everything goes through `RoutingProvider` in `routing.py`. To use OSRM later, write one class with `route` and `matrix`.
- **Privacy:** access logs are off, because query strings contain locations.
- **Limits per visitor:** 20 route searches, 20 address searches and 60 suggestions a minute.

## The site on Render

`render.yaml` describes the server: one small always-on instance in Frankfurt that deploys from `main` once the tests pass. The site downloads `current.db.gz` from the `data` branch and checks for a new one every 5 minutes, so new prices need no deploy. `history.db.gz` is only downloaded when someone opens a trend.

- The only setting to type in is `ORS_API_KEY`. Render asks for it when the Blueprint is created.
- Nothing is stored on the server: its files are lost at each restart.
- Render checks `/api/live` and restarts the server when it stops answering. `/api/health` is different: it fails when no prices have arrived for 3 hours. Point a free uptime monitor at that one.
- Visitor limits use the `cf-connecting-ip` header. Render does not document it; checked on the live site on 16 December 2026: made-up `x-forwarded-for` and `true-client-ip` values are ignored, and requests with a made-up `cf-connecting-ip` are refused.
- Caches and visitor limits live in memory. With more than one instance they become looser.
- The map uses OpenStreetMap's own tiles, meant for light use. To switch, change `frontend/js/parts.js` and the `CSP` in `backend/app.py`.

The site also still runs on Vercel (`vercel.json`), whose free plan is only for personal, non-commercial sites.

## The permanent copy on Supabase

After each collection, `pipeline/mirror.py` copies what is new to PostgreSQL, in a private schema called `atestar`. The site does not read it yet.

- **All or nothing.** If anything goes wrong, the copy stays as it was, the run's page shows a warning and the next hour catches up. Prices on the site are not affected.
- **Checked.** Row counts are compared every hour and every value once a night. A price log shorter than the copy is refused.
- **Left out:** the daily tables. They grow by about 27,000 rows a day and `daily.py` can rebuild them.
- **Settings:** the GitHub secrets `SUPABASE_DB_URL` (the "Session pooler" address exactly as Supabase shows it, placeholder included) and `SUPABASE_DB_PASSWORD`. `supabase-ca.crt` is Supabase's public certificate, valid until April 2031.

Its tests need an empty PostgreSQL in `TEST_POSTGRES_URL`; without one they are skipped. GitHub always runs them.

## Addresses

- **Suggestions while typing** come from our own list, `backend/addresses.db.gz`: about 286,000 streets, places, postcodes and landmarks of mainland Portugal from OpenStreetMap. Photon, the free service used before, stopped answering the hosted site. The list has no house numbers; with one, the street is suggested, and pressing Enter looks the full address up.
- **To refresh the list**, once or twice a year: download `portugal-latest.osm.pbf` from [Geofabrik](https://download.geofabrik.de/europe/portugal.html), `pip install osmium shapely` and run `python pipeline/build_addresses.py portugal-latest.osm.pbf` (about 8 minutes). The data is © OpenStreetMap contributors under the ODbL, which requires the credit shown on the site.
- **Submitted text** goes to Nominatim when no suggestion was used. Its policy forbids using it while typing.

## The price screen (O preço)

`#/preco` splits today's national average price of gasolina 95 and gasóleo into the product with transport and margins, ISP, the carbon tax and VAT, and lets visitors try "what if" changes. `backend/breakdown.py` does the sums; `/api/price-breakdown?fuel=` serves them.

- **The ISP is read automatically.** Every hour `pipeline/taxes.py` reads the Diário da República's Série I feed (`files.diariodarepublica.pt/rss/serie1.xml`, one small request). A portaria that fixes the ISP for petrol and diesel on the mainland is downloaded and read: the rates, road-service share, discount, «Redução do ISP+IVA» and start date. They go into the `isp_rates` table, which reaches the site with the hourly prices.
- **Checks before use:** every figure must be found exactly once and be within sensible limits; the text must be the portaria the feed names; the start date must follow the last one and be close to publication; no fuel may move more than 10 cents a litre at once. Otherwise the portaria is not used and a GitHub issue explains why. If rate plus discount changes (it has stayed at 497,52 € for petrol and 361,60 € for diesel), the rates are used and an issue asks for a look.
- **The feed only lists the latest day.** If the job misses a whole day, that portaria is not found again. After 7 days without a new rate the screen says it may be out of date; add the portaria by hand to `isp` in `backend/taxes.json`, which is also the fallback for the rates before automation.
- **The euro-dollar rate** (ECB) is taken once a working day, after 16:00 in Lisbon. It only feeds the oil slider's estimate.
- **Each January:** add the year's carbon rate to `backend/taxes.json` (the AT publishes it by 30 November). Until then the screen uses last year's with a warning. Check the VAT too.
- Everything that is not tax is worked out as what is left. No public source splits it per litre each day; ENSE's daily reference price covers part of it.
- Changes are shown in cents per litre and euros per 50-litre tank. Percentages appear only for each part's share of the price.

## How the data works

- **`price_changes` is the source of truth.** A row is added only when a price changes. A `NULL` price means the station stopped selling that fuel.
- **`current_prices`** is what the portal reads for "now". `dgeg_updated_at` is the time to show to users: it also moves when a station re-confirms the same price. `valid_from` is when the price last changed.
- **Times are UTC; days are Europe/Lisbon days**, including the 23-hour and 25-hour ones.
- **Daily price** = average weighted by how long each price was in force. In `daily_brand_region`, mean, median, min and max are all taken over the stations' daily prices.
- **Weekly average** (`trend_weekly`) = mean of the week's daily averages, Monday to Sunday in Lisbon. `low` and `high` are posted prices. A week is not rebuilt once some of its days have been trimmed; run `daily.py` for those days first.
- **Discontinued fuels** are only marked when the fetch is complete, i.e. it contains as many stations as DGEG reports in `Quantidade`. If 20 or more stations, and over 20% of a fuel's total, vanish at once, nothing is marked and the run is logged as `partial`. If that turns out to be genuine, the old prices need clearing by hand.
- **Days before the first run are not built.** For those we only know prices that survived until the first run, which would bias the averages.

### Example queries

```sql
-- Cheapest plain diesel in Almada now
SELECT s.name, s.brand, c.price, c.dgeg_updated_at
FROM current_prices c JOIN stations s USING (station_id)
WHERE c.fuel = 2101 AND s.municipality = 'Almada'
ORDER BY c.price LIMIT 10;

-- Brands in a district on one day, most expensive first
SELECT brand, avg_price, n_stations FROM daily_brand_region
WHERE date = '2026-12-15' AND level = 'district' AND region = 'Setúbal'
  AND fuel = 2101 AND brand <> 'ALL'
ORDER BY avg_price DESC;
```

## About the DGEG feed (checked 2026-12-15)

The API is undocumented. Field names live in one place: `FIELDS` in `collector.py`.

- Main fuels: 2101 gasóleo simples, 2105 gasóleo especial, 3201 gasolina simples 95, 3205 gasolina especial 95, 3400 gasolina 98, 3405 gasolina especial 98, 1120 GPL Auto. The rest are in the `fuels` table.
- Prices look like `1,699 €`; times like `2026-12-14 15:40`, with no time zone.
- **To verify in summer time:** we assume those times are Lisbon local time. In winter Lisbon equals UTC, so this could not be confirmed. After 28 March 2027, compare a fresh update with the clock.
- 207 stations sell "gasóleo especial" but not "simples".
- A few prices are obvious typos at the source. They are stored unaltered; the portal should flag them.
- Motorway stations have the type `Auto-estrada`, but a few are mislabelled (e.g. BP A1 Mealhada).

- **DGEG does publish national history:** `PMD?idsTiposComb=2101&dataIni=2015-04-01&dataFim=...&qtdPorPagina=...&pagina=1&orderDesc=1` returns one row per day since 2015 (average with and without discounts, min, max). It is national only and weighted by litres sold, so it does not equal our averages. `dgeg_average.py` copies it, and the trends screen shows the average before discounts as a separate choice.
- `ListarTopPostos?idsTiposComb=2101&qtdPorPagina=5` returns the cheapest stations, handy for spot checks.

Price source: DGEG (precoscombustiveis.dgeg.gov.pt). Always show "Fonte: DGEG" and DGEG's update time, and never alter prices.
