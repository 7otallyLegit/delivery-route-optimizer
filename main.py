"""
main.py — Unified CLI for the Last-Mile Delivery Route Optimizer.

Commands:
    python main.py init                          # set up database tables
    python main.py init --seed                   # set up + insert 15 NJ demo orders
    python main.py init --reset --seed           # wipe and reseed

    python main.py add --address "..." --lat X --lon Y
    python main.py add --address "..." --geocode
    python main.py orders                        # list all orders

    python main.py optimize                      # run TSP on all pending orders
    python main.py optimize --start-id 3        # start route at order #3
    python main.py routes                        # list all saved routes

    python main.py map                           # render latest route as HTML map
    python main.py map --route-id 2             # render a specific route
    python main.py map --open                    # render + open in browser

    python main.py run                           # optimize + render map in one shot
    python main.py run --open                    # optimize + render + open browser

    python main.py deliver --stop 3              # mark stop #3 of the latest route as delivered
    python main.py deliver --stop 3 --route-id 2 # mark stop #3 of route #2 as delivered
"""

import argparse
import sys


# ---------------------------------------------------------------------------
# Sub-command handlers (thin wrappers — real logic lives in each module)
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> None:
    from db_setup import get_connection, create_tables, drop_tables, seed_orders
    with get_connection() as conn:
        if args.reset:
            drop_tables(conn)
        create_tables(conn)
        if args.seed:
            seed_orders(conn)


def cmd_add(args: argparse.Namespace) -> None:
    from add_order import get_connection, geocode_address, insert_order
    with get_connection() as conn:
        if args.geocode:
            print(f"[add] Geocoding '{args.address}' ...")
            lat, lon = geocode_address(args.address)
            print(f"[add] Found: ({lat:.5f}, {lon:.5f})")
        elif args.lat is not None and args.lon is not None:
            lat, lon = args.lat, args.lon
        else:
            sys.exit("[add] Provide --lat and --lon, or use --geocode.")
        order_id = insert_order(conn, args.address, lat, lon)
        print(f"[add] Order #{order_id} added: '{args.address}' ({lat}, {lon})")


def cmd_orders(args: argparse.Namespace) -> None:
    from add_order import get_connection, list_orders
    with get_connection() as conn:
        list_orders(conn)


def cmd_optimize(args: argparse.Namespace) -> None:
    from optimize_route import (
        get_connection, fetch_pending_orders,
        nearest_neighbor_tsp, naive_distance, save_route, print_route_summary,
    )
    with get_connection() as conn:
        orders = fetch_pending_orders(conn)
        if not orders:
            sys.exit("[optimize] No pending orders found.")
        print(f"[optimize] {len(orders)} pending order(s) — running Nearest Neighbor TSP ...")
        ordered_stops, optimized_km = nearest_neighbor_tsp(orders, start_id=args.start_id)
        unoptimized_km = naive_distance(orders)
        route_id = save_route(conn, ordered_stops, optimized_km, unoptimized_km)
        print_route_summary(route_id, ordered_stops, optimized_km, unoptimized_km)
        print(f"[optimize] Route #{route_id} saved.")
        return route_id


def cmd_deliver(args: argparse.Namespace) -> None:
    from optimize_route import get_connection, haversine_km
    with get_connection() as conn:
        route_id = args.route_id or conn.execute(
            "SELECT MAX(route_id) FROM routes"
        ).fetchone()[0]

        if route_id is None:
            sys.exit("[deliver] No routes found. Run 'optimize' first.")

        stop = conn.execute(
            """
            SELECT rs.stop_id, rs.order_id, rs.stop_sequence, o.address, o.status
              FROM route_stops rs
              JOIN orders o ON o.order_id = rs.order_id
             WHERE rs.route_id = ? AND rs.stop_sequence = ?
            """,
            (route_id, args.stop),
        ).fetchone()

        if stop is None:
            sys.exit(f"[deliver] Stop #{args.stop} not found in Route #{route_id}.")
        if stop["status"] == "delivered":
            print(f"[deliver] Stop #{args.stop} ({stop['address']}) is already delivered.")
            return

        conn.execute(
            "UPDATE orders SET status = 'delivered' WHERE order_id = ?",
            (stop["order_id"],),
        )
        conn.commit()
        print(f"[deliver] Stop #{args.stop} marked as delivered: {stop['address']}")

        # Recalculate and print the remaining route
        remaining = conn.execute(
            """
            SELECT rs.stop_sequence, o.order_id, o.address, o.lat, o.lon, o.status
              FROM route_stops rs
              JOIN orders o ON o.order_id = rs.order_id
             WHERE rs.route_id = ? AND o.status != 'delivered'
             ORDER BY rs.stop_sequence
            """,
            (route_id,),
        ).fetchall()

        if not remaining:
            print("[deliver] All stops delivered! Route complete.")
            return

        remaining = [dict(r) for r in remaining]
        remaining_km = sum(
            haversine_km(remaining[i], remaining[i + 1])
            for i in range(len(remaining) - 1)
        )

        print(f"\n  Remaining stops ({len(remaining)}) — {remaining_km:.2f} km left:")
        print("  " + "-" * 50)
        for r in remaining:
            print(f"    Stop {r['stop_sequence']:>2}: [Order #{r['order_id']}] {r['address']}")
        print()


