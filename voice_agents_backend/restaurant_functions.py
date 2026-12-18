"""Restaurant tools shared by the text demo and Deepgram."""
from collections import Counter
from datetime import date as Date, datetime, timedelta
import re

from database import current_session, restaurant_id as selected_id, current_user, transaction


def list_restaurants() -> dict:
    with transaction() as db:
        rows = db.execute("""SELECT id AS restaurant_id,name,cuisine,address FROM restaurants
                             WHERE is_active ORDER BY id""")
        return {"restaurants": [dict(row) for row in rows]}


def search_restaurants(query: str) -> dict:
    if not isinstance(query, str) or not query.strip():
        return {"error": "Provide a restaurant name, cuisine or area."}
    words = re.findall(r"\w+", query.casefold())
    if not words:
        return {"error": "Enter a name, cuisine or area."}
    matches = []
    for row in list_restaurants()["restaurants"]:
        text = " ".join(row[key] for key in ("name","cuisine","address")).casefold()
        if all(word in text for word in words):
            matches.append(row)
    return {"restaurants": matches}


def _info(db, restaurant_id):
    if type(restaurant_id) is not int or not 0 < restaurant_id < 2**63:
        return {"error": "Invalid restaurant ID."}
    row = db.execute("""SELECT id AS restaurant_id,name,cuisine,address,phone,email,opening_time,closing_time
                        FROM restaurants WHERE id=? AND is_active""", (restaurant_id,)).fetchone()
    return dict(row) if row else {"error": "Restaurant unavailable."}


def get_restaurant_info(restaurant_id: int) -> dict:
    with transaction() as db:
        return _info(db, restaurant_id)


def select_restaurant(restaurant_id: int) -> dict:
    with transaction() as db:
        db.execute("BEGIN IMMEDIATE")
        info = _info(db, restaurant_id)
        if "error" in info:
            return info
        changed = db.execute("""UPDATE sessions SET restaurant_id=?
                                WHERE id=? AND user_id=? AND ended_at IS NULL""",
                             (restaurant_id, current_session.get(), current_user.get())).rowcount
        if not changed:
            return {"error": "Start a new session to choose a restaurant."}
        return {"restaurant_id": restaurant_id, "name": info["name"], "selected": True}


def get_menu(category: str) -> dict:
    menu = {}
    with transaction() as db:
        # Ice cream is listed first within its category.
        for item in db.execute("""SELECT * FROM menu_items WHERE restaurant_id=?
                                  AND is_available=1
                                  ORDER BY name NOT LIKE '%Ice Cream', id""", (selected_id(db),)):
            rupees, paise = divmod(item["price_cents"], 100)
            price = f"₹{rupees}" + (f".{paise:02}" if paise else "")
            menu.setdefault(item["category"], []).append(
                dict(name=item["name"], price=price, description=item["description"]))
    if category == "all":
        return {"menu": menu}
    if category not in menu:
        return {"error": "Category unavailable"}
    return {"category": category, "items": menu[category]}


def resolve_date(value):
    today = Date.today()
    value = value.lower().strip()
    if value in ("today", "tomorrow"):
        return today + timedelta(days=int(value == "tomorrow"))
    weekdays = "monday tuesday wednesday thursday friday saturday sunday".split()
    if value in weekdays:
        return today + timedelta(days=(weekdays.index(value) - today.weekday()) % 7)
    return Date.fromisoformat(value)


SLOTS = {"18:00": "6:00 PM", "19:30": "7:30 PM", "21:00": "9:00 PM"}


def _available_table(db, slot, party_size):
    return db.execute("""SELECT t.id FROM restaurant_tables t JOIN restaurants r ON r.id=t.restaurant_id
                WHERE r.id=? AND r.is_active AND t.is_active AND t.capacity>=?
                AND time(?)>=r.opening_time AND time(?,'+90 minutes')<=r.closing_time
                AND NOT EXISTS (SELECT 1 FROM reservations b WHERE b.table_id=t.id
                  AND b.status='confirmed' AND datetime(b.reservation_time)<datetime(?,'+90 minutes')
                  AND datetime(b.reservation_time,'+90 minutes')>datetime(?)) ORDER BY t.capacity,t.table_number LIMIT 1""",
        (selected_id(db), party_size, slot, slot, slot, slot)).fetchone()


