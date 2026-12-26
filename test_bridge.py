"""Run: python -m unittest -v"""
import json
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path

import ortam_bridge as bridge
from fake_device import TOKEN, Room, make_server


class BridgeTest(unittest.TestCase):
    def start(self, **room_options):
        self.room = Room(**room_options)
        server = make_server(self.room)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.env = {"ORTAM_URL": f"http://127.0.0.1:{server.server_port}", "ORTAM_TOKEN": TOKEN,
                    "ORTAM_ALLOW_CONTROL": "1", "ORTAM_SETTLE_S": "0"}

    def call(self, name, **arguments):
        result = bridge.call_tool({"name": name, "arguments": arguments}, self.env)
        text = result["content"][0]["text"]
        return text if result["isError"] else json.loads(text)

    def test_reads_the_room(self):
        self.start()
        room = self.call("read_room")
        self.assertEqual((room["temperature_c"], room["light_lux"]), (22.4, 4.0))

    def test_light_on_and_off_are_confirmed_by_the_sensor(self):
        self.start()
        self.assertEqual(self.call("set_light")["verdict"], "confirmed")
        self.assertEqual(self.call("light_off")["verdict"], "confirmed")

    def test_broken_strip_is_caught_although_the_device_says_on(self):
        self.start(broken_strip=True)
        result = self.call("set_light")
        self.assertEqual(result["device_says"], "manuel")
        self.assertEqual(result["verdict"], "not_confirmed")

    def test_daylight_and_repeated_commands_are_inconclusive(self):
        self.start(broken_strip=True, ambient_lux=900.0)
        self.assertEqual(self.call("set_light")["verdict"], "inconclusive")
        self.start()
        self.call("set_light")
        self.assertEqual(self.call("set_light")["verdict"], "inconclusive")

    def test_read_only_by_default(self):
        self.start()
        del self.env["ORTAM_ALLOW_CONTROL"]
        self.assertEqual(list(bridge.available(self.env)), ["read_room"])
        self.assertIn("read-only", self.call("set_light"))
        self.assertEqual(self.room.posts, [])

    def test_bad_values_never_reach_the_device(self):
        self.start()
        for bad in ({"brightness": 161}, {"r": -1}, {"g": "255"}, {"b": True}, {"r": 0, "g": 0, "b": 0}):
            self.assertIn("Error", self.call("set_light", **bad))
        self.assertEqual(self.room.posts, [])

    def test_wrong_token_is_reported_without_showing_it(self):
        self.start()
        self.env["ORTAM_TOKEN"] = "wrong-value"
        answer = self.call("read_room")
        self.assertIn("rejected the token", answer)
        self.assertNotIn("wrong-value", answer)

    def test_token_is_only_sent_to_the_local_network(self):
        for url in ("http://8.8.8.8", "https://192.168.1.5", "http://example.com", ""):
            with self.assertRaises(bridge.BridgeError):
                bridge.check_url(url)
        self.assertEqual(bridge.check_url("http://192.168.1.5"), "http://192.168.1.5:80")
        self.assertEqual(bridge.check_url("http://8.8.8.8\\@192.168.1.5:81/x"), "http://192.168.1.5:81")

    def test_full_conversation_over_stdio(self):
        self.start()
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "read_room"}},
            {"jsonrpc": "2.0", "id": 4, "method": "nope"},
        ]
        done = subprocess.run([sys.executable, str(Path(bridge.__file__))], text=True, capture_output=True, timeout=20,
                              input="\n".join(map(json.dumps, messages)) + "\nnot json\n",
                              env={**os.environ, **self.env})
        answers = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual([answer["id"] for answer in answers], [1, 2, 3, 4, None])
        self.assertEqual(len(answers[1]["result"]["tools"]), 3)
        self.assertFalse(answers[2]["result"]["isError"])
        self.assertEqual(done.stderr, "")


if __name__ == "__main__":
    unittest.main()
