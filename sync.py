#!/usr/bin/env python3
"""
sync.py — Monthly sync script for Manchester Price Drop.

Run inside Docker container on the 22nd of each month via GitHub Actions:
    python3 /app/sync.py

What it does:
    1. Downloads the latest pp-complete.csv from Land Registry
    2. Filters to GREATER MANCHESTER rows only
    3. Filters to rows dated in the current month (skips already-imported history)
    4. Upserts into D1 via wrangler (handles A/C/D record_status)
    5. Runs price drop detection query
    6. Writes to sync_log

CSV columns (no header, 16 cols):
    0  transaction_id
    1  price
    2  date
    3  postcode
    4  property_type  (D/S/T/F/O)
    5  old_new        (Y=new build, N=not)
    6  duration
    7  paon
    8  saon
    9  street
    10 locality
    11 town
    12 district
    13 county
    14 ppd_category   (A=standard sale, B=repossession/buy-to-let)
    15 record_status  (A=add, C=change, D=delete)
"""

import csv
import io
import os
import sys
import time
import subprocess
import tempfile
from datetime import datetime, date

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

CSV_URL  = "https://price-paid-data.publicdata.landregistry.gov.uk/pp-complete.csv"
DB_NAME  = "manchester-price-drop"

ROWS_PER_BATCH = 500