def _slots(date, party_size):
    if type(party_size) is not int or not 1 <= party_size <= 1000:
        raise ValueError("Enter a valid number of guests.")
    try:
        day = resolve_date(date)
    except (ValueError, AttributeError, OverflowError):
        raise ValueError("Use YYYY-MM-DD, today, tomorrow or a weekday.") from None
    return day, {clock: datetime.fromisoformat(f"{day} {clock}") for clock in SLOTS}


def check_table_availability(date: str, party_size: int) -> dict:
    try:
        day, slots = _slots(date, party_size)
    except ValueError as exc:
        return {"error": str(exc)}
    with transaction() as db:
        times = [SLOTS[key] for key, slot in slots.items()
                 if slot > datetime.now() and _available_table(db, slot, party_size)]
    return {"date": str(day), "party_size": party_size, "available_times": times}


def book_table(date: str, time: str, party_size: int) -> dict:
    try:
        day, slots = _slots(date, party_size)
    except ValueError as exc:
        return {"error": str(exc)}
    clock = next((k for k, label in SLOTS.items() if str(time).strip().upper() in (k, label)), None)
    if not clock:
        return {"error": "Choose 18:00, 19:30 or 21:00."}
    slot = slots[clock]
    with transaction() as db:
        db.execute("BEGIN IMMEDIATE")
        if slot <= datetime.now():
            return {"error": "Choose a future time."}
        guest = current_user.get()
        if db.execute("""SELECT 1 FROM reservations WHERE restaurant_id=? AND user_id=?
                         AND reservation_time=? AND status='confirmed'""",
                      (selected_id(db), guest, slot)).fetchone():
            return {"error": "You already have a reservation at this time."}
        table = _available_table(db, slot, party_size)
        if not table:
            return {"error": "No table available for that party and time."}
        rid = db.execute("""INSERT INTO reservations(restaurant_id,user_id,table_id,party_size,reservation_time)
                            VALUES(?,?,?,?,?)""", (selected_id(db), guest, table["id"], party_size, slot)).lastrowid
        return dict(reservation_id=f"RES-{rid:04d}", status="confirmed", date=str(day),
                    time=SLOTS[clock], party_size=party_size)


def _id(value, prefix):
    match = re.fullmatch(prefix + r"-([0-9]{1,18})", str(value).strip().upper())
    return int(match[1]) if match else None


def cancel_reservation(reservation_id: str) -> dict:
    with transaction() as db:
        changed = db.execute("""UPDATE reservations SET status='cancelled'
            WHERE id=? AND restaurant_id=? AND user_id=? AND status='confirmed' AND reservation_time>?""",
            (_id(reservation_id, "RES"), selected_id(db), current_user.get(), datetime.now())).rowcount
        if not changed:
            return {"error": "No matching upcoming confirmed reservation."}
        return dict(reservation_id=reservation_id, status="cancelled")


def _order(db, order_id):
    return db.execute("""SELECT o.*,t.table_number FROM orders o
        LEFT JOIN restaurant_tables t ON t.id=o.table_id WHERE o.id=? AND o.restaurant_id=? AND o.user_id=?""",
        (_id(order_id, "ORD"), selected_id(db), current_user.get())).fetchone()


def _lines(db, oid):
    return db.execute("""SELECT m.name,i.menu_item_id,i.quantity,i.unit_price_cents
        FROM order_items i JOIN menu_items m ON m.id=i.menu_item_id
        WHERE i.order_id=? ORDER BY i.id""", (oid,)).fetchall()


