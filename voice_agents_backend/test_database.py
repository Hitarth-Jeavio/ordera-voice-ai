import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import database as store
from restaurant_functions import place_order, get_order_status, check_table_availability


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, VOICE_DB_PATH=tmp + "/test.db"))
        store.initialize()
        token = store.current_user.set(store.identify("first"))
        self.addCleanup(store.current_user.reset, token)
        self.order = place_order(["Tiramisu", "Tiramisu"], 4)
        self.db = self.enterContext(store.transaction())

    def reject(self, statement):
        with self.assertRaises(sqlite3.IntegrityError, msg=statement):
            self.db.execute(statement)

    def test_schema(self):
        db = self.db
        self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        tables = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
        self.assertEqual(len(tables), 9)
        count = sum(len({row[0] for row in db.execute(f"PRAGMA foreign_key_list({t[0]})")}) for t in tables)
        self.assertEqual(count, 14)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_wrong_restaurant(self):
        db = self.db
        other_table = db.execute("SELECT id FROM restaurant_tables WHERE restaurant_id=2 LIMIT 1").fetchone()[0]
        other_item = db.execute("SELECT id FROM menu_items WHERE restaurant_id=2 LIMIT 1").fetchone()[0]
        self.reject(f"UPDATE orders SET table_id={other_table}")
        self.reject(f"UPDATE order_items SET menu_item_id={other_item}")
        self.reject(f"UPDATE order_items SET restaurant_id=2, menu_item_id={other_item}")
        self.reject(f"""INSERT INTO reservations(restaurant_id,user_id,table_id,party_size,reservation_time)
                    VALUES(1,1,{other_table},2,'2099-05-10 18:00:00')""")

    def test_constraints(self):
        self.reject("UPDATE order_items SET quantity=0")
        self.reject("UPDATE orders SET user_id=999")
        self.reject("UPDATE menu_items SET price_cents=-1")
        self.reject("UPDATE restaurant_tables SET capacity=0")
        self.reject("UPDATE restaurant_tables SET table_number=1")
        self.reject("UPDATE menu_items SET name='Tiramisu'")
        self.reject("INSERT INTO users(name,email) VALUES('x','x@test'),('y','X@test')")
        self.reject("INSERT INTO messages(session_id,role,content) VALUES(99,'user','hi')")

    def test_deletes(self):
        sid = store.start_session()
        store.log_message(sid, "assistant", "test")
        for table in ("restaurants", "users", "restaurant_tables", "menu_items"):
            self.reject(f"DELETE FROM {table}")
        for parent, child in [("orders","order_items"), ("sessions","messages")]:
            self.db.execute(f"DELETE FROM {parent}")
            self.assertEqual(self.db.execute(f"SELECT COUNT(*) FROM {child}").fetchone()[0], 0)

    def test_availability(self):
        with store.transaction() as db:
            db.execute("""INSERT INTO reservations(restaurant_id,user_id,table_id,party_size,reservation_time)
                          VALUES(1,1,9,8,'2099-05-10 18:00:00'),(1,1,10,8,'2099-05-10 18:00:00')""")
        self.assertEqual(check_table_availability("2099-05-10",8)["available_times"], ["7:30 PM","9:00 PM"])
        self.assertIn("6:00 PM",check_table_availability("2099-05-10",4)["available_times"])
        self.reject("""INSERT INTO reservations(restaurant_id,user_id,table_id,party_size,reservation_time)
                       VALUES(1,1,9,8,'2099-05-10 18:00:00')""")

    def test_persistence_and_scope(self):
        self.assertIn("error",place_order(["Tiramisu","Missing"],4))
        self.assertIn("error",place_order(["Tiramisu"],999))
        with store.transaction() as db:
            db.execute("UPDATE menu_items SET price_cents=100")
        store.initialize()
        self.assertEqual(get_order_status(self.order["order_id"])["total_cents"],58000)
        self.assertEqual(tuple(self.db.execute("SELECT quantity,unit_price_cents FROM order_items").fetchone()),(2,29000))
        self.assertEqual(self.db.execute("SELECT count(*) FROM orders").fetchone()[0],1)
        store.current_user.set(store.identify("second"))
        self.assertIn("error",get_order_status(self.order["order_id"]))
