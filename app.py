"""
app.py — Flask web server for the Last-Mile Delivery Route Optimizer.

Run:
    python app.py
Then open http://127.0.0.1:5000 in your browser.
"""

from flask import Flask, render_template, redirect, url_for, request, send_from_directory
from pathlib import Path

from db_setup import get_connection, migrate
from optimize_route import (
    fetch_pending_orders, nearest_neighbor_tsp,
    naive_distance, save_route, haversine_km,
)
from visualize_route import (
    fetch_latest_route_id, fetch_route, fetch_stops, build_map, MAPS_DIR,
)
from add_order import insert_order

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _render_map(route_id: int) -> None:
    """Re-generate the Folium HTML file for a given route."""
    with get_connection() as conn:
        route = dict(fetch_route(conn, route_id))
        stops = fetch_stops(conn, route_id)
    if len(stops) < 2:
        return  # nothing useful to draw
    MAPS_DIR.mkdir(exist_ok=True)
    fmap = build_map(route, stops)
    fmap.save(str(MAPS_DIR / f"route_{route_id}.html"))


def _dashboard_context() -> dict:
    """Build all template variables for the dashboard in one place."""
    with get_connection() as conn:
        orders = [dict(o) for o in conn.execute(
            "SELECT order_id, address, lat, lon, status FROM orders ORDER BY order_id"
        ).fetchall()]

        route_id = fetch_latest_route_id(conn)
        route    = None
        stops    = []
        improvement = None

        if route_id:
            route = dict(fetch_route(conn, route_id))
            stops = fetch_stops(conn, route_id)
            opt   = route["optimized_distance"]
            unopt = route["unoptimized_distance"]
            improvement = round((unopt - opt) / unopt * 100, 1) if unopt > 0 else 0

    pending_count   = sum(1 for o in orders if o["status"] == "pending")
    delivered_count = sum(1 for o in orders if o["status"] == "delivered")
    map_url = f"/maps/route_{route_id}.html" if route_id else None

    return dict(
        orders=orders,
        route=route,
        stops=stops,
        improvement=improvement,
        map_url=map_url,
        pending_count=pending_count,
        delivered_count=delivered_count,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def dashboard():
    migrate(get_connection())
    return render_template("dashboard.html", **_dashboard_context())


@app.route("/optimize", methods=["POST"])
def optimize():
    with get_connection() as conn:
        # Include assigned orders too — web optimize always rebuilds the full route
        orders = [dict(r) for r in conn.execute(
            "SELECT order_id, address, lat, lon FROM orders "
            "WHERE status IN ('pending', 'assigned') ORDER BY order_id"
        ).fetchall()]

        if len(orders) < 2:
            return redirect(url_for("dashboard"))

        # Reset all to pending so save_route can re-assign them cleanly
        conn.execute(
            "UPDATE orders SET status = 'pending' WHERE status = 'assigned'"
        )
        conn.commit()

        ordered_stops, optimized_km = nearest_neighbor_tsp(orders)
        unoptimized_km = naive_distance(orders)
        route_id = save_route(conn, ordered_stops, optimized_km, unoptimized_km)

    _render_map(route_id)
    return redirect(url_for("dashboard"))


@app.route("/deliver/<int:route_id>/<int:stop_seq>", methods=["POST"])
def deliver(route_id: int, stop_seq: int):
    with get_connection() as conn:
        row = conn.execute(
            """SELECT rs.order_id FROM route_stops rs
               WHERE rs.route_id = ? AND rs.stop_sequence = ?""",
            (route_id, stop_seq),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE orders SET status = 'delivered' WHERE order_id = ?",
                (row["order_id"],),
            )
            conn.commit()

    _render_map(route_id)
    return redirect(url_for("dashboard"))


@app.route("/add-order", methods=["GET", "POST"])
def add_order():
    error = None
    if request.method == "POST":
        address = request.form.get("address", "").strip()
        lat_raw = request.form.get("lat", "").strip()
        lon_raw = request.form.get("lon", "").strip()

        if not address or not lat_raw or not lon_raw:
            error = "All fields are required."
        else:
            try:
                lat, lon = float(lat_raw), float(lon_raw)
                with get_connection() as conn:
                    insert_order(conn, address, lat, lon)
                return redirect(url_for("dashboard"))
            except ValueError:
                error = "Latitude and longitude must be valid numbers."

    return render_template("add_order.html", error=error)


@app.route("/maps/<path:filename>")
def serve_map(filename: str):
    return send_from_directory(MAPS_DIR, filename)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app.run(debug=True)
