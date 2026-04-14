#!/usr/bin/env python3
"""
import_csv.py — Convert Land Registry CSV to SQL and import into D1 via wrangler.

Usage (inside Docker container):
    python3 /app/import_csv.py

What it does:
    1. Streams pp-complete.csv, filters rows where county = GREATER MANCHESTER
    2. Writes batches of INSERT statements to a temp SQL file
    3. Runs: npx wrangler d1 execute manchester-price-drop --remote --file=<batch.sql>
    4. Repeats until all rows are imported

CSV columns (no header row):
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
import os
import sys
import time
import subprocess
import tempfile

CSV_PATH = "/app/data/pp-complete.csv"
DB_NAME  = "manchester-price-drop"

# Number of INSERT rows per wrangler call.
# Wrangler has a ~10MB file size limit per execute — 500 rows is safe.
ROWS_PER_BATCH = 500

PROP_TYPE_MAP = {
    "D": "detached",
    "S": "semi-detached",
    "T": "terraced",
    "F": "flat-maisonette",
    "O": "other",
}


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


def run_wrangler(sql_file: str) -> bool:
    """Run wrangler d1 execute against the given SQL file. Returns True on success."""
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
    """Write rows to a temp SQL file and execute via wrangler."""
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
            # A = addition (standard insert)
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


def main():
    print(f"Starting import from {CSV_PATH}")
    print(f"D1 database: {DB_NAME} (remote)")
    print(f"Filtering by county: GREATER MANCHESTER")
    print(f"Batch size: {ROWS_PER_BATCH} rows per wrangler call")
    print()

    total_read    = 0
    total_skipped = 0
    total_added   = 0
    total_errors  = 0
    batch: list[dict] = []
    start_time = time.time()

    with open(CSV_PATH, encoding="utf-8", errors="replace") as f:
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

            # ── Parse fields ───────────────────────────────────────────────
            transaction_id = cols[0].strip().strip("{}")

            try:
                price = int(cols[1].strip())
            except ValueError:
                total_skipped += 1
                continue

            date           = cols[2].strip()
            postcode       = cols[3].strip().upper()
            prop_type_raw  = cols[4].strip().upper()
            old_new        = cols[5].strip().upper()
            paon           = cols[7].strip()
            saon           = cols[8].strip()
            street         = cols[9].strip()
            town           = cols[11].strip().upper()
            ppd_category   = cols[14].strip().upper() or "A"
            record_status  = cols[15].strip().upper() or "A"

            property_type = PROP_TYPE_MAP.get(prop_type_raw, "other")
            new_build     = 1 if old_new == "Y" else 0
            address_key   = compute_address_key(paon, saon, street, postcode)

            batch.append({
                "transaction_id": transaction_id,
                "price":          price,
                "date":           date,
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
                    total_added += len(batch)
                else:
                    total_errors += len(batch)
                batch = []

            if total_read % 10000 == 0:
                elapsed = time.time() - start_time
                rate    = total_read / elapsed if elapsed > 0 else 0
                print(
                    f"  Read {total_read:,} | "
                    f"Imported {total_added:,} | "
                    f"Skipped {total_skipped:,} | "
                    f"Errors {total_errors:,} | "
                    f"{rate:.0f} rows/s"
                )

    # ── Flush remaining rows ───────────────────────────────────────────────
    if batch:
        ok = flush_batch(batch)
        if ok:
            total_added += len(batch)
        else:
            total_errors += len(batch)

    elapsed = time.time() - start_time
    print()
    print("=" * 50)
    print("Import complete!")
    print(f"  Total CSV rows read  : {total_read:,}")
    print(f"  Skipped (non-GM)     : {total_skipped:,}")
    print(f"  Imported into D1     : {total_added:,}")
    print(f"  Errors               : {total_errors:,}")
    print(f"  Time elapsed         : {elapsed / 60:.1f} minutes")
    print("=" * 50)
    print()
    if total_errors == 0:
        print("All rows imported cleanly.")
        print("Next step: run compute_drops.py to populate the price_drops table.")
    else:
        print(f"WARNING: {total_errors:,} rows failed to import.")
        print("Check wrangler output above for details.")


if __name__ == "__main__":
    main()