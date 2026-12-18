"""SQLite connection, initial schema and local demo identities."""
from contextlib import contextmanager, closing
from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parent
current_session = ContextVar("current_session", default=None)
current_user = ContextVar("current_user")


def database_path():
    return os.getenv("VOICE_DB_PATH") or ROOT / "voice_agent.db"


def connect():
    db = sqlite3.connect(database_path(), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


@contextmanager
def transaction():
    with closing(connect()) as db, db:
        yield db


def _upgrade_orders(db, statements):
    # Rebuild both sides of the orders → order_items relationship in one transaction.
    # Keep foreign keys enabled and retain the high-water mark for deleted order IDs.
    seq = db.execute("SELECT seq FROM sqlite_sequence WHERE name='orders'").fetchone()
    db.execute("ALTER TABLE orders RENAME TO legacy_orders")
    db.execute("ALTER TABLE order_items RENAME TO legacy_order_items")
    for sql in statements:
        if sql.startswith(("CREATE UNIQUE INDEX reservation_order_key ", "CREATE TABLE orders ",
                           "CREATE TABLE order_items ")):
            db.execute(sql)
    columns = "id,restaurant_id,user_id,table_id,status,total_cents,created_at"
    db.execute(f"INSERT INTO orders({columns}) SELECT {columns} FROM legacy_orders")
    db.execute("""INSERT INTO order_items(id,restaurant_id,order_id,menu_item_id,quantity,unit_price_cents)
                  SELECT id,restaurant_id,order_id,menu_item_id,quantity,unit_price_cents FROM legacy_order_items""")
    db.execute("DROP TABLE legacy_order_items")
    db.execute("DROP TABLE legacy_orders")
    if seq:
        db.execute("UPDATE sqlite_sequence SET seq=max(seq,?) WHERE name='orders'", (seq[0],))
    for sql in statements:
        if sql.startswith("CREATE INDEX") and (" ON orders(" in sql or " ON order_items(" in sql):
            db.execute(sql)
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("Order migration failed foreign key checks")


def _add_missing_menu_items(db):
    """Add dishes newly listed in menu.json to an already-seeded database."""
    catalog = json.loads((ROOT / "menu.json").read_text(encoding="utf-8"))
    db.executemany("""INSERT OR IGNORE INTO menu_items(restaurant_id,category,name,description,price_cents)
                      SELECT ?,?,?,?,? WHERE EXISTS(SELECT 1 FROM restaurants WHERE id=?)""",
                   [(r["id"], i["category"], i["name"], i["description"], i["price_inr"] * 100, r["id"])
                    for r in catalog for i in r["menu"]])


def initialize():
    with transaction() as db:
        # Serialize first startup, including seeding, across worker processes.
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1, 2, 3):
            raise RuntimeError(f"Unsupported database version {version}")
        if version == 3 and db.execute("SELECT 1 FROM restaurants LIMIT 1").fetchone():
            _add_missing_menu_items(db)
            return
        statements = [sql.strip() for sql in (ROOT / "schema.sql").read_text().split(";") if sql.strip()]
        if version == 0:
            for sql in statements:
                db.execute(sql)
        elif version < 3 and "order_type" not in {row[1] for row in db.execute("PRAGMA table_info(orders)")}:
            _upgrade_orders(db, statements)
        catalog = json.loads((ROOT / "menu.json").read_text(encoding="utf-8"))
        if version == 1:
            db.execute("ALTER TABLE restaurants ADD COLUMN cuisine TEXT NOT NULL DEFAULT ''")
            db.executemany("UPDATE restaurants SET cuisine=:cuisine WHERE id=:id AND name=:name", catalog)
        db.execute("PRAGMA user_version=3")
        if db.execute("SELECT 1 FROM restaurants LIMIT 1").fetchone():
            return
        for restaurant in catalog:
            rid = restaurant["id"]
            db.execute("""INSERT INTO restaurants(id,name,cuisine,address,phone,email,opening_time,closing_time)
                          VALUES(:id,:name,:cuisine,:address,:phone,:email,:opening_time,:closing_time)""", restaurant)
            db.executemany("""INSERT INTO restaurant_tables(restaurant_id,table_number,capacity)
                              VALUES(?,?,?)""",
                           [(rid, number, size) for number, size in enumerate(restaurant["capacities"], 1)])
            # Existing *_cents fields hold integer minor units (paise for INR).
            db.executemany("""INSERT INTO menu_items(restaurant_id,category,name,description,price_cents)
                              VALUES(?,?,?,?,?)""",
                           [(rid, item["category"], item["name"], item["description"], item["price_inr"] * 100)
                            for item in restaurant["menu"]])



def identify(token):
    digest = hashlib.sha256(token.strip().encode()).hexdigest()
    with transaction() as db:
        db.execute("""INSERT INTO users(name,token_digest) VALUES('Guest',?)
                      ON CONFLICT(token_digest) DO NOTHING""", (digest,))
        return db.execute("SELECT id FROM users WHERE token_digest=?", (digest,)).fetchone()[0]


def restaurant_id(db):
    """Resolve the selection from SQLite, including inside worker threads."""
    sid = current_session.get()
    if sid is None:
        row = db.execute("SELECT id FROM restaurants WHERE is_active ORDER BY id LIMIT 1").fetchone()
    else:
        row = db.execute("""SELECT r.id FROM sessions s JOIN restaurants r ON r.id=s.restaurant_id
                            WHERE s.id=? AND s.user_id=? AND s.ended_at IS NULL AND r.is_active""",
                         (sid, current_user.get())).fetchone()
    if not row:
        raise ValueError("No active restaurant for this session.")
    return row[0]


def selected_restaurant():
    with transaction() as db:
        return dict(db.execute("SELECT id,name FROM restaurants WHERE id=?", (restaurant_id(db),)).fetchone())


def start_session(selected=None):
    with transaction() as db:
        row = db.execute("""SELECT id FROM restaurants WHERE is_active AND (? IS NULL OR id=?)
                            ORDER BY id LIMIT 1""", (selected, selected)).fetchone()
        if not row:
            raise ValueError("Restaurant unavailable.")
        return db.execute("INSERT INTO sessions(restaurant_id,user_id) VALUES(?,?)",
                          (row[0], current_user.get())).lastrowid


def log_message(session_id, role, content):
    if role in ("user", "assistant") and content:
        with transaction() as db:
            db.execute("INSERT INTO messages(session_id,role,content) VALUES(?,?,?)",
                       (session_id, role, content))


def end_session(session_id):
    with transaction() as db:
        db.execute("UPDATE sessions SET ended_at=CURRENT_TIMESTAMP WHERE id=?", (session_id,))