def cmd_routes(args: argparse.Namespace) -> None:
    from optimize_route import get_connection, list_routes
    with get_connection() as conn:
        list_routes(conn)


def cmd_map(args: argparse.Namespace, route_id: int | None = None) -> None:
    import webbrowser
    from visualize_route import (
        get_connection, fetch_latest_route_id,
        fetch_route, fetch_stops, build_map, MAPS_DIR,
    )
    with get_connection() as conn:
        rid = route_id or args.route_id or fetch_latest_route_id(conn)
        if rid is None:
            sys.exit("[map] No routes found. Run 'optimize' first.")
        route = fetch_route(conn, rid)
        if route is None:
            sys.exit(f"[map] Route #{rid} not found.")
        stops = fetch_stops(conn, rid)

    print(f"[map] Building map for Route #{rid} ({len(stops)} stops, {route['optimized_distance']:.2f} km) ...")
    fmap = build_map(dict(route), stops)
    MAPS_DIR.mkdir(exist_ok=True)
    out_path = MAPS_DIR / f"route_{rid}.html"
    fmap.save(str(out_path))
    print(f"[map] Saved -> {out_path}")

    open_flag = getattr(args, "open", False)
    if open_flag:
        webbrowser.open(out_path.resolve().as_uri())


def cmd_run(args: argparse.Namespace) -> None:
    """Optimize pending orders then immediately render the map."""
    from optimize_route import (
        get_connection, fetch_pending_orders,
        nearest_neighbor_tsp, naive_distance, save_route, print_route_summary,
    )
    with get_connection() as conn:
        orders = fetch_pending_orders(conn)
        if not orders:
            sys.exit("[run] No pending orders found.")
        print(f"[run] {len(orders)} pending order(s) — running Nearest Neighbor TSP ...")
        ordered_stops, optimized_km = nearest_neighbor_tsp(orders, start_id=None)
        unoptimized_km = naive_distance(orders)
        route_id = save_route(conn, ordered_stops, optimized_km, unoptimized_km)
        print_route_summary(route_id, ordered_stops, optimized_km, unoptimized_km)

    cmd_map(args, route_id=route_id)


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Last-Mile Delivery Route Optimizer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples:
  python main.py init --seed
  python main.py add --address "50 Park Pl, Newark, NJ" --geocode
  python main.py run --open
        """,
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    sub.required = True

    # init
    p_init = sub.add_parser("init", help="Initialize (or reset) the database")
    p_init.add_argument("--seed",  action="store_true", help="Insert 15 NJ demo orders")
    p_init.add_argument("--reset", action="store_true", help="Drop all tables first")

    # add
    p_add = sub.add_parser("add", help="Add a delivery order")
    p_add.add_argument("--address",  required=True, help="Delivery address")
    p_add.add_argument("--lat",      type=float,    help="Latitude")
    p_add.add_argument("--lon",      type=float,    help="Longitude")
    p_add.add_argument("--geocode",  action="store_true", help="Auto-resolve lat/lon from address")

    # orders
    sub.add_parser("orders", help="List all orders")

    # optimize
    p_opt = sub.add_parser("optimize", help="Run TSP on pending orders and save route")
    p_opt.add_argument("--start-id", type=int, help="Order ID to use as the starting depot")

    # routes
    sub.add_parser("routes", help="List all saved routes")

    # map
    p_map = sub.add_parser("map", help="Render a route as an interactive HTML map")
    p_map.add_argument("--route-id", type=int, help="Route ID (default: latest)")
    p_map.add_argument("--open",     action="store_true", help="Open map in browser")

    # run  (optimize + map in one shot)
    p_run = sub.add_parser("run", help="Optimize pending orders then render the map")
    p_run.add_argument("--open", action="store_true", help="Open map in browser after rendering")

    # deliver
    p_del = sub.add_parser("deliver", help="Mark a stop as delivered and show remaining route")
    p_del.add_argument("--stop",     type=int, required=True, help="Stop sequence number to mark delivered")
    p_del.add_argument("--route-id", type=int, help="Route ID (default: latest)")

    return parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

HANDLERS = {
    "init":     cmd_init,
    "add":      cmd_add,
    "orders":   cmd_orders,
    "optimize": cmd_optimize,
    "routes":   cmd_routes,
    "map":      cmd_map,
    "run":      cmd_run,
    "deliver":  cmd_deliver,
}

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    HANDLERS[args.command](args)


if __name__ == "__main__":
    main()
