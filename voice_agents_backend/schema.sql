CREATE TABLE restaurants (
 id INTEGER PRIMARY KEY,
 name TEXT NOT NULL,
 cuisine TEXT NOT NULL DEFAULT '',
 address TEXT NOT NULL,
 phone TEXT NOT NULL,
 email TEXT,
 opening_time TIME NOT NULL,
 closing_time TIME NOT NULL,
 is_active BOOLEAN NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE users (
 id INTEGER PRIMARY KEY,
 name TEXT NOT NULL,
 email TEXT COLLATE NOCASE UNIQUE,
 password_hash TEXT,
 token_digest TEXT UNIQUE,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE restaurant_tables (
 id INTEGER PRIMARY KEY,
 restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
 table_number INTEGER NOT NULL CHECK(typeof(table_number)='integer' AND table_number > 0),
 capacity INTEGER NOT NULL CHECK(typeof(capacity)='integer' AND capacity > 0),
 is_active BOOLEAN NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
 UNIQUE(restaurant_id, table_number),
 UNIQUE(restaurant_id, id)
);

CREATE TABLE menu_items (
 id INTEGER PRIMARY KEY,
 restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
 name TEXT NOT NULL COLLATE NOCASE,
 category TEXT NOT NULL,
 description TEXT NOT NULL,
 price_cents INTEGER NOT NULL CHECK(typeof(price_cents)='integer' AND price_cents >= 0),
 is_available BOOLEAN NOT NULL DEFAULT 1 CHECK(is_available IN (0,1)),
 UNIQUE(restaurant_id, name),
 UNIQUE(restaurant_id, id)
);

CREATE TABLE orders (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
 table_id INTEGER,
 order_type TEXT NOT NULL DEFAULT 'dine_in' CHECK(order_type IN ('dine_in','takeaway','delivery')),
 reservation_id INTEGER,
 delivery_address TEXT,
 status TEXT NOT NULL DEFAULT 'received',
 total_cents INTEGER NOT NULL CHECK(typeof(total_cents)='integer' AND total_cents >= 0),
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(restaurant_id, id),
 CHECK(
    (order_type='dine_in' AND table_id IS NOT NULL AND delivery_address IS NULL)
 OR (order_type='takeaway' AND table_id IS NULL AND reservation_id IS NULL AND delivery_address IS NULL)
 OR (order_type='delivery' AND table_id IS NULL AND reservation_id IS NULL
     AND delivery_address IS NOT NULL AND length(trim(delivery_address)) BETWEEN 1 AND 500)
 ),
 FOREIGN KEY(restaurant_id, user_id, table_id, reservation_id)
    REFERENCES reservations(restaurant_id, user_id, table_id, id) ON DELETE RESTRICT,
 FOREIGN KEY(restaurant_id, table_id) REFERENCES restaurant_tables(restaurant_id, id) ON DELETE RESTRICT
);

CREATE TABLE order_items (
 id INTEGER PRIMARY KEY,
 restaurant_id INTEGER NOT NULL,
 order_id INTEGER NOT NULL,
 menu_item_id INTEGER NOT NULL,
 quantity INTEGER NOT NULL CHECK(typeof(quantity)='integer' AND quantity > 0),
 unit_price_cents INTEGER NOT NULL CHECK(typeof(unit_price_cents)='integer' AND unit_price_cents >= 0),
 FOREIGN KEY(restaurant_id, order_id) REFERENCES orders(restaurant_id, id) ON DELETE CASCADE,
 FOREIGN KEY(restaurant_id, menu_item_id) REFERENCES menu_items(restaurant_id, id) ON DELETE RESTRICT
);

CREATE TABLE reservations (
 id INTEGER PRIMARY KEY,
 restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
 table_id INTEGER NOT NULL,
 party_size INTEGER NOT NULL CHECK(typeof(party_size)='integer' AND party_size > 0),
 reservation_time DATETIME NOT NULL,
 status TEXT NOT NULL DEFAULT 'confirmed' CHECK(status IN ('confirmed','cancelled','completed')),
 FOREIGN KEY(restaurant_id, table_id) REFERENCES restaurant_tables(restaurant_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX reservation_order_key ON reservations(restaurant_id,user_id,table_id,id);
CREATE UNIQUE INDEX active_slot ON reservations(table_id, reservation_time) WHERE status='confirmed';

CREATE TABLE sessions (
 id INTEGER PRIMARY KEY,
 restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
 started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 ended_at DATETIME
);

CREATE TABLE messages (
 id INTEGER PRIMARY KEY,
 session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
 role TEXT NOT NULL CHECK(role IN ('user','assistant')),
 content TEXT NOT NULL,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX messages_session ON messages(session_id);
CREATE INDEX orders_user ON orders(user_id);
CREATE INDEX items_order ON order_items(order_id);
CREATE INDEX items_menu ON order_items(menu_item_id);
CREATE INDEX reservations_user ON reservations(user_id);
CREATE INDEX sessions_user ON sessions(user_id);
