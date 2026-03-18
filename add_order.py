"""
add_order.py — Add a new delivery order to the database.

Usage (with known coordinates):
    python add_order.py --address "50 Main St, Trenton, NJ" --lat 40.2171 --lon -74.7429

Usage (auto-geocode from address string):
    python add_order.py --address "50 Main St, Trenton, NJ" --geocode

List all current orders:
    python add_order.py --list
"""

import argparse
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "deliveries.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def geocode_address(address: str) -> tuple[float, float]:
    """Return (lat, lon) for a given address string using Nominatim."""
    from geopy.geocoders import Nominatim
    from geopy.exc import GeocoderTimedOut

    geolocator = Nominatim(user_agent="delivery-route-optimizer")
    try:
        location = geolocator.geocode(address, timeout=10)
    except GeocoderTimedOut:
        raise SystemExit("[add_order] Geocoder timed out. Try again or supply --lat/--lon manually.")

    if location is None:
        raise SystemExit(f"[add_order] Could not geocode address: '{address}'\n"
                         "Try being more specific or use --lat/--lon directly.")

    return location.latitude, location.longitude


def insert_order(conn: sqlite3.Connection, address: str, lat: float, lon: float) -> int:
    cur = conn.execute(
        "INSERT INTO orders (address, lat, lon) VALUES (?, ?, ?)",
        (address, lat, lon),
    )
    conn.commit()
    return cur.lastrowid


def list_orders(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT order_id, address, lat, lon, status FROM orders ORDER BY order_id"
    ).fetchall()

    if not rows:
        print("No orders in the database.")
        return

    header = f"{'ID':>4}  {'Status':<10}  {'Lat':>9}  {'Lon':>10}  Address"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(f"{r['order_id']:>4}  {r['status']:<10}  {r['lat']:>9.4f}  {r['lon']:>10.4f}  {r['address']}")
    print(f"\nTotal: {len(rows)} order(s)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Add or list delivery orders.")
    parser.add_argument("--address",  type=str, help="Delivery address")
    parser.add_argument("--lat",      type=float, help="Latitude  (skip if using --geocode)")
    parser.add_argument("--lon",      type=float, help="Longitude (skip if using --geocode)")
    parser.add_argument("--geocode",  action="store_true",
                        help="Auto-lookup lat/lon from the address string via Nominatim")
    parser.add_argument("--list",     action="store_true", help="Print all current orders")
    args = parser.parse_args()

    if not DB_PATH.exists():
        raise SystemExit("[add_order] Database not found. Run db_setup.py first.")

    with get_connection() as conn:
        if args.list:
            list_orders(conn)
            return

        if not args.address:
            parser.error("--address is required when not using --list.")

        if args.geocode:
            print(f"[add_order] Geocoding '{args.address}' ...")
            lat, lon = geocode_address(args.address)
            print(f"[add_order] Found: ({lat:.5f}, {lon:.5f})")
        elif args.lat is not None and args.lon is not None:
            lat, lon = args.lat, args.lon
        else:
            parser.error("Provide --lat and --lon, or use --geocode.")

        order_id = insert_order(conn, args.address, lat, lon)
        print(f"[add_order] Order #{order_id} added: '{args.address}' ({lat}, {lon})")


if __name__ == "__main__":
    main()
