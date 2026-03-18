"""
visualize_route.py — Render a saved route as an interactive HTML map using Folium.

Usage:
    python visualize_route.py                  # visualize the most recent route
    python visualize_route.py --route-id 2     # visualize a specific route
    python visualize_route.py --open           # auto-open in browser after generating
"""

import argparse
import sqlite3
import webbrowser
from pathlib import Path

import folium
from folium import plugins

DB_PATH   = Path(__file__).parent / "data" / "deliveries.db"
MAPS_DIR  = Path(__file__).parent / "maps"

# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def fetch_route(conn: sqlite3.Connection, route_id: int) -> dict | None:
    return conn.execute(
        "SELECT route_id, created_at, optimized_distance, unoptimized_distance FROM routes WHERE route_id = ?",
        (route_id,),
    ).fetchone()


def fetch_latest_route_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT MAX(route_id) AS rid FROM routes").fetchone()
    return row["rid"] if row else None


def fetch_stops(conn: sqlite3.Connection, route_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT rs.stop_sequence,
               o.order_id,
               o.address,
               o.lat,
               o.lon,
               o.status
          FROM route_stops rs
          JOIN orders o ON o.order_id = rs.order_id
         WHERE rs.route_id = ?
         ORDER BY rs.stop_sequence
        """,
        (route_id,),
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Map builder
# ---------------------------------------------------------------------------

def _marker_color(stop: dict, first_pending_seq: int | None, last_pending_seq: int | None) -> str:
    if stop["status"] == "delivered":
        return "green"
    if stop["stop_sequence"] == first_pending_seq:
        return "orange"   # next stop to deliver
    if stop["stop_sequence"] == last_pending_seq:
        return "red"
    return "blue"


def _marker_icon(stop: dict, first_pending_seq: int | None) -> str:
    if stop["status"] == "delivered":
        return "check"
    if stop["stop_sequence"] == first_pending_seq:
        return "truck"
    return "circle"


def build_map(route: dict, stops: list[dict]) -> folium.Map:
    if not stops:
        raise ValueError("No stops to render.")

    # Centre the map on the geographic midpoint of all stops
    avg_lat = sum(s["lat"] for s in stops) / len(stops)
    avg_lon = sum(s["lon"] for s in stops) / len(stops)

    fmap = folium.Map(
        location=[avg_lat, avg_lon],
        zoom_start=9,
        tiles="CartoDB positron",
    )

    # Determine pending stop boundaries for coloring
    pending_seqs = [s["stop_sequence"] for s in stops if s["status"] != "delivered"]
    first_pending_seq = min(pending_seqs) if pending_seqs else None
    last_pending_seq  = max(pending_seqs) if pending_seqs else None

    delivered_count = sum(1 for s in stops if s["status"] == "delivered")
    remaining_count = len(stops) - delivered_count

    # --- Completed leg polyline (grey, delivered stops) ---
    delivered_stops = [s for s in stops if s["status"] == "delivered"]
    if len(delivered_stops) >= 2:
        folium.PolyLine(
            locations=[(s["lat"], s["lon"]) for s in delivered_stops],
            color="#95A5A6",
            weight=3,
            opacity=0.6,
            tooltip="Completed",
        ).add_to(fmap)

    # --- Remaining leg polyline (red, undelivered stops) ---
    remaining_stops = [s for s in stops if s["status"] != "delivered"]
    if len(remaining_stops) >= 2:
        folium.PolyLine(
            locations=[(s["lat"], s["lon"]) for s in remaining_stops],
            color="#E74C3C",
            weight=3,
            opacity=0.8,
            tooltip=f"Remaining — {route['optimized_distance']:.2f} km total",
        ).add_to(fmap)

    # --- Animated direction line on remaining leg only ---
    if len(remaining_stops) >= 2:
        plugins.AntPath(
            locations=[(s["lat"], s["lon"]) for s in remaining_stops],
            color="#2C3E50",
            weight=2,
            opacity=0.5,
            delay=800,
        ).add_to(fmap)

    # --- Stop markers ---
    total = len(stops)
    for stop in stops:
        seq   = stop["stop_sequence"]
        color = _marker_color(stop, first_pending_seq, last_pending_seq)
        icon  = _marker_icon(stop, first_pending_seq)

        status_color = "#27AE60" if stop["status"] == "delivered" else "#E67E22" if seq == first_pending_seq else "#888"
        popup_html = f"""
        <div style="font-family:sans-serif; min-width:180px;">
            <b>Stop {seq} of {total}</b><br>
            <span style="color:#555;">Order #{stop['order_id']}</span><br><br>
            {stop['address']}<br><br>
            <span style="color:{status_color}; font-weight:bold;">&#9679; {stop['status'].capitalize()}</span>
        </div>
        """

        folium.Marker(
            location=[stop["lat"], stop["lon"]],
            popup=folium.Popup(popup_html, max_width=260),
            tooltip=f"Stop {seq}: {stop['address']} [{stop['status']}]",
            icon=folium.Icon(color=color, icon=icon, prefix="fa"),
        ).add_to(fmap)

    # --- Title box (top-left) ---
    opt   = route["optimized_distance"]
    unopt = route["unoptimized_distance"]
    improvement = f"{((unopt - opt) / unopt * 100):.1f}%" if unopt > 0 else "N/A"
    title_html = f"""
    <div style="
        position: fixed;
        top: 12px; left: 55px;
        z-index: 1000;
        background: white;
        padding: 10px 16px;
        border-radius: 6px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.2);
        font-family: sans-serif;
        font-size: 14px;
        line-height: 1.7;
    ">
        <b>Route #{route['route_id']}</b><br>
        {total} stops &nbsp;|&nbsp; {opt:.2f} km optimized<br>
        TSP improvement: <b style="color:#27AE60;">{improvement}</b><br>
        {delivered_count} delivered &nbsp;|&nbsp; {remaining_count} remaining<br>
        <span style="color:#888; font-size:12px;">{route['created_at']}</span>
    </div>
    """
    fmap.get_root().html.add_child(folium.Element(title_html))

    # --- Legend ---
    legend_html = """
    <div style="
        position: fixed;
        bottom: 30px; left: 12px;
        z-index: 1000;
        background: white;
        padding: 10px 14px;
        border-radius: 6px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.2);
        font-family: sans-serif;
        font-size: 13px;
        line-height: 1.8;
    ">
        <b>Legend</b><br>
        <span style="color:#27AE60;">&#9679;</span> Delivered<br>
        <span style="color:#E67E22;">&#9679;</span> Next stop<br>
        <span style="color:#2980B9;">&#9679;</span> Pending<br>
        <span style="color:#E74C3C;">&#9679;</span> Last stop
    </div>
    """
    fmap.get_root().html.add_child(folium.Element(legend_html))

    return fmap


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Visualize a saved delivery route as an HTML map.")
    parser.add_argument("--route-id", type=int, help="Route ID to visualize (default: latest)")
    parser.add_argument("--open",     action="store_true", help="Open the map in the browser after saving")
    args = parser.parse_args()

    if not DB_PATH.exists():
        raise SystemExit("[visualize] Database not found. Run db_setup.py first.")

    with get_connection() as conn:
        route_id = args.route_id or fetch_latest_route_id(conn)

        if route_id is None:
            raise SystemExit("[visualize] No routes found. Run optimize_route.py first.")

        route = fetch_route(conn, route_id)
        if route is None:
            raise SystemExit(f"[visualize] Route #{route_id} not found.")

        stops = fetch_stops(conn, route_id)

    print(f"[visualize] Building map for Route #{route_id} ({len(stops)} stops, {route['optimized_distance']:.2f} km) ...")

    fmap = build_map(dict(route), stops)

    MAPS_DIR.mkdir(exist_ok=True)
    out_path = MAPS_DIR / f"route_{route_id}.html"
    fmap.save(str(out_path))

    print(f"[visualize] Map saved -> {out_path}")

    if args.open:
        webbrowser.open(out_path.resolve().as_uri())


if __name__ == "__main__":
    main()
