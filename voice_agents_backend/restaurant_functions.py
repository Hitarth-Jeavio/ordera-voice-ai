"""Restaurant function map for Deepgram agent function calling."""


MENU = {
    "appetizers": [
        {"name": "Bruschetta",  "price": "$8",  "description": "Toasted bread with tomatoes and basil"},
        {"name": "Calamari",    "price": "$12", "description": "Crispy fried squid with marinara sauce"},
    ],
    "mains": [
        {"name": "Grilled Salmon",    "price": "$24", "description": "Atlantic salmon with lemon butter"},
        {"name": "Ribeye Steak",      "price": "$38", "description": "12 oz ribeye with seasonal vegetables"},
        {"name": "Mushroom Risotto",  "price": "$18", "description": "Creamy Arborio rice with wild mushrooms"},
    ],
    "desserts": [
        {"name": "Tiramisu",             "price": "$9",  "description": "Classic Italian dessert"},
        {"name": "Chocolate Lava Cake",  "price": "$10", "description": "Warm cake with vanilla ice cream"},
    ],
}

# Mock order store
_orders: dict[str, dict] = {}
_next_order_id = 1


def get_menu(category: str) -> dict:
    """Return menu items for a given category (appetizers, mains, desserts, or all)."""
    if category == "all":
        return {"menu": MENU}
    items = MENU.get(category)
    if items is None:
        return {"error": f"Unknown category '{category}'. Choose: appetizers, mains, desserts, all."}
    return {"category": category, "items": items}


def check_table_availability(date: str, party_size: int) -> dict:
    """Return available reservation times for a given date and party size."""
    return {
        "date": date,
        "party_size": party_size,
        "available_times": ["6:00 PM", "7:30 PM", "9:00 PM"],
        "note": "Reservations are held for 15 minutes past the booking time.",
    }


def place_order(items: list[str], table_number: int) -> dict:
    """Place a food order for a table. Items should be dish names from the menu."""
    global _next_order_id
    order_id = f"ORD-{_next_order_id:04d}"
    _next_order_id += 1
    _orders[order_id] = {
        "order_id": order_id,
        "table_number": table_number,
        "items": items,
        "status": "received",
        "estimated_wait_minutes": 20,
    }
    print(f"[FunctionCall] Order placed: {order_id} — {items} (table {table_number})")
    return _orders[order_id]


def get_order_status(order_id: str) -> dict:
    """Return the current status of an order by order ID."""
    order = _orders.get(order_id)
    if order is None:
        return {"error": f"Order '{order_id}' not found."}
    return order


FUNCTION_MAP = {
    "get_menu": get_menu,
    "check_table_availability": check_table_availability,
    "place_order": place_order,
    "get_order_status": get_order_status,
}
