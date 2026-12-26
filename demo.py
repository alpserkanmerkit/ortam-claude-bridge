"""Show the bridge catching a device that reports success without doing the work.

Run: python demo.py   (no hardware, no network, a few seconds)
"""
import json
import threading

import ortam_bridge as bridge
from fake_device import TOKEN, Room, make_server


def run(title, **room_options):
    server = make_server(Room(**room_options))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    environment = {"ORTAM_URL": f"http://127.0.0.1:{server.server_port}", "ORTAM_TOKEN": TOKEN,
                   "ORTAM_ALLOW_CONTROL": "1", "ORTAM_SETTLE_S": "0.2"}
    answer = bridge.call_tool({"name": "set_light", "arguments": {"brightness": 120}}, environment)
    result = json.loads(answer["content"][0]["text"])
    server.shutdown()
    server.server_close()
    print(f"{title}\n  device says : {result['device_says']}\n  light sensor: {result['lux_before']} -> "
          f"{result['lux_after']} lux\n  verdict     : {result['verdict']} ({result['reason']})\n")


if __name__ == "__main__":
    run("Working light")
    run("Simulated fault", broken_strip=True)
