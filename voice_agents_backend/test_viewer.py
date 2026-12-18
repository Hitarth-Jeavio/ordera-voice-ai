import os
import tempfile
import unittest
from unittest.mock import patch

import httpx
import database
import main
import viewer


class ViewerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, VOICE_DB_PATH=tmp + "/test.db"))
        database.initialize()
        database.identify("test")

    async def test_browser(self):
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            with database.transaction() as db:
                before = list(db.iterdump())
            for url in ("/database", "/database.js", "/database.css"):
                self.assertEqual((await client.get(url)).status_code, 200)
            for table in viewer.TABLES:
                response = await client.get("/api/database/" + table)
                self.assertEqual(response.headers["cache-control"], "no-store")
                data = response.json()
                self.assertEqual(data["table"], table)
                self.assertEqual(data["counts"][table], len(data["rows"]))
                self.assertEqual(data["counts"]["menu_items"],78)
                self.assertNotIn("password_hash",data["columns"])
                self.assertNotIn("token_digest",data["columns"])
            self.assertEqual((await client.get("/api/database/sqlite_master")).status_code,404)
            self.assertEqual((await client.post("/api/database/orders")).status_code,405)
            self.assertEqual((await client.get("/api/database/users",headers={"host":"other.example"})).status_code,403)
            with database.transaction() as db:
                self.assertEqual(before, list(db.iterdump()))

    async def test_remote_denied(self):
        transport = httpx.ASGITransport(app=main.app, client=("192.0.2.10",1234))
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            for path in ("/database","/api/database/messages"):
                self.assertEqual((await client.get(path)).status_code,403)
