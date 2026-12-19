-- Atestar database. Every timestamp is UTC text: YYYY-MM-DDTHH:MM:SSZ.
-- "fuel" is always DGEG's fuel id; names and units are in the fuels table.

CREATE TABLE IF NOT EXISTS fuels (
    fuel INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    unit TEXT
);

-- One row per station ever seen. Never deleted.
CREATE TABLE IF NOT EXISTS stations (
    station_id     INTEGER PRIMARY KEY,
    name           TEXT,
    brand          TEXT,              -- current brand; history in station_brands
    station_type   TEXT,
    address        TEXT,
    locality       TEXT,
    postal_code    TEXT,
    municipality   TEXT,
    district       TEXT,
    latitude       REAL,
    longitude      REAL,
    first_seen     TEXT NOT NULL,
    last_seen      TEXT NOT NULL,
    -- Filled by enrich.py
    access         TEXT,
    direction      TEXT,              -- direction of travel, motorway stations
    hours_weekday  TEXT,
    hours_saturday TEXT,
    hours_sunday   TEXT,
    hours_holiday  TEXT,
    services       TEXT,              -- JSON list of names
    payment_methods TEXT,             -- JSON list of names
    details_updated_at TEXT
);

CREATE TABLE IF NOT EXISTS station_brands (
    station_id INTEGER NOT NULL REFERENCES stations(station_id),
    brand      TEXT NOT NULL,
    valid_from TEXT NOT NULL,
    PRIMARY KEY (station_id, valid_from)
);

-- Source of truth. Append-only. price IS NULL = the station stopped selling the fuel.
CREATE TABLE IF NOT EXISTS price_changes (
    station_id INTEGER NOT NULL REFERENCES stations(station_id),
    fuel       INTEGER NOT NULL REFERENCES fuels(fuel),
    price      REAL,
    valid_from TEXT NOT NULL,
    seen_at    TEXT NOT NULL,
    PRIMARY KEY (station_id, fuel, valid_from)
);
CREATE INDEX IF NOT EXISTS idx_price_changes_time ON price_changes (valid_from);

-- Latest state per station x fuel, kept by the collector. It also holds DGEG's
-- latest update time, which moves even when a station re-confirms the same price
-- (price_changes does not record that, and the portal must show it).
CREATE TABLE IF NOT EXISTS price_state (
    station_id      INTEGER NOT NULL REFERENCES stations(station_id),
    fuel            INTEGER NOT NULL REFERENCES fuels(fuel),
    price           REAL,
    valid_from      TEXT NOT NULL,
    dgeg_updated_at TEXT,
    seen_at         TEXT NOT NULL,
    PRIMARY KEY (station_id, fuel)
);
CREATE INDEX IF NOT EXISTS idx_price_state_fuel ON price_state (fuel, price);

-- What the portal reads for "now".
CREATE VIEW IF NOT EXISTS current_prices AS
    SELECT station_id, fuel, price, valid_from, dgeg_updated_at, seen_at
    FROM price_state WHERE price IS NOT NULL;

CREATE TABLE IF NOT EXISTS daily_station_price (
    date          TEXT NOT NULL,      -- Europe/Lisbon calendar day
    station_id    INTEGER NOT NULL,
    fuel          INTEGER NOT NULL,
    avg_price     REAL NOT NULL,      -- time-weighted: "the daily price"
    closing_price REAL,               -- NULL if the fuel was discontinued that day
    day_min       REAL NOT NULL,
    day_max       REAL NOT NULL,
    n_changes     INTEGER NOT NULL,
    brand         TEXT,
    municipality  TEXT,
    district      TEXT,
    PRIMARY KEY (date, station_id, fuel)
);
CREATE INDEX IF NOT EXISTS idx_daily_station ON daily_station_price (station_id, fuel, date);

CREATE TABLE IF NOT EXISTS daily_brand_region (
    date         TEXT NOT NULL,
    level        TEXT NOT NULL CHECK (level IN ('municipality', 'district', 'national')),
    region       TEXT NOT NULL,       -- 'Portugal' at national level
    brand        TEXT NOT NULL,       -- or 'ALL'
    fuel         INTEGER NOT NULL,
    avg_price    REAL NOT NULL,
    median_price REAL NOT NULL,
    min_price    REAL NOT NULL,
    max_price    REAL NOT NULL,
    n_stations   INTEGER NOT NULL,
    PRIMARY KEY (date, level, region, brand, fuel)
);

-- What the trends screen reads. A series is one region x brand x fuel; "ALL" is
-- every brand. Kept small on purpose: the site downloads these tables.
CREATE TABLE IF NOT EXISTS trend_series (
    series_id INTEGER PRIMARY KEY,
    level     TEXT NOT NULL CHECK (level IN ('municipality', 'district', 'national')),
    region    TEXT NOT NULL,
    brand     TEXT NOT NULL,
    fuel      INTEGER NOT NULL,
    UNIQUE (level, region, brand, fuel)
);

-- Copied from daily_brand_region; only the last 100 days are kept online.
CREATE TABLE IF NOT EXISTS trend_daily (
    series_id  INTEGER NOT NULL REFERENCES trend_series(series_id),
    date       TEXT NOT NULL,         -- Europe/Lisbon calendar day
    avg_price  REAL NOT NULL,
    low        REAL NOT NULL,         -- lowest and highest posted price
    high       REAL NOT NULL,
    n_stations INTEGER NOT NULL,
    PRIMARY KEY (series_id, date)
) WITHOUT ROWID;