def _summary(db, order):
    items = [row["name"] for row in _lines(db, order["id"]) for _ in range(row["quantity"])]
    result = dict(order_id=f"ORD-{order['id']:04d}", table_number=order["table_number"],
                  order_type=order["order_type"], items=items, status=order["status"], total_cents=order["total_cents"],
                  created_at=order["created_at"])
    if order["reservation_id"] is not None:
        result["reservation_id"] = f"RES-{order['reservation_id']:04d}"
    if order["status"] == "received":
        result["estimated_wait_minutes"] = 20
    return result


def _fulfillment(db, order_type, table_number, reservation_id, delivery_address):
    if order_type not in ("dine_in", "takeaway", "delivery"):
        raise ValueError("Choose dine_in, takeaway or delivery.")
    if order_type != "delivery" and delivery_address is not None:
        raise ValueError("Only delivery orders use an address.")
    if order_type != "dine_in":
        if table_number is not None or reservation_id is not None:
            raise ValueError("Only dine-in orders use a table or reservation.")
        if order_type == "takeaway":
            return None, None, None
        if not isinstance(delivery_address, str) or not 1 <= len(delivery_address.strip()) <= 500:
            raise ValueError("Please provide a delivery address of up to 500 characters.")
        return None, None, delivery_address.strip()

    if table_number is not None and (type(table_number) is not int or not 0 < table_number < 2**63):
        raise ValueError("Invalid table number.")
    if reservation_id is not None:
        rid = _id(reservation_id, "RES")
        booking = db.execute("""SELECT b.table_id,t.table_number FROM reservations b
            JOIN restaurant_tables t ON t.id=b.table_id
            WHERE b.id=? AND b.restaurant_id=? AND b.user_id=? AND b.status='confirmed'
            AND datetime(b.reservation_time,'+90 minutes')>datetime(?) AND t.is_active""",
            (rid, selected_id(db), current_user.get(), datetime.now())).fetchone()
        if not booking:
            raise ValueError("No matching active or upcoming reservation.")
        if table_number is not None and table_number != booking["table_number"]:
            raise ValueError("Table number does not match the reservation.")
        return booking["table_id"], rid, None
    if table_number is None:
        raise ValueError("For dine-in, provide a table number or reservation ID.")
    table = db.execute("""SELECT id FROM restaurant_tables
        WHERE restaurant_id=? AND table_number=? AND is_active""", (selected_id(db), table_number)).fetchone()
    if not table:
        raise ValueError("Table unavailable. Please check the table number.")
    return table["id"], None, None


DUPLICATE_WINDOW_SECONDS = 60


