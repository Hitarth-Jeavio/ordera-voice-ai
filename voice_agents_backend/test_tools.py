import asyncio
import inspect
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import database as db
import main
import restaurant_functions as tools


class ToolTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, VOICE_DB_PATH=tmp + "/tools.db"))
        self.client = self.enterContext(TestClient(main.app))
        token = db.current_user.set(db.identify("alice"))
        self.addCleanup(db.current_user.reset, token)

    def test_all_configured_functions_via_deepgram_dispatch(self):
        configured = main.load_config()["agent"]["think"]["functions"]
        schemas = {f["name"]: f["parameters"] for f in configured}
        self.assertEqual(len(configured), 14)
        token = db.current_session.set(db.start_session())
        self.addCleanup(db.current_session.reset, token)
        self.assertEqual(schemas.keys(), tools.FUNCTION_MAP.keys())
        invoked = set()

        def call(name, **args):
            schema = schemas[name]
            self.assertTrue(set(schema["required"]) <= set(args) <= set(schema["properties"]))
            self.assertEqual(schema["properties"].keys(), inspect.signature(tools.FUNCTION_MAP[name]).parameters.keys())
            ws = AsyncMock()
            request = {"functions": [{"id":"test", "name":name, "arguments":json.dumps(args)}]}
            asyncio.run(main.handle_function_call_request(request, ws))
            result = json.loads(ws.send.call_args.args[0])
            self.assertEqual((result["type"],result["name"],result["id"]), ("FunctionCallResponse",name,"test"))
            data = json.loads(result["content"])
            self.assertNotIn("error",data)
            invoked.add(name)
            return data

        self.assertEqual(len(call("list_restaurants")["restaurants"]),6)
        self.assertEqual(call("search_restaurants",query="Italian")["restaurants"][0]["name"],"Oliva Courtyard")
        self.assertEqual(call("get_restaurant_info",restaurant_id=2)["cuisine"],"North Indian")
        self.assertEqual(call("select_restaurant",restaurant_id=2)["name"],"Kesar Angan")
        self.assertIn("Gulab Jamun",str(call("get_menu",category="desserts")))
        call("select_restaurant",restaurant_id=1)
        self.assertIn("desserts",call("get_menu",category="all")["menu"])
        self.assertEqual(call("get_menu",category="desserts")["items"][0]["name"],"Vanilla Ice Cream")
        party = dict(date="tomorrow",party_size=4)
        self.assertIn("7:30 PM",call("check_table_availability",**party)["available_times"])
        rid = call("book_table",time="19:30",**party)["reservation_id"]
        self.assertEqual(call("cancel_reservation",reservation_id=rid)["status"],"cancelled")
        oid = call("place_order",items=["Tiramisu"],order_type="dine_in",table_number=4)["order_id"]
        self.assertEqual(call("get_order_status",order_id=oid)["total_cents"],29000)
        amended = call("modify_order",order_id=oid,items=["Calamari","Calamari","Bruschetta"])
        self.assertEqual(amended["total_cents"],100000)
        self.assertEqual(call("get_order_history")["orders"],[amended])
        bill = call("get_bill",order_id=oid)
        self.assertEqual(bill["currency"], "INR")
        self.assertEqual(bill["items"][0]["quantity"],2)
        self.assertEqual(sum(i["subtotal_cents"] for i in bill["items"]),100000)
        self.assertEqual(call("cancel_order",order_id=oid)["status"],"cancelled")
        self.assertEqual(call("get_bill",order_id=oid)["total_cents"],0)
        self.assertEqual(invoked,set(schemas))

    def test_guest_isolation_and_invalid_updates(self):
        oid = tools.place_order(["Bruschetta"],1)["order_id"]
        rid = tools.book_table("tomorrow","18:00",2)["reservation_id"]
        for items in ([],["unknown"],["Tiramisu","invalid"]):
            self.assertIn("error", tools.modify_order(oid,items))
        self.assertEqual(tools.get_bill(oid)["total_cents"],22000)
        token = db.current_user.set(db.identify("bob"))
        self.assertEqual(tools.get_order_history()["orders"],[])
        for result in (tools.get_order_status(oid),tools.get_bill(oid),tools.cancel_order(oid),
                       tools.modify_order(oid,["Calamari"]),tools.cancel_reservation(rid)):
            self.assertIn("error",result)
        db.current_user.reset(token)
        self.assertEqual(tools.cancel_order(oid)["status"],"cancelled")
        self.assertIn("error",tools.modify_order(oid,["Tiramisu"]))
        self.assertIn("error",tools.cancel_order(oid))
        self.assertIn("error",tools.book_table("tomorrow","18:00",2))
        self.assertIn("error",tools.book_table("tomorrow","18:15",2))
        self.assertIn("error",tools.book_table("2001-01-01","18:00",2))
        self.assertIn("error",tools.book_table("tomorrow","19:30",9))

    def test_concurrent_booking_and_reopening(self):
        guests = [db.identify(str(i)) for i in range(4)]
        def book(uid):
            db.current_user.set(uid)
            return uid,tools.book_table("tomorrow","21:00",8)
        with ThreadPoolExecutor(max_workers=4) as pool:
            booked = [(uid,r["reservation_id"]) for uid,r in pool.map(book,guests) if "reservation_id" in r]
        self.assertEqual(len(booked),2)
        self.assertNotIn("9:00 PM",tools.check_table_availability("tomorrow",8)["available_times"])
        db.current_user.set(booked[0][0])
        tools.cancel_reservation(booked[0][1])
        self.assertIn("9:00 PM",tools.check_table_availability("tomorrow",8)["available_times"])

    def test_duplicate_order_is_not_placed_twice(self):
        db.current_user.set(db.identify("dup"))
        first = tools.place_order(["Tiramisu"], table_number=4)
        again = tools.place_order(["Tiramisu"], table_number=4)
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["order_id"], first["order_id"])
        different = tools.place_order(["Tiramisu", "Tiramisu"], table_number=4)
        self.assertNotEqual(different["order_id"], first["order_id"])

    def test_demo_commands(self):
        def ask(text):
            return self.client.post("/demo",json={"access_token":"test","content":text}).json()["content"]
        self.assertIn("RES-0001 confirmed",ask("Book table for 4 tomorrow at 19:30"))
        self.assertIn("cancelled",ask("Cancel RES-0001"))
        self.assertIn("ORD-0001",ask("Order 2 tiramisu for table 4"))
        self.assertIn("₹800.00",ask("Modify ORD-0001 to 2 tiramisu and bruschetta"))
        self.assertIn("ORD-0001",ask("Order history"))
        self.assertIn("₹800.00",ask("Bill ORD-0001"))
        self.assertIn("cancelled",ask("Cancel ORD-0001"))
        self.assertIn("cancelled",ask("Status ORD-0001"))

    def test_empty_database_restart(self):
        with db.transaction() as con:
            for table in ("users","restaurant_tables","menu_items","restaurants"):
                con.execute(f"DELETE FROM {table}")
        db.initialize()
        db.initialize()
        self.assertEqual(len(tools.get_menu("all")["menu"]),3)
        with db.transaction() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0],6)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0],78)
            for table in ("users","orders","order_items","reservations","sessions","messages"):
                self.assertEqual(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM restaurant_tables").fetchone()[0],70)
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_two_sessions_same_guest(self):
        first, second = db.start_session(), db.start_session()
        token = db.current_session.set(first)
        self.addCleanup(db.current_session.reset, token)
        self.assertTrue(tools.select_restaurant(2)["selected"])
        self.assertIn("error",tools.select_restaurant(999))
        self.assertEqual(db.selected_restaurant()["id"],2)
        self.assertTrue(tools.check_table_availability("tomorrow",10)["available_times"])
        rid = tools.book_table("tomorrow","18:00",10)["reservation_id"]
        oid = tools.place_order(["Paneer Tikka"],18)["order_id"]
        self.assertEqual(tools.get_bill(oid)["total_cents"],28000)
        db.current_session.set(second)
        self.assertEqual(db.selected_restaurant()["id"],1)
        self.assertFalse(tools.check_table_availability("tomorrow",10)["available_times"])
        self.assertEqual(tools.get_order_history()["orders"],[])
        self.assertIn("error", tools.place_order(["Paneer Tikka"],1))
        for result in (tools.get_order_status(oid), tools.get_bill(oid), tools.modify_order(oid,["Tiramisu"]),
                       tools.cancel_order(oid),tools.cancel_reservation(rid)):
            self.assertIn("error", result)
        db.current_session.set(first)
        self.assertEqual(tools.get_order_history()["orders"][0]["order_id"],oid)
        self.assertEqual(tools.cancel_reservation(rid)["status"],"cancelled")
        self.assertEqual(tools.cancel_order(oid)["status"],"cancelled")

    def test_discovery_and_demo_selection(self):
        def ask(content, rid=None):
            return self.client.post("/demo",json=dict(content=content,restaurant_id=rid,access_token="demo")).json()
        self.assertIn("Curry Leaf Tiffin",ask("List restaurants")["content"])
        self.assertIn("Kesar Angan",ask("Search Indian")["content"])
        self.assertIn("Bodakdev",ask("Info Oliva Courtyard")["content"])
        rid = ask("Select Kesar Angan")["restaurant_id"]
        self.assertEqual(rid,2)
        self.assertIn("Paneer Tikka",ask("Show the menu",rid)["content"])
        self.assertEqual(ask("Info 1",rid)["restaurant_id"],2)
        self.assertEqual(ask("Select Indian",rid)["restaurant_id"],2)
        self.assertEqual(len(tools.search_restaurants("Navrangpura")["restaurants"]),1)
        with db.transaction() as con:
            con.execute("UPDATE restaurants SET is_active=0 WHERE id=3")
        self.assertEqual(tools.search_restaurants("Navrangpura")["restaurants"],[])
        self.assertIn("error",tools.get_restaurant_info(3))
        self.assertIn("error",tools.select_restaurant(3))

    def test_v1_upgrade(self):
        with db.transaction() as con:
            con.execute("ALTER TABLE restaurants DROP COLUMN cuisine")
            con.execute("PRAGMA user_version=1")
        db.initialize()
        db.initialize()
        self.assertEqual(len(tools.list_restaurants()["restaurants"]),6)
        self.assertEqual(tools.get_restaurant_info(2)["cuisine"],"North Indian")
        with db.transaction() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM users").fetchone()[0],1)
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0],3)

    def test_offsite_orders(self):
        for kind, args in [("takeaway",{}),("delivery",{"delivery_address":" 12 Demo Road "})]:
            placed = tools.place_order(["Tiramisu"],order_type=kind,**args)
            oid = placed["order_id"]
            self.assertIsNone(placed["table_number"])
            self.assertEqual(tools.get_order_status(oid)["order_type"],kind)
            self.assertEqual(tools.modify_order(oid,["Bruschetta"])["order_type"],kind)
            self.assertEqual(tools.get_order_history()["orders"][0]["order_id"],oid)
            self.assertEqual(tools.get_bill(oid)["total_cents"],22000)
            self.assertEqual(tools.cancel_order(oid)["status"],"cancelled")
        with db.transaction() as con:
            self.assertEqual([r[0] for r in con.execute("SELECT delivery_address FROM orders ORDER BY id")],
                             [None,"12 Demo Road"])

    def test_reject_inconsistent_orders(self):
        for args in [{},dict(order_type="delivery"),dict(order_type="delivery",delivery_address=" "),
                     dict(order_type="delivery",delivery_address="1 Demo",table_number=1),
                     dict(order_type="takeaway",table_number=4),dict(order_type="takeaway",reservation_id="RES-1"),
                     dict(order_type="takeaway",delivery_address="1 Demo"),dict(order_type="other"),
                     dict(table_number=1,delivery_address="1 Demo")]:
            self.assertIn("error",tools.place_order(["Tiramisu"],**args))
        with db.transaction() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM orders").fetchone()[0],0)

    def test_reservation_link(self):
        rid = tools.book_table("tomorrow","19:30",2)["reservation_id"]
        token = db.current_user.set(db.identify("second"))
        self.assertIn("error",tools.place_order(["Tiramisu"],reservation_id=rid))
        db.current_user.reset(token)
        self.assertIn("error",tools.place_order(["Tiramisu"],table_number=8,reservation_id=rid))
        order = tools.place_order(["Tiramisu"],reservation_id=rid)
        self.assertEqual(order["reservation_id"],rid)
        self.assertEqual(order["table_number"],1)
        tools.cancel_reservation(rid)
        self.assertIn("error",tools.place_order(["Tiramisu"],reservation_id=rid))

    def test_demo_fulfillment(self):
        def ask(text):
            return self.client.post("/demo",json={"access_token":"test","content":text}).json()["content"]
        self.assertIn("for takeaway",ask("Order 2 tiramisu for takeaway"))
        self.assertIn("for delivery",ask("Order tiramisu for delivery to 12 Demo Road"))
        self.assertIn("RES-0001",ask("Book table for 2 tomorrow at 19:30"))
        self.assertIn("for table 1",ask("Order tiramisu for RES-0001"))
