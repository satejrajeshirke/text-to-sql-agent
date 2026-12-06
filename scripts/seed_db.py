"""Create a deterministic sample e-commerce database (customers, products, orders, order_items).

    python scripts/seed_db.py data/shop.db
"""

from __future__ import annotations

import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

CITIES = ["Pune", "Mumbai", "Bengaluru", "Hyderabad", "Delhi", "Chennai", "Kolkata", "Ahmedabad"]
FIRST = ["Aarav", "Diya", "Kabir", "Ananya", "Vihaan", "Isha", "Arjun", "Meera", "Rohan", "Sara",
         "Aditya", "Priya", "Neel", "Tara", "Kiran", "Riya"]
LAST = ["Patil", "Sharma", "Iyer", "Reddy", "Khan", "Joshi", "Gupta", "Nair", "Das", "Mehta"]
PRODUCTS = [
    ("Wireless Mouse", "Electronics", 799), ("Mechanical Keyboard", "Electronics", 3499),
    ("27-inch Monitor", "Electronics", 15999), ("USB-C Hub", "Electronics", 1899),
    ("Noise Cancelling Headphones", "Electronics", 8999), ("Laptop Stand", "Accessories", 1299),
    ("Desk Lamp", "Home", 999), ("Office Chair", "Furniture", 11999),
    ("Standing Desk", "Furniture", 24999), ("Water Bottle", "Home", 499),
    ("Backpack", "Accessories", 2199), ("Notebook Pack", "Stationery", 349),
    ("Gel Pens (10)", "Stationery", 199), ("Webcam 1080p", "Electronics", 2999),
    ("Coffee Mug", "Home", 299), ("Cable Organizer", "Accessories", 399),
]
STATUSES = ["delivered"] * 7 + ["shipped", "cancelled", "returned"]

SCHEMA = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    city TEXT NOT NULL,
    signup_date DATE NOT NULL
);
CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price_inr INTEGER NOT NULL
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_date DATE NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('delivered','shipped','cancelled','returned'))
);
CREATE TABLE order_items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL,
    unit_price_inr INTEGER NOT NULL
);
CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_items_order ON order_items(order_id);
"""


def seed(path: str | Path, n_customers: int = 120, n_orders: int = 600, seed: int = 7) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    rng = random.Random(seed)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)

    start = date(2025, 1, 1)
    for cid in range(1, n_customers + 1):
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        email = f"{name.lower().replace(' ', '.')}{cid}@example.com"
        conn.execute(
            "INSERT INTO customers VALUES (?,?,?,?,?)",
            (cid, name, email, rng.choice(CITIES), (start + timedelta(days=rng.randint(0, 540))).isoformat()),
        )
    conn.executemany("INSERT INTO products (name, category, price_inr) VALUES (?,?,?)", PRODUCTS)

    item_id = 1
    for oid in range(1, n_orders + 1):
        order_date = start + timedelta(days=rng.randint(0, 700))
        conn.execute(
            "INSERT INTO orders VALUES (?,?,?,?)",
            (oid, rng.randint(1, n_customers), order_date.isoformat(), rng.choice(STATUSES)),
        )
        for pid in rng.sample(range(1, len(PRODUCTS) + 1), rng.randint(1, 4)):
            conn.execute(
                "INSERT INTO order_items VALUES (?,?,?,?,?)",
                (item_id, oid, pid, rng.randint(1, 3), PRODUCTS[pid - 1][2]),
            )
            item_id += 1
    conn.commit()
    conn.close()
    return path


if __name__ == "__main__":
    out = seed(sys.argv[1] if len(sys.argv) > 1 else "data/shop.db")
    print(f"Created {out}")
