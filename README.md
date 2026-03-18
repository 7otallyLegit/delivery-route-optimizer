# Last-Mile Delivery Route Optimizer

A command-line application that optimizes delivery routes using the **Nearest Neighbor TSP algorithm**, persists results in **SQLite**, and renders an **interactive HTML map** via Folium.

Built with Python, SQLite, geopy, and Folium — no external APIs or paid services required.

---

## Features

- Add delivery orders by coordinates or auto-geocode from an address string
- Optimize routes across any number of pending orders using a greedy TSP heuristic
- Persist every route and its stop sequence to a relational SQLite database
- Render each route as a standalone interactive HTML map with animated direction indicators
- Single unified CLI (`main.py`) wrapping the entire pipeline

---

## Tech Stack

| Tool | Purpose |
|---|---|
| Python 3.12 | Core language |
| SQLite / sqlite3 | Persistent storage (no server needed) |
| geopy | Geodesic distance calculations + Nominatim geocoding |
| Folium | Interactive Leaflet.js map rendering |
| argparse | CLI interface |

---

## Project Structure

```
Logisitcs/
├── main.py              # Unified CLI entry point
├── db_setup.py          # Schema creation and seed data
├── add_order.py         # Insert delivery orders
├── optimize_route.py    # Nearest Neighbor TSP + DB persistence
├── visualize_route.py   # Folium map renderer
├── requirements.txt
├── data/
│   └── deliveries.db    # SQLite database (auto-created)
└── maps/
    └── route_<id>.html  # Generated map files
```

---

## Setup

```bash
# 1. Clone the repo
git clone <repo-url>
cd Logisitcs

# 2. Install dependencies
pip install -r requirements.txt

# 3. Initialize the database with 15 demo orders around New Jersey
python main.py init --seed
```

---

## Usage

### Full pipeline (recommended)

```bash
python main.py run --open
```

Optimizes all pending orders, saves the route to the database, renders the map, and opens it in your browser.

---

### Step by step

**Initialize the database**
```bash
python main.py init              # create tables only
python main.py init --seed       # create tables + insert 15 NJ demo orders
python main.py init --reset --seed   # wipe everything and start fresh
```

**Add a delivery order**
```bash
# With known coordinates
python main.py add --address "50 Park Pl, Newark, NJ 07102" --lat 40.7362 --lon -74.1724

# Auto-geocode from address (requires internet)
python main.py add --address "50 Park Pl, Newark, NJ 07102" --geocode
```

**View all orders**
```bash
python main.py orders
```

**Optimize pending orders**
```bash
python main.py optimize                # start from lowest order ID
python main.py optimize --start-id 5  # start from a specific order
```

**View saved routes**
```bash
python main.py routes
```

**Render a route map**
```bash
python main.py map                   # render the most recent route
python main.py map --route-id 2     # render a specific route
python main.py map --open           # render + open in browser
```

---

## Database Schema

```sql
orders (
    order_id   INTEGER PRIMARY KEY,
    address    TEXT,
    lat        REAL,
    lon        REAL,
    status     TEXT  -- 'pending' | 'assigned' | 'delivered'
)

routes (
    route_id       INTEGER PRIMARY KEY,
    created_at     TEXT,
    total_distance REAL    -- kilometres
)

route_stops (
    stop_id       INTEGER PRIMARY KEY,
    route_id      INTEGER REFERENCES routes,
    order_id      INTEGER REFERENCES orders,
    stop_sequence INTEGER
)
```

---

## Algorithm

The **Nearest Neighbor heuristic** is a greedy approximation for the Travelling Salesman Problem (TSP):

1. Start at a depot (configurable via `--start-id`, defaults to lowest order ID)
2. At each step, move to the closest unvisited order using geodesic (Haversine) distance
3. Repeat until all orders are visited
4. Save the ordered sequence and total distance to the database

Time complexity: O(n²). Produces a good-enough route quickly — typically within 20–25% of optimal for real-world geographic distributions.

---

## Map Output

Each rendered map includes:
- **Green marker** — start of route
- **Blue markers** — intermediate stops (click for order details)
- **Red marker** — end of route
- **Red polyline** — full route path
- **Animated dashed line** — direction of travel
- **Title card** — route ID, stop count, total distance, timestamp
