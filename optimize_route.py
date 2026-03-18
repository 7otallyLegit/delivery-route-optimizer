"""
optimize_route.py — Run the Nearest Neighbor TSP algorithm on all pending
orders, save the result to the database, and print a route summary.

Usage:
    python optimize_route.py                  # start depot = order with lowest ID
    python optimize_route.py --start-id 3     # start depot = order #3
    python optimize_route.py --list-routes    # show all saved routes
"""

import argparse
import sqlite3
from pathlib import Path
from geopy.distance import geodesic

DB_PATH = Path(__file__).parent / "data" / "deliveries.db"


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def fetch_pending_orders(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT order_id, address, lat, lon FROM orders WHERE status = 'pending' ORDER BY order_id"
    ).fetchall()
    return [dict(r) for r in rows]


def save_route(conn: sqlite3.Connection, ordered_stops: list[dict],
               optimized_km: float, unoptimized_km: float) -> int:
    """Insert into routes + route_stops, mark orders as assigned. Returns route_id."""
    cur = conn.execute(
        "INSERT INTO routes (optimized_distance, unoptimized_distance) VALUES (?, ?)",
        (round(optimized_km, 3), round(unoptimized_km, 3)),
    )
    route_id = cur.lastrowid

    for seq, stop in enumerate(ordered_stops, start=1):
        conn.execute(
            "INSERT INTO route_stops (route_id, order_id, stop_sequence) VALUES (?, ?, ?)",
            (route_id, stop["order_id"], seq),
        )
        conn.execute(
            "UPDATE orders SET status = 'assigned' WHERE order_id = ?",
            (stop["order_id"],),
        )

    conn.commit()
    return route_id


def list_routes(conn: sqlite3.Connection) -> None:
    routes = conn.execute(
        "SELECT route_id, created_at, optimized_distance, unoptimized_distance FROM routes ORDER BY route_id"
    ).fetchall()

    if not routes:
        print("No routes saved yet.")
        return

    for r in routes:
        stops = conn.execute(
            """
            SELECT rs.stop_sequence, o.address
              FROM route_stops rs
              JOIN orders o ON o.order_id = rs.order_id
             WHERE rs.route_id = ?
             ORDER BY rs.stop_sequence
            """,
            (r["route_id"],),
        ).fetchall()

        opt   = r["optimized_distance"]
        unopt = r["unoptimized_distance"]
        saved = ((unopt - opt) / unopt * 100) if unopt > 0 else 0
        print(f"\nRoute #{r['route_id']}  |  {r['created_at']}")
        print(f"  Optimized: {opt:.2f} km  |  Unoptimized: {unopt:.2f} km  |  Saved: {saved:.1f}%")
        print("-" * 60)
        for s in stops:
            print(f"  Stop {s['stop_sequence']:>2}: {s['address']}")


# ---------------------------------------------------------------------------
# Nearest Neighbor TSP
# ---------------------------------------------------------------------------

def haversine_km(a: dict, b: dict) -> float:
    """Return geodesic distance in kilometres between two order dicts."""
    return geodesic((a["lat"], a["lon"]), (b["lat"], b["lon"])).kilometers


def naive_distance(orders: list[dict]) -> float:
    """Total distance through orders in their original (order_id) sequence."""
    total = 0.0
    for i in range(len(orders) - 1):
        total += haversine_km(orders[i], orders[i + 1])
    return total


def nearest_neighbor_tsp(orders: list[dict], start_id: int | None = None) -> tuple[list[dict], float]:
    """
    Greedy Nearest Neighbor heuristic.
    Returns (ordered list of stops, total distance in km).
    """
    if not orders:
        return [], 0.0

    unvisited = {o["order_id"]: o for o in orders}

    # Pick starting node
    if start_id and start_id in unvisited:
        current = unvisited.pop(start_id)
    else:
        first_id = min(unvisited)
        current = unvisited.pop(first_id)

    route = [current]
    total_km = 0.0

    while unvisited:
        nearest_id = min(
            unvisited,
            key=lambda oid: haversine_km(current, unvisited[oid])
        )
        nearest = unvisited.pop(nearest_id)
        total_km += haversine_km(current, nearest)
        route.append(nearest)
        current = nearest

    return route, total_km


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def print_route_summary(route_id: int, ordered_stops: list[dict],
                        optimized_km: float, unoptimized_km: float) -> None:
    improvement = ((unoptimized_km - optimized_km) / unoptimized_km * 100) if unoptimized_km > 0 else 0
    print(f"\n{'='*60}")
    print(f"  Route #{route_id} — {len(ordered_stops)} stops")
    print(f"  Optimized route  : {optimized_km:.2f} km")
    print(f"  Unoptimized route: {unoptimized_km:.2f} km")
    print(f"  Improvement      : {improvement:.1f}%")
    print(f"{'='*60}")
    for i, stop in enumerate(ordered_stops, start=1):
        print(f"  {i:>2}. [Order #{stop['order_id']}] {stop['address']}")
    print(f"{'='*60}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Optimize delivery route using Nearest Neighbor TSP.")
    parser.add_argument("--start-id",    type=int, help="order_id to use as the starting depot")
    parser.add_argument("--list-routes", action="store_true", help="Print all previously saved routes")
    args = parser.parse_args()

    if not DB_PATH.exists():
        raise SystemExit("[optimize] Database not found. Run db_setup.py first.")

    with get_connection() as conn:
        if args.list_routes:
            list_routes(conn)
            return

        orders = fetch_pending_orders(conn)

        if not orders:
            print("[optimize] No pending orders found. Add orders or check order statuses.")
            return

        print(f"[optimize] Found {len(orders)} pending order(s). Running Nearest Neighbor TSP ...")

        ordered_stops, optimized_km = nearest_neighbor_tsp(orders, start_id=args.start_id)
        unoptimized_km = naive_distance(orders)
        route_id = save_route(conn, ordered_stops, optimized_km, unoptimized_km)

        print_route_summary(route_id, ordered_stops, optimized_km, unoptimized_km)
        print(f"[optimize] Route #{route_id} saved to database.")


if __name__ == "__main__":
    main()
