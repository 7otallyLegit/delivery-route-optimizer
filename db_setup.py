"""
db_setup.py — Initialize the SQLite database schema for the
Last-Mile Delivery Route Optimizer.

Usage:
    python db_setup.py            # create tables only
    python db_setup.py --seed     # create tables + insert 15 NJ seed orders
    python db_setup.py --reset    # drop & recreate all tables (then optionally --seed)
"""

import sqlite3
import argparse
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "deliveries.db"

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS orders (
    order_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    address    TEXT    NOT NULL,
    lat        REAL    NOT NULL,
    lon        REAL    NOT NULL,
    status     TEXT    NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'assigned', 'delivered'))
);

CREATE TABLE IF NOT EXISTS routes (
    route_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at           TEXT    NOT NULL DEFAULT (datetime('now')),
    optimized_distance   REAL    NOT NULL DEFAULT 0.0,  -- kilometres (TSP result)
    unoptimized_distance REAL    NOT NULL DEFAULT 0.0   -- kilometres (original order)
);

CREATE TABLE IF NOT EXISTS route_stops (
    stop_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    route_id      INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
    order_id      INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE,
    stop_sequence INTEGER NOT NULL
);
"""

DROP_SQL = """
DROP TABLE IF EXISTS route_stops;
DROP TABLE IF EXISTS routes;
DROP TABLE IF EXISTS orders;
"""

# ---------------------------------------------------------------------------
# Seed data — 15 real-ish addresses spread across New Jersey
# ---------------------------------------------------------------------------

SEED_ORDERS = [
    ("123 Broad St, Newark, NJ 07102",          40.7357,  -74.1724),
    ("456 Washington St, Hoboken, NJ 07030",    40.7440,  -74.0324),
    ("789 Communipaw Ave, Jersey City, NJ 07304", 40.7178, -74.0431),
    ("321 Kearny Ave, Kearny, NJ 07032",        40.7682,  -74.1454),
    ("654 Main St, Hackensack, NJ 07601",       40.8859,  -74.0435),
    ("987 Bloomfield Ave, Montclair, NJ 07042", 40.8259,  -74.2090),
    ("111 Westfield Ave, Elizabeth, NJ 07208",  40.6640,  -74.2107),
    ("222 Morris Ave, Springfield, NJ 07081",   40.7026,  -74.3193),
    ("333 South Ave, Plainfield, NJ 07060",     40.6337,  -74.4074),
    ("444 Easton Ave, New Brunswick, NJ 08901", 40.4774,  -74.4432),
    ("555 Route 9, Freehold, NJ 07728",         40.2615,  -74.2732),
    ("666 Ocean Ave, Asbury Park, NJ 07712",    40.2204,  -74.0121),
    ("777 Cookman Ave, Asbury Park, NJ 07712",  40.2209,  -74.0126),
    ("888 Lacey Rd, Forked River, NJ 08731",    39.8579,  -74.1799),
    ("999 Atlantic Ave, Atlantic City, NJ 08401", 39.3643, -74.4229),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def migrate(conn: sqlite3.Connection) -> None:
    """Add new columns to existing databases without a full reset."""
    existing = {row[1] for row in conn.execute("PRAGMA table_info(routes)")}
    if "optimized_distance" not in existing:
        conn.execute("ALTER TABLE routes ADD COLUMN optimized_distance REAL NOT NULL DEFAULT 0.0")
        print("[db_setup] Migrated: added 'optimized_distance' column to routes.")
    if "unoptimized_distance" not in existing:
        conn.execute("ALTER TABLE routes ADD COLUMN unoptimized_distance REAL NOT NULL DEFAULT 0.0")
        print("[db_setup] Migrated: added 'unoptimized_distance' column to routes.")
    conn.commit()


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def create_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    print(f"[db_setup] Tables created (or already exist) in {DB_PATH}")


def drop_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(DROP_SQL)
    conn.commit()
    print("[db_setup] All tables dropped.")


def seed_orders(conn: sqlite3.Connection) -> None:
    existing = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    if existing > 0:
        print(f"[db_setup] Seed skipped — {existing} orders already exist.")
        return

    conn.executemany(
        "INSERT INTO orders (address, lat, lon) VALUES (?, ?, ?)",
        SEED_ORDERS,
    )
    conn.commit()
    print(f"[db_setup] Seeded {len(SEED_ORDERS)} orders into the database.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize the delivery database.")
    parser.add_argument("--seed",  action="store_true", help="Insert 15 NJ seed orders")
    parser.add_argument("--reset", action="store_true", help="Drop all tables before creating them")
    args = parser.parse_args()

    with get_connection() as conn:
        if args.reset:
            drop_tables(conn)

        create_tables(conn)
        migrate(conn)

        if args.seed:
            seed_orders(conn)


if __name__ == "__main__":
    main()
