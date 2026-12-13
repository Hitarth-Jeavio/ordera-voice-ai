import asyncio
import json
import os
import unittest
from unittest.mock import patch, AsyncMock

from fastapi.testclient import TestClient
import main


class FakeAgent:
    def __init__(self):
        self.queue = asyncio.Queue()

    async def send(self, data):
        if isinstance(data, bytes):
            await self.queue.put(data)
            return
        msg = json.loads(data)
        if msg["type"] == "Settings":
            assert msg["audio"]["input"]["sample_rate"] == 16000
            await self.queue.put('{"type":"SettingsApplied"}')
        elif msg["type"] == "InjectUserMessage":
            await self.queue.put(json.dumps({"type":"FunctionCallRequest","functions":[
                {"id":"1","name":"get_menu","arguments":json.dumps({"category":msg["content"]})}
            ]}))
        elif msg["type"] == "FunctionCallResponse":
            await self.queue.put(data)

    async def __aiter__(self):
        while True:
            yield await self.queue.get()

    async def close(self):
        pass


class Tests(unittest.TestCase):
    client = TestClient(main.app)

    def test_assets(self):
        for asset in ["","app.js","react.js","style.css","voice.js","recording.js","mic.js"]:
            self.assertEqual(self.client.get("/"+asset).status_code, 200)

    def test_auth(self):
        self.assertEqual(self.client.post("/auth",json={"access_token":" "}).status_code,401)
        self.assertEqual(self.client.post("/auth",json={"access_token":" demo "}).json()["access_token"],"demo")

    @patch.dict(os.environ, DEEPGRAM_API_KEY="")
    def test_missing_key(self):
        self.assertFalse(self.client.get("/health").json()["live"])
        with self.client.websocket_connect("/ws?token=test") as ws:
            self.assertEqual(ws.receive()["code"],4003)

    def test_demo(self):
        def ask(text):
            return self.client.post("/demo",json={"access_token":"demo","content":text}).json()["content"]
        self.assertIn("Salmon",ask("Show the menu"))
        self.assertIn("7:30",ask("Table for 2"))
        order = ask("Order tiramisu for table 4").split()[2]
        self.assertIn("received",ask("Status "+order))

    @patch.dict(os.environ, DEEPGRAM_API_KEY="test")
    def test_bridge(self):
        with patch.object(main.websockets,"connect",AsyncMock(return_value=FakeAgent())):
            with self.client.websocket_connect("/ws?token=test") as ws:
                self.assertEqual(ws.receive_json()["type"],"SettingsApplied")
                ws.send_bytes(bytes(640))
                self.assertEqual(ws.receive_bytes(),bytes(640))
                ws.send_json({"type":"InjectUserMessage","content":"desserts"})
                self.assertEqual(ws.receive_json()["type"],"FunctionCallRequest")
                self.assertIn("Tiramisu",ws.receive_json()["content"])
