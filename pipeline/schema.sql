CREATE TABLE stations (
    id TEXT PRIMARY KEY,
    code TEXT,
    name TEXT NOT NULL,
    lat REAL,
    lon REAL,
    interchange INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE station_aliases (
    alias_norm TEXT PRIMARY KEY,
    station_id TEXT NOT NULL REFERENCES stations (id)
);
CREATE TABLE lines (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    timetable_effective TEXT
);
CREATE TABLE line_stations (
    line_id TEXT NOT NULL REFERENCES lines (id),
    branch TEXT NOT NULL,
    seq INTEGER NOT NULL,
    station_id TEXT NOT NULL REFERENCES stations (id),
    PRIMARY KEY (line_id, branch, seq)
);
CREATE TABLE line_paths (
    line_id TEXT NOT NULL REFERENCES lines (id),
    branch TEXT NOT NULL,
    seq INTEGER NOT NULL,
    station_id TEXT NOT NULL REFERENCES stations (id),
    PRIMARY KEY (line_id, branch, seq)
);
CREATE TABLE line_aliases (
    alias_norm TEXT PRIMARY KEY,
    line_id TEXT NOT NULL REFERENCES lines (id)
);
CREATE TABLE trains (
    id INTEGER PRIMARY KEY,
    number TEXT NOT NULL,
    code TEXT,
    line_id TEXT NOT NULL REFERENCES lines (id),
    direction TEXT NOT NULL,
    direction_changes_at TEXT,
    ac INTEGER NOT NULL,
    non_ac_at_weekends INTEGER NOT NULL,
    cars INTEGER NOT NULL,
    days TEXT NOT NULL,
    ladies_special INTEGER NOT NULL,
    origin_id TEXT NOT NULL REFERENCES stations (id),
    dest_id TEXT NOT NULL REFERENCES stations (id)
);
CREATE TABLE stop_times (
    train_id INTEGER NOT NULL REFERENCES trains (id),
    seq INTEGER NOT NULL,
    station_id TEXT NOT NULL REFERENCES stations (id),
    arr_min INTEGER,
    dep_min INTEGER,
    platform TEXT,
    PRIMARY KEY (train_id, seq)
);
CREATE INDEX idx_stop_times_station_dep ON stop_times (station_id, dep_min);
CREATE TABLE disruptions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('mega_block', 'cancellation', 'notice')),
    line_id TEXT REFERENCES lines (id),
    from_id TEXT REFERENCES stations (id),
    to_id TEXT REFERENCES stations (id),
    direction TEXT,
    track TEXT,
    train_numbers TEXT,
    starts_at TEXT,
    ends_at TEXT,
    summary TEXT NOT NULL,
    effect TEXT,
    source_url TEXT
);
CREATE TABLE holidays (
    date TEXT PRIMARY KEY,
    name TEXT
);
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
