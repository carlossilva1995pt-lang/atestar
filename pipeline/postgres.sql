-- The permanent copy on Supabase (PostgreSQL), written by mirror.py.
-- Same tables and columns as schema.sql, with real date types. What each column
-- means is explained there.
--
-- They live in their own schema, not in "public", so Supabase's Data API does not
-- show them to browsers. The daily tables are left out: they grow by about 27,000 rows
-- a day and daily.py can rebuild them from price_changes.

CREATE SCHEMA IF NOT EXISTS atestar;

CREATE TABLE IF NOT EXISTS atestar.fuels (
    fuel integer PRIMARY KEY,
    name text NOT NULL,
    unit text
);

CREATE TABLE IF NOT EXISTS atestar.stations (
    station_id      integer PRIMARY KEY,
    name            text,
    brand           text,
    station_type    text,
    address         text,
    locality        text,
    postal_code     text,
    municipality    text,
    district        text,
    latitude        double precision,
    longitude       double precision,
    first_seen      timestamptz NOT NULL,
    last_seen       timestamptz NOT NULL,
    access          text,
    direction       text,
    hours_weekday   text,
    hours_saturday  text,
    hours_sunday    text,
    hours_holiday   text,
    services        text,
    payment_methods text,
    details_updated_at timestamptz
);

CREATE TABLE IF NOT EXISTS atestar.station_brands (
    station_id integer NOT NULL REFERENCES atestar.stations,
    brand      text NOT NULL,
    valid_from timestamptz NOT NULL,
    PRIMARY KEY (station_id, valid_from)
);

CREATE TABLE IF NOT EXISTS atestar.price_changes (
    station_id integer NOT NULL REFERENCES atestar.stations,
    fuel       integer NOT NULL REFERENCES atestar.fuels,
    price      double precision,
    valid_from timestamptz NOT NULL,
    seen_at    timestamptz NOT NULL,
    PRIMARY KEY (station_id, fuel, valid_from)
);
CREATE INDEX IF NOT EXISTS price_changes_seen ON atestar.price_changes (seen_at);

CREATE TABLE IF NOT EXISTS atestar.price_state (
    station_id      integer NOT NULL REFERENCES atestar.stations,
    fuel            integer NOT NULL REFERENCES atestar.fuels,
    price           double precision,
    valid_from      timestamptz NOT NULL,
    dgeg_updated_at timestamptz,
    seen_at         timestamptz NOT NULL,
    PRIMARY KEY (station_id, fuel)
);

CREATE TABLE IF NOT EXISTS atestar.trend_series (
    series_id integer PRIMARY KEY,
    level     text NOT NULL,
    region    text NOT NULL,
    brand     text NOT NULL,
    fuel      integer NOT NULL,
    UNIQUE (level, region, brand, fuel)
);

CREATE TABLE IF NOT EXISTS atestar.trend_weekly (
    series_id  integer NOT NULL REFERENCES atestar.trend_series,
    week       date NOT NULL,
    avg_price  double precision NOT NULL,
    low        double precision NOT NULL,
    high       double precision NOT NULL,
    n_stations integer NOT NULL,
    n_days     integer NOT NULL,
    PRIMARY KEY (series_id, week)
);
CREATE INDEX IF NOT EXISTS trend_weekly_week ON atestar.trend_weekly (week);

CREATE TABLE IF NOT EXISTS atestar.dgeg_average (
    fuel       integer NOT NULL,
    date       date NOT NULL,
    avg_price  double precision NOT NULL,
    avg_paid   double precision,
    low        double precision,
    high       double precision,
    n_stations integer,
    PRIMARY KEY (fuel, date)
);

CREATE TABLE IF NOT EXISTS atestar.collector_runs (
    run_id         integer PRIMARY KEY,
    started_at     timestamptz NOT NULL,
    finished_at    timestamptz,
    seen_at        timestamptz NOT NULL,
    source         text NOT NULL,
    rows_fetched   integer NOT NULL,
    rows_dropped   integer NOT NULL,
    stations_seen  integer NOT NULL,
    first_prices   integer NOT NULL,
    changes_logged integer NOT NULL,
    discontinued   integer NOT NULL,
    status         text NOT NULL,
    message        text
);

CREATE TABLE IF NOT EXISTS atestar.news_items (
    url          text PRIMARY KEY,
    publisher    text NOT NULL,
    title        text NOT NULL,
    published_at timestamptz NOT NULL,
    week         date NOT NULL,
    status       text NOT NULL,
    tries        integer NOT NULL,
    note         text,
    model        text,
    facts        text
);

CREATE TABLE IF NOT EXISTS atestar.weekly_outlook (
    week       date NOT NULL,
    fuel       integer NOT NULL,
    cents      double precision NOT NULL,
    tax        text NOT NULL,
    status     text NOT NULL,
    sources    text NOT NULL,
    updated_at timestamptz NOT NULL,
    PRIMARY KEY (week, fuel)
);

CREATE TABLE IF NOT EXISTS atestar.weekly_actuals (
    week        date NOT NULL,
    fuel        integer NOT NULL,
    cents       double precision NOT NULL,
    before      double precision NOT NULL,
    after       double precision NOT NULL,
    n_stations  integer NOT NULL,
    status      text NOT NULL,
    computed_at timestamptz NOT NULL,
    PRIMARY KEY (week, fuel)
);

CREATE TABLE IF NOT EXISTS atestar.outlook_weeks (
    week         date PRIMARY KEY,
    searched_at  timestamptz,
    issue        integer,
    body         text,
    last_comment bigint NOT NULL,
    rejected     integer NOT NULL,
    closed       integer NOT NULL,
    problems     text
);

CREATE TABLE IF NOT EXISTS atestar.isp_rates (
    starts            date PRIMARY KEY,
    name              text NOT NULL,
    url               text NOT NULL,
    gasolina          double precision NOT NULL,
    gasoleo           double precision NOT NULL,
    road_gasolina     double precision NOT NULL,
    road_gasoleo      double precision NOT NULL,
    discount_gasolina double precision NOT NULL,
    discount_gasoleo  double precision NOT NULL,
    relief_gasolina   double precision,
    relief_gasoleo    double precision,
    found_at          timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS atestar.exchange_rates (
    date date PRIMARY KEY,
    usd  double precision NOT NULL
);
