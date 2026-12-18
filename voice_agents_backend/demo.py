"""Limited text commands for trying all fourteen tools without Deepgram."""
import re
import restaurant_functions as tools


def money(cents):
    return f"₹{cents / 100:.2f}"


def describe(result):
    if "error" in result:
        return result["error"]
    if "reservation_id" in result and "order_id" not in result:
        return f'{result["reservation_id"]} {result["status"]}.'
    if "currency" in result:
        lines = [f'{i["quantity"]} × {i["name"]}: {money(i["subtotal_cents"])}' for i in result["items"]]
        return "\n".join([result["order_id"] + " · " + result["status"], *lines,
                          "Total: " + money(result["total_cents"])])
    if "items" not in result:
        return f'{result["order_id"]} {result["status"]}.'
    wait = " Estimated wait: 20 minutes." if "estimated_wait_minutes" in result else ""
    total = 0 if result["status"] == "cancelled" else result["total_cents"]
    destination = (f'table {result["table_number"]}' if result["order_type"] == "dine_in"
                   else result["order_type"])
    return (f'Demo order {result["order_id"]} {result["status"]} for {destination}: '
            f'{", ".join(result["items"])}. {money(total)}.{wait}')


def parse_items(text):
    parts = re.split(r'\s*(?:,|\band\b)\s*', text.strip())
    items = []
    for part in parts:
        match = re.fullmatch(r'(?:(\d{1,3})\s+)?([a-z][a-z ]*)', part.strip())
        if not match or match[1] and not 1 <= int(match[1]) <= 100:
            return []
        items.extend([match[2]] * int(match[1] or 1))
    return items


def reply(text):
    original = text.strip().rstrip(".?!")
    text = original.lower()
    command = re.fullmatch(r"(search|select|info|choose) (?:restaurants? )?(.+)", text)
    if command or text in ("restaurants", "list restaurants", "show restaurants"):
        if command:
            action, query = command.groups()
            if query.isdecimal() and len(query) < 19:
                matches = [r for r in tools.list_restaurants()["restaurants"] if r["restaurant_id"] == int(query)]
            else:
                matches = tools.search_restaurants(query).get("restaurants", [])
        else:
            action = "list"
            matches = tools.list_restaurants()["restaurants"]
        if not matches:
            return "No matching restaurant. Try “List restaurants”."
        if len(matches) == 1 and action in ("select", "choose", "info"):
            rid = matches[0]["restaurant_id"]
            if action == "info":
                info = tools.get_restaurant_info(rid)
                if "error" in info:
                    return info["error"]
                return (f'{info["name"]} · {info["cuisine"]} · {info["address"]}. '
                        f'{info["opening_time"][:5]}–{info["closing_time"][:5]}. '
                        f'Demo contacts: {info["phone"]}, {info["email"]}.')
            result = tools.select_restaurant(rid)
            if "error" in result:
                return result["error"]
            return f'Selected {result["name"]}.'
        return "\n".join(f'{r["restaurant_id"]}. {r["name"]} · {r["cuisine"]} · {r["address"]}'
                         for r in matches) + "\nChoose with “Select” followed by the restaurant name."
    if text in ("history", "order history", "my orders", "show my orders"):
        orders = tools.get_order_history()["orders"]
        return "\n".join(map(describe, orders)) or "No orders yet."
    cancel = re.fullmatch(r'cancel (?:reservation )?res[- ]?(\d+)', text)
    if cancel:
        return describe(tools.cancel_reservation("RES-" + cancel[1].zfill(4)))
    order = re.search(r'ord[- ]?(\d+)', text)
    if order:
        oid = "ORD-" + order[1].zfill(4)
        if re.fullmatch(r'cancel (?:order )?ord[- ]?\d+', text):
            return describe(tools.cancel_order(oid))
        if text.startswith("modify "):
            items = re.fullmatch(r'modify ord[- ]?\d+ to (.+)', text)
            if not items:
                return "Use “Modify ORD-0001 to 2 vanilla ice cream and bruschetta” with the complete list."
            return describe(tools.modify_order(oid, parse_items(items[1])))
        return describe(tools.get_bill(oid) if "bill" in text else tools.get_order_status(oid))
    if text.startswith(("cancel", "modify", "bill", "status")):
        return "Please include the order or reservation ID."
    if re.search(r'\b(order|bring|get me)\b', text):
        match = re.fullmatch(r'(?:please )?(?:order|bring|get me) (.+?) (?:for )?'
                             r'(table \d{1,4}|res-\d+|takeaway|pickup|delivery to .+)', original, re.I)
        if not match:
            return "Specify a table, RES ID, takeaway or delivery to an address."
        items = parse_items(match[1].lower())
        target = match[2].lower()
        if target.startswith("table "):
            return describe(tools.place_order(items, table_number=int(target.split()[1])))
        if target.startswith("res-"):
            return describe(tools.place_order(items, reservation_id=target))
        if target.startswith("delivery to "):
            return describe(tools.place_order(items, order_type="delivery", delivery_address=match[2][12:]))
        return describe(tools.place_order(items, order_type="takeaway"))
    if text.startswith(("book", "reserve")):
        match = re.fullmatch(r'(?:book|reserve) (?:a )?table for (\d{1,3}) (\S+) at (.+)', text)
        if not match:
            return "Try “Book table for 2 tomorrow at 19:30”."
        result = tools.book_table(match[2], match[3], int(match[1]))
        if "error" in result:
            return result["error"]
        return f'{describe(result)} Party of {result["party_size"]} on {result["date"]} at {result["time"]}.'
    if any(word in text for word in ("table", "reserv", "availab")):
        party = re.search(r'for (\d{1,3})\b', text)
        date = re.search(r'\b(tomorrow|today|\d{4}-\d\d-\d\d|[a-z]+day)\b', text)
        day = date[1] if date else "today"
        times = tools.check_table_availability(day, int(party[1]) if party else 2)
        if "error" in times:
            return times["error"]
        if not times["available_times"]:
            return f"No slots available {day} for that party size."
        return f"Available times {day} are " + ", ".join(times["available_times"]) + ". No reservation has been made."
    menu = tools.get_menu("all")["menu"]
    dishes = [item for group in menu.values() for item in group]
    category = next((key for key in menu if key.rstrip("s") in text), None)
    matches = [d for d in dishes if d["name"].lower() in text]
    if category or matches or any(word in text for word in ("menu", "food", "dish")):
        return "\n".join(f'{d["name"]} · {d["price"]} — {d["description"]}' for d in (menu[category] if category else matches or dishes))
    return "Try “Show the menu”, “Table for 2”, “Order vanilla ice cream for table 4” or “Order history”."
