CREATE TABLE IF NOT EXISTS transactions (
    transaction_id  TEXT PRIMARY KEY,
    price           INTEGER NOT NULL,
    date            TEXT NOT NULL,
    postcode        TEXT,
    property_type   TEXT,
    new_build       INTEGER DEFAULT 0,
    duration        TEXT,
    paon            TEXT,
    saon            TEXT,
    street          TEXT,
    locality        TEXT,
    town            TEXT,
    district        TEXT,
    county          TEXT,
    ppd_category    TEXT,
    record_status   TEXT,
    address_key     TEXT
);


CREATE TABLE price_drops (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    address_key              TEXT,
    current_transaction_id   TEXT,
    previous_transaction_id  TEXT,
    paon                     TEXT,
    saon                     TEXT,
    street                   TEXT,
    postcode                 TEXT,
    town                     TEXT,
    property_type            TEXT,
    previous_price           INTEGER,
    previous_date            TEXT,
    current_price            INTEGER,
    sold_date                TEXT,
    drop_amount              INTEGER,
    drop_percent             REAL,
    detected_at              TEXT
)

CREATE TABLE IF NOT EXISTS sync_log (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    ran_at                  TEXT,
    transactions_added      INTEGER,
    transactions_updated    INTEGER,
    transactions_deleted    INTEGER,
    drops_found             INTEGER,
    status                  TEXT,
    error_message           TEXT
);

CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,
    value TEXT
);