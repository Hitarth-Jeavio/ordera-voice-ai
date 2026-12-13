"""Limited text commands for trying the restaurant tools without Deepgram."""
import re
from restaurant_functions import get_menu, place_order, get_order_status, check_table_availability


def reply(text):
    text = text.lower()
    order = re.search(r'ord[- ]?(\d+)', text)
    if order:
        result = get_order_status("ORD-" + order[1].zfill(4))
        if "error" in result:
            return result["error"]
        return f'{result["order_id"]} is {result["status"]}. Estimated wait: {result["estimated_wait_minutes"]} minutes.'
    menu = get_menu("all")["menu"]
    dishes = [item for group in menu.values() for item in group]
    if re.search(r'\b(order|bring|get me)\b', text):
        table = re.search(r'table\s*(\d+)', text)
        items = [dish["name"] for dish in dishes if dish["name"].lower() in text]
        if not items or not table or int(table[1]) == 0:
            return "Use a full menu name and table number, like “Order grilled salmon for table 4”."
        result = place_order(items, int(table[1]))
        return f'Demo order {result["order_id"]} received for table {table[1]}: {", ".join(items)}. Estimated wait: 20 minutes.'
    if any(word in text for word in ("table", "reserv", "availab")):
        party = re.search(r'for (\d+)', text)
        times = check_table_availability("today", int(party[1]) if party else 2)
        return "Today's available times are " + ", ".join(times["available_times"]) + ". No reservation has been made."
    category = next((key for key in menu if key.rstrip("s") in text), None)
    matches = [d for d in dishes if d["name"].lower() in text]
    if category or matches or any(word in text for word in ("menu", "food", "dish")):
        return "\n".join(f'{d["name"]} · {d["price"]} — {d["description"]}' for d in (menu[category] if category else matches or dishes))
    return "Try “Show the menu”, “Table for 2”, “Order tiramisu for table 4” or “Status ORD-0001”."