PROP_TYPE_MAP = {
    "D": "detached",
    "S": "semi-detached",
    "T": "terraced",
    "F": "flat-maisonette",
    "O": "other",
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def compute_address_key(paon, saon, street, postcode):
    return (
        (paon     or "").strip().upper()
        + "|" + (saon     or "").strip().upper()
        + "|" + (street   or "").strip().upper()
        + "|" + (postcode or "").strip().upper()
    )


def escape(val):
    """Escape a string value for SQLite — single quotes doubled."""
    if val is None or val == "":
        return "NULL"
    return "'" + str(val).replace("'", "''") + "'"


def current_month_prefix() -> str:
    """Return YYYY-MM for the current month, used to filter new rows."""
    return date.today().strftime("%Y-%m")


def run_wrangler(sql_file: str) -> bool:
    """Run wrangler d1 execute against a SQL file. Returns True on success."""
    cmd = [
        "npx", "wrangler", "d1", "execute", DB_NAME,
        "--remote",
        f"--file={sql_file}",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("  ERROR: wrangler failed:")
        print(f"  stdout: {result.stdout[-500:]}")
        print(f"  stderr: {result.stderr[-500:]}")
        return False
    return True


def flush_batch(rows: list[dict]) -> bool:
    """Write a batch of rows to a temp SQL file and execute via wrangler."""
    lines = []
    for r in rows:
        if r["record_status"] == "D":
            lines.append(
                f"DELETE FROM transactions "
                f"WHERE transaction_id = {escape(r['transaction_id'])};"
            )
        elif r["record_status"] == "C":
            lines.append(
                f"UPDATE transactions SET "
                f"price={r['price']}, "
                f"date={escape(r['date'])}, "
                f"paon={escape(r['paon'])}, "
                f"saon={escape(r['saon'])}, "
                f"street={escape(r['street'])}, "
                f"postcode={escape(r['postcode'])}, "
                f"town={escape(r['town'])}, "
                f"property_type={escape(r['property_type'])}, "
                f"new_build={r['new_build']}, "
                f"ppd_category={escape(r['ppd_category'])}, "
                f"record_status={escape(r['record_status'])}, "
                f"address_key={escape(r['address_key'])} "
                f"WHERE transaction_id = {escape(r['transaction_id'])};"
            )
        else:
            lines.append(
                f"INSERT OR IGNORE INTO transactions "
                f"(transaction_id, price, date, paon, saon, street, postcode, "
                f"town, property_type, new_build, ppd_category, record_status, "
                f"address_key) VALUES ("
                f"{escape(r['transaction_id'])}, "
                f"{r['price']}, "
                f"{escape(r['date'])}, "
                f"{escape(r['paon'])}, "
                f"{escape(r['saon'])}, "
                f"{escape(r['street'])}, "
                f"{escape(r['postcode'])}, "
                f"{escape(r['town'])}, "
                f"{escape(r['property_type'])}, "
                f"{r['new_build']}, "
                f"{escape(r['ppd_category'])}, "
                f"{escape(r['record_status'])}, "
                f"{escape(r['address_key'])});"
            )

    sql = "\n".join(lines)
    with tempfile.NamedTemporaryFile(mode="w", suffix=".sql", delete=False) as f:
        f.write(sql)
        tmp_path = f.name

    try:
        return run_wrangler(tmp_path)
    finally:
        os.unlink(tmp_path)


def run_compute_drops() -> bool:
    """Run the price drop detection query via wrangler."""
    sql = """DELETE FROM price_drops;

INSERT INTO price_drops (
    address_key, current_transaction_id, previous_transaction_id,
    paon, saon, street, postcode, town, property_type,
    previous_price, previous_date,
    current_price, sold_date, drop_amount, drop_percent, detected_at
)
WITH ranked AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY address_key
            ORDER BY date DESC
        ) AS rn
    FROM transactions
    WHERE new_build = 0
    AND property_type NOT IN ('other', 'lrcommon:other')
    AND ppd_category = 'A'
),
current_sale  AS (SELECT * FROM ranked WHERE rn = 1),
previous_sale AS (SELECT * FROM ranked WHERE rn = 2)

SELECT
    c.address_key,
    c.transaction_id                          AS current_transaction_id,
    p.transaction_id                          AS previous_transaction_id,
    c.paon, c.saon, c.street, c.postcode, c.town, c.property_type,
    p.price                                   AS previous_price,
    p.date                                    AS previous_date,
    c.price                                   AS current_price,
    c.date                                    AS sold_date,
    (p.price - c.price)                       AS drop_amount,
    ((p.price - c.price) * 100.0 / p.price)  AS drop_percent,
    datetime('now')                           AS detected_at
FROM current_sale c
JOIN previous_sale p ON c.address_key = p.address_key
WHERE c.price < p.price
AND c.price > 10000
AND p.price > 10000
AND ((p.price - c.price) * 100.0 / p.price) BETWEEN 2.0 AND 25.0
AND c.date >= '2015-01-01'
AND p.date >= '2000-01-01';"""

    with tempfile.NamedTemporaryFile(mode="w", suffix=".sql", delete=False) as f:
        f.write(sql)
        tmp_path = f.name

    try:
        return run_wrangler(tmp_path)
    finally:
        os.unlink(tmp_path)


def write_sync_log(added: int, updated: int, deleted: int, drops_found: int, status: str, error: str = ""):
    """Write a row to sync_log via wrangler."""
    sql = (
        f"INSERT INTO sync_log "
        f"(ran_at, transactions_added, transactions_updated, transactions_deleted, "
        f"drops_found, status, error_message) VALUES ("
        f"datetime('now'), {added}, {updated}, {deleted}, {drops_found}, "
        f"{escape(status)}, {escape(error)});"
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".sql", delete=False) as f:
        f.write(sql)
        tmp_path = f.name
    try:
        run_wrangler(tmp_path)
    finally:
        os.unlink(tmp_path)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    month_prefix = current_month_prefix()

    print(f"Manchester Price Drop — Monthly Sync")
    print(f"Month:    {month_prefix}")
    print(f"Database: {DB_NAME} (remote)")
    print(f"Source:   {CSV_URL}")
    print()

    # -- Step 1: Download CSV ------------------------------------------------
    print("Downloading pp-complete.csv from Land Registry...")
    print("(This is a 5GB file — will take several minutes)")

    download_start = time.time()

    # Stream download to a temp file to avoid loading 5GB into memory
    import urllib.request
    tmp_csv = "/tmp/pp-complete.csv"
    urllib.request.urlretrieve(CSV_URL, tmp_csv)

    download_elapsed = time.time() - download_start
    print(f"Download complete in {download_elapsed/60:.1f} minutes.")
    print()

    # -- Step 2: Parse and filter --------------------------------------------
    print(f"Streaming CSV, filtering to GREATER MANCHESTER + month {month_prefix}...")

    total_read    = 0
    total_skipped = 0
    total_added   = 0
    total_updated = 0
    total_deleted = 0
    total_errors  = 0
    batch: list[dict] = []
    parse_start = time.time()

    with open(tmp_csv, encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)

        for cols in reader:
            total_read += 1

            if len(cols) < 16:
                total_skipped += 1
                continue

            county = cols[13].strip().upper()
            if county != "GREATER MANCHESTER":
                total_skipped += 1
                continue

            # Only process rows from the current month
            row_date = cols[2].strip()  # e.g. "2026-03-15 00:00"
            if not row_date.startswith(month_prefix):
                total_skipped += 1
                continue

            transaction_id = cols[0].strip().strip("{}")
            try:
                price = int(cols[1].strip())
            except ValueError:
                total_skipped += 1
                continue

            date_val      = cols[2].strip()
            postcode      = cols[3].strip().upper()
            prop_type_raw = cols[4].strip().upper()
            old_new       = cols[5].strip().upper()
            paon          = cols[7].strip()
            saon          = cols[8].strip()
            street        = cols[9].strip()
            town          = cols[11].strip().upper()
            ppd_category  = cols[14].strip().upper() or "A"
            record_status = cols[15].strip().upper() or "A"

            property_type = PROP_TYPE_MAP.get(prop_type_raw, "other")
            new_build     = 1 if old_new == "Y" else 0
            address_key   = compute_address_key(paon, saon, street, postcode)

            batch.append({
                "transaction_id": transaction_id,
                "price":          price,
                "date":           date_val,
                "paon":           paon,
                "saon":           saon,
                "street":         street,
                "postcode":       postcode,
                "town":           town,
                "property_type":  property_type,
                "new_build":      new_build,
                "ppd_category":   ppd_category,
                "record_status":  record_status,
                "address_key":    address_key,
            })

            if len(batch) >= ROWS_PER_BATCH:
                ok = flush_batch(batch)
                if ok:
                    for r in batch:
                        if r["record_status"] == "D":
                            total_deleted += 1
                        elif r["record_status"] == "C":
                            total_updated += 1
                        else:
                            total_added += 1
                else:
                    total_errors += len(batch)
                batch = []

            if total_read % 100000 == 0:
                elapsed = time.time() - parse_start
                rate = total_read / elapsed if elapsed > 0 else 0
                print(
                    f"  Read {total_read:,} | "
                    f"New rows: {total_added + total_updated + total_deleted:,} | "
                    f"Skipped: {total_skipped:,} | "
                    f"{rate:.0f} rows/s"
                )

    # Flush remainder
    if batch:
        ok = flush_batch(batch)
        if ok:
            for r in batch:
                if r["record_status"] == "D":
                    total_deleted += 1
                elif r["record_status"] == "C":
                    total_updated += 1
                else:
                    total_added += 1
        else:
            total_errors += len(batch)

    # Clean up temp CSV
    os.unlink(tmp_csv)

    parse_elapsed = time.time() - parse_start
    print()
    print(f"CSV processed in {parse_elapsed/60:.1f} minutes.")
    print(f"  Inserted : {total_added:,}")
    print(f"  Updated  : {total_updated:,}")
    print(f"  Deleted  : {total_deleted:,}")
    print(f"  Errors   : {total_errors:,}")
    print()

    # -- Step 3: Compute price drops -----------------------------------------
    print("Computing price drops...")
    drops_ok = run_compute_drops()
    if not drops_ok:
        print("ERROR: compute_drops failed.")
        write_sync_log(total_added, total_updated, total_deleted, 0, "error", "compute_drops failed")
        sys.exit(1)
    print("Price drops computed.")
    print()

    # -- Step 4: Write sync log ----------------------------------------------
    write_sync_log(total_added, total_updated, total_deleted, 0, "success")

    total_elapsed = time.time() - download_start
    print("=" * 50)
    print("Sync complete!")
    print(f"  Total time : {total_elapsed/60:.1f} minutes")
    print(f"  Inserted   : {total_added:,}")
    print(f"  Updated    : {total_updated:,}")
    print(f"  Deleted    : {total_deleted:,}")
    print(f"  Errors     : {total_errors:,}")
    print("=" * 50)


if __name__ == "__main__":
    main()