-- Never trimmed.
CREATE TABLE IF NOT EXISTS trend_weekly (
    series_id  INTEGER NOT NULL REFERENCES trend_series(series_id),
    week       TEXT NOT NULL,         -- its Monday, Europe/Lisbon
    avg_price  REAL NOT NULL,         -- mean of the week's daily averages
    low        REAL NOT NULL,
    high       REAL NOT NULL,
    n_stations INTEGER NOT NULL,      -- different stations seen in the week
    n_days     INTEGER NOT NULL,      -- 7 when the week is complete
    PRIMARY KEY (series_id, week)
) WITHOUT ROWID;

-- DGEG's own national average: weighted by litres sold, so never mixed with ours.
CREATE TABLE IF NOT EXISTS dgeg_average (
    fuel       INTEGER NOT NULL,
    date       TEXT NOT NULL,
    avg_price  REAL NOT NULL,         -- before discounts (PrecoMedioSDesc)
    avg_paid   REAL,                  -- after discounts (PrecoMedio)
    low        REAL,
    high       REAL,
    n_stations INTEGER,
    PRIMARY KEY (fuel, date)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS collector_runs (
    run_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    seen_at       TEXT NOT NULL,      -- time the prices were observed
    source        TEXT NOT NULL,      -- 'live' or the snapshot path
    rows_fetched  INTEGER NOT NULL DEFAULT 0,
    rows_dropped  INTEGER NOT NULL DEFAULT 0,
    stations_seen INTEGER NOT NULL DEFAULT 0,
    first_prices  INTEGER NOT NULL DEFAULT 0,  -- first price for a station x fuel
    changes_logged INTEGER NOT NULL DEFAULT 0, -- real changes, incl. fuels that returned
    discontinued  INTEGER NOT NULL DEFAULT 0,
    status        TEXT NOT NULL CHECK (status IN ('ok', 'partial', 'error')),
    message       TEXT
);

-- Weekly outlook (outlook.py). Only facts, headlines and links; never article text.
CREATE TABLE IF NOT EXISTS news_items (
    url          TEXT PRIMARY KEY,
    publisher    TEXT NOT NULL,
    title        TEXT NOT NULL,
    published_at TEXT NOT NULL,
    week         TEXT NOT NULL,       -- the Monday being forecast when it was found
    status       TEXT NOT NULL CHECK (status IN ('new', 'read', 'failed', 'skipped')),
    tries        INTEGER NOT NULL DEFAULT 0,
    note         TEXT,
    model        TEXT,
    facts        TEXT                 -- JSON from extract.validate()
);
CREATE INDEX IF NOT EXISTS idx_news_week ON news_items (week);

CREATE TABLE IF NOT EXISTS weekly_outlook (
    week       TEXT NOT NULL,         -- the Monday it applies from
    fuel       INTEGER NOT NULL,
    cents      REAL NOT NULL,         -- signed, cents per litre
    tax        TEXT NOT NULL CHECK (tax IN ('before', 'after')),  -- the ISP adjustment
    status     TEXT NOT NULL CHECK (status IN ('auto', 'approved', 'manual')),
    sources    TEXT NOT NULL,         -- JSON: publisher, title, url, origin, cents
    updated_at TEXT NOT NULL,
    PRIMARY KEY (week, fuel)
);

CREATE TABLE IF NOT EXISTS weekly_actuals (
    week        TEXT NOT NULL,
    fuel        INTEGER NOT NULL,
    cents       REAL NOT NULL,
    before      REAL NOT NULL,        -- average price on Friday evening
    after       REAL NOT NULL,
    n_stations  INTEGER NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('provisional', 'confirmed')),
    computed_at TEXT NOT NULL,
    PRIMARY KEY (week, fuel)
);

CREATE TABLE IF NOT EXISTS outlook_weeks (
    week         TEXT PRIMARY KEY,
    searched_at  TEXT,
    issue        INTEGER,             -- GitHub issue where Carlos reviews the week
    body         TEXT,                -- what the issue says now, to edit it only on change
    last_comment INTEGER NOT NULL DEFAULT 0,
    rejected     INTEGER NOT NULL DEFAULT 0,
    closed       INTEGER NOT NULL DEFAULT 0,
    problems     TEXT                 -- JSON list, from the last search
);

-- Fuel tax rates read from the Diário da República by taxes.py, for the Preço screen.
CREATE TABLE IF NOT EXISTS isp_rates (
    starts            TEXT PRIMARY KEY,   -- first day in force (Lisbon)
    name              TEXT NOT NULL,      -- 'Portaria n.º 579-A/2026/1, de 18 de dezembro'
    url               TEXT NOT NULL,
    gasolina          REAL NOT NULL,      -- euros per 1000 litres, discount already taken off
    gasoleo           REAL NOT NULL,
    road_gasolina     REAL NOT NULL,      -- part of the rate for the road network
    road_gasoleo      REAL NOT NULL,
    discount_gasolina REAL NOT NULL,      -- 0 when there is none
    discount_gasoleo  REAL NOT NULL,
    relief_gasolina   REAL,               -- «Redução do ISP+IVA», euros per litre
    relief_gasoleo    REAL,
    found_at          TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS isp_rejected (
    name   TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    issue  INTEGER
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS exchange_rates (
    date TEXT PRIMARY KEY,
    usd  REAL NOT NULL                    -- dollars for one euro (ECB reference rate)
) WITHOUT ROWID;

-- What the site shows: only whether prices should go up, down or stay, from the news.
CREATE TABLE IF NOT EXISTS weekly_trend (
    week       TEXT NOT NULL,         -- the Monday it applies from
    fuel       INTEGER NOT NULL,
    direction  TEXT NOT NULL CHECK (direction IN ('up', 'down', 'same', 'mixed')),
    sources    TEXT NOT NULL,         -- JSON: publisher, title, url
    updated_at TEXT NOT NULL,
    PRIMARY KEY (week, fuel)
);