def _save_order(items, *, table_number=None, order_id=None, order_type="dine_in",
                reservation_id=None, delivery_address=None):
    if (not isinstance(items, list) or not 1 <= len(items) <= 100
            or not all(isinstance(i, str) and i.strip() for i in items)):
        return {"error": "Provide 1 to 100 dish names."}
    with transaction() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = {}
        if order_id is not None:
            order = _order(db, order_id)
            if not order or order["status"] != "received":
                return {"error": "Only your received orders can be modified."}
            oid = order["id"]
            previous = {row["menu_item_id"]: row["unit_price_cents"] for row in _lines(db, oid)}
        else:
            try:
                table_id, rid, address = _fulfillment(db, order_type, table_number, reservation_id, delivery_address)
            except ValueError as exc:
                return {"error": str(exc)}
        lines = []
        for name, qty in Counter(i.strip().lower() for i in items).items():
            dish = db.execute("""SELECT id,price_cents FROM menu_items
                WHERE restaurant_id=? AND name=? AND is_available""", (selected_id(db), name)).fetchone()
            if not dish:
                return {"error": f"Dish unavailable: {name}"}
            lines.append((dish["id"], qty, previous.get(dish["id"], dish["price_cents"])))
        total = sum(qty * price for _, qty, price in lines)
        if order_id is None:
            # A retry or model slip must not place the same order twice in quick succession.
            wanted = sorted((dish, qty) for dish, qty, _ in lines)
            for recent in db.execute("""SELECT id FROM orders WHERE restaurant_id=? AND user_id=?
                    AND status='received' AND order_type=? AND table_id IS ? AND reservation_id IS ?
                    AND delivery_address IS ? AND created_at >= datetime('now', ?)""",
                    (selected_id(db), current_user.get(), order_type, table_id, rid, address,
                     f"-{DUPLICATE_WINDOW_SECONDS} seconds")).fetchall():
                have = sorted((row["menu_item_id"], row["quantity"]) for row in _lines(db, recent["id"]))
                if have == wanted:
                    result = _summary(db, _order(db, f"ORD-{recent['id']}"))
                    result["duplicate"] = True
                    result["note"] = "This identical order was already placed moments ago; no new order was created."
                    return result
            oid = db.execute("""INSERT INTO orders(restaurant_id,user_id,table_id,total_cents,
                order_type,reservation_id,delivery_address) VALUES(?,?,?,?,?,?,?)""",
                (selected_id(db), current_user.get(), table_id, total, order_type, rid, address)).lastrowid
        else:
            db.execute("UPDATE orders SET total_cents=? WHERE id=?", (total, oid))
            db.execute("DELETE FROM order_items WHERE order_id=?", (oid,))
        db.executemany("""INSERT INTO order_items(restaurant_id,order_id,menu_item_id,quantity,unit_price_cents)
            VALUES(?,?,?,?,?)""", [(selected_id(db), oid, *line) for line in lines])
        return _summary(db, _order(db, f"ORD-{oid}"))


def place_order(items: list[str], table_number: int | None = None, order_type: str = "dine_in",
                reservation_id: str | None = None, delivery_address: str | None = None) -> dict:
    return _save_order(items, table_number=table_number, order_type=order_type,
                       reservation_id=reservation_id, delivery_address=delivery_address)


def modify_order(order_id: str, items: list[str]) -> dict:
    return _save_order(items, order_id=order_id)


def cancel_order(order_id: str) -> dict:
    with transaction() as db:
        changed = db.execute("""UPDATE orders SET status='cancelled'
            WHERE id=? AND restaurant_id=? AND user_id=? AND status='received'""",
            (_id(order_id, "ORD"), selected_id(db), current_user.get())).rowcount
        if not changed:
            return {"error": "Only your received orders can be cancelled."}
        return dict(order_id=order_id, status="cancelled")


def get_order_status(order_id: str) -> dict:
    with transaction() as db:
        order = _order(db, order_id)
        return _summary(db, order) if order else {"error": "Order not found."}


def get_order_history() -> dict:
    with transaction() as db:
        rows = db.execute("""SELECT o.*,t.table_number FROM orders o LEFT JOIN restaurant_tables t ON t.id=o.table_id
            WHERE o.restaurant_id=? AND o.user_id=? ORDER BY o.id DESC LIMIT 10""",
            (selected_id(db), current_user.get()))
        return {"orders": [_summary(db, row) for row in rows]}


def get_bill(order_id: str) -> dict:
    with transaction() as db:
        db.execute("BEGIN")
        order = _order(db, order_id)
        if not order:
            return {"error": "Order not found."}
        lines = [dict(name=r["name"], quantity=r["quantity"], unit_price_cents=r["unit_price_cents"],
                      subtotal_cents=r["quantity"] * r["unit_price_cents"]) for r in _lines(db, order["id"])]
        return dict(order_id=order_id, order_type=order["order_type"], status=order["status"], currency="INR", items=lines,
                    total_cents=0 if order["status"] == "cancelled" else order["total_cents"])


FUNCTION_MAP = {fn.__name__: fn for fn in (
    list_restaurants, search_restaurants, get_restaurant_info, select_restaurant,
    get_menu, check_table_availability, book_table, cancel_reservation, place_order,
    get_order_status, modify_order, cancel_order, get_order_history, get_bill
)}
