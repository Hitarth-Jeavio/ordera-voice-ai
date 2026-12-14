# Ordera API

See the [project guide](../README.md) for setup and testing. The server serves React at /, validates demo tokens at POST /auth and reports live mode at GET /health. POST /demo handles sample restaurant commands. The /ws bridge uses 16 kHz mono signed PCM16 input and 24 kHz mono signed PCM16 output with JSON control messages. Keep config.json and the frontend audio settings in sync.

## SQLite and ORM

The app opens a connection per transaction and enables foreign keys on every connection. The schema in schema.sql is applied once with PRAGMA user_version=3. The restaurant and menu are seeded at initial creation and on startup if the restaurant list is empty. New sessions default to the first active restaurant by ID. Select a restaurant by name to change it. Live selections persist for the WebSocket session, including upstream reconnects. The demo sends the selected restaurant_id with subsequent messages in the same tab. The menu.json catalog lists each cuisine. Fields ending in _cents store paise, with 100 paise per rupee. Phone numbers and addresses are demo placeholders. Table numbers and menu names are unique per restaurant. Orders and reservations use composite foreign keys for dining tables. Order lines carry restaurant_id so both the order and menu item must belong to that restaurant.

The 14 tools use Python sqlite3 directly. Availability uses server-local time, three fixed 90-minute dinner slots and confirmed reservations. Store reservation times as YYYY-MM-DD HH:MM:SS in local time. Guest identities do not require an email or password.

Optional SQLAlchemy 2 mappings reflect the same tables. From this directory with the project environment active, run

```sh
python -m pip install -r requirements.txt
python - <<'PY'
from models import SessionLocal, Restaurant
with SessionLocal() as session:
    restaurant = session.get(Restaurant, 1)
    print(restaurant.name, [item.name for item in restaurant.menu_items])
PY
```

Composite table and menu relationships are read-only views. Set table_id and menu_item_id explicitly when writing rows. Do not use create_all to bootstrap the schema.

## Restaurant tools

Deepgram uses the prompt and function definitions in config.json. The local text demo accepts the commands below. Use the IDs the app returns. In demo mode commands take effect immediately. Live mode asks the agent to confirm changes first.

| Function | Demo command |
| --- | --- |
| list_restaurants | List restaurants |
| search_restaurants | Search Indian |
| get_restaurant_info | Info Kesar Angan |
| select_restaurant | Select Oliva Courtyard |
| get_menu | Show the menu |
| check_table_availability | Table for 4 tomorrow |
| book_table | Book table for 4 tomorrow at 19:30 |
| cancel_reservation | Cancel RES-0001 |
| place_order | Order 2 tiramisu for table 4 |
| get_order_status | Status ORD-0001 |
| modify_order | Modify ORD-0001 to 2 tiramisu and bruschetta |
| get_order_history | Order history |
| get_bill | Bill ORD-0001 |
| cancel_order | Cancel ORD-0001 |

### Order types

Use the same place_order tool for all three types. Walk-in dine-in needs a table number. A confirmed, unexpired reservation for this guest and restaurant can supply the table instead. Omitting order_type in older Python calls still means dine-in. The voice tool requires order_type.

| Type | Example demo command |
| --- | --- |
| dine_in | Order tiramisu for RES-0001 |
| takeaway | Order 2 tiramisu for takeaway |
| delivery | Order tiramisu for delivery to 12 Demo Road, Ahmedabad |

Delivery addresses are stored locally in plaintext and may also appear in transcripts. Use fictitious addresses in the demo. No courier or payment service is connected. Existing orders migrate to dine-in automatically.

Modifications replace the complete item list. Retained dishes keep their original unit price. Only received orders can be edited or cancelled. History shows up to ten recent orders per guest. Bills show the item total in INR without extra fees or payment processing. A cancelled order has a zero balance. Booking uses the smallest available table that fits the party. Only future confirmed reservations can be cancelled.
