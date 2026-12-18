import asyncio
import unittest
from contextlib import asynccontextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import relay

client = TestClient(relay.app)
headers = {"Authorization": "Bearer " + relay.TOKEN}


@patch.object(relay, "KEY", None)
class LocalTest(unittest.TestCase):
    def test_auth(self):
        self.assertEqual(client.get("/inbox").status_code, 401)
        self.assertEqual(client.post("/capture").status_code, 401)
        self.assertEqual(client.get("/inbox", headers=headers).status_code, 200)
        self.assertEqual(client.post("/capture", headers=headers).status_code, 503)
        with self.assertRaises(WebSocketDisconnect):
            with client.websocket_connect("/ws"):
                self.fail()

    def test_audio(self):
        with client.websocket_connect("/ws", headers=headers) as ws:
            self.assertEqual(ws.receive_json()["mode"], "Loopback")
            for data in (bytes(32000), b""):
                ws.send_json({"type":"activityStart"})
                ws.send_bytes(data)
                ws.send_json({"type":"activityEnd"})
                if data:
                    self.assertEqual(len(ws.receive_bytes()), 48000)
                else:
                    self.assertEqual(ws.receive_json()["type"], "empty_turn")
                self.assertEqual(ws.receive_json()["type"], "done")
            ws.send_json({"type":"sleep"})
            self.assertEqual(ws.receive()["code"], 1000)

    def test_out_of_turn(self):
        with client.websocket_connect("/ws", headers=headers) as ws:
            ws.receive_json()
            ws.send_bytes(b"12")
            self.assertEqual(ws.receive()["code"], 1008)


class LiveTest(unittest.IsolatedAsyncioTestCase):
    async def test_renew(self):
        from google.genai import types as t
        incoming = asyncio.Queue()
        outgoing = asyncio.Queue()
        replies = asyncio.Queue()
        calls = []
        handles = []

        class Fake:
            receive = lambda self: incoming.get()
            send_json = lambda self, value: outgoing.put(value)
            async def close(self):
                pass

        class Session:
            async def send_realtime_input(self, **kwargs):
                calls.extend(kwargs)
                if "activity_end" in kwargs:
                    await replies.put(t.LiveServerMessage(
                        session_resumption_update={"resumable":True,"new_handle":"next"},
                        go_away={"time_left":"2s"}, server_content={"turn_complete":True}))

            async def receive(self):
                yield await replies.get()

            @asynccontextmanager
            async def connect(self, model, config):
                self_disabled = config.realtime_input_config.automatic_activity_detection.disabled
                assert self_disabled
                handles.append(config.session_resumption.handle)
                yield self

        for frame in ('{"type":"activityStart"}', bytes(320), '{"type":"activityEnd"}', '{"type":"sleep"}'):
            await incoming.put({"type":"websocket.receive",
                                "bytes" if isinstance(frame,bytes) else "text":frame})
            if isinstance(frame,str) and "activityEnd" in frame:
                task = asyncio.create_task(relay.bridge(Fake(),Session()))
                for kind in ("ready","empty_turn","done","ready"):
                    self.assertEqual((await asyncio.wait_for(outgoing.get(),2))["type"],kind)
        await asyncio.wait_for(task,2)
        self.assertEqual(handles,[None,"next"])
        self.assertEqual(calls,["activity_start","audio","activity_end"])
