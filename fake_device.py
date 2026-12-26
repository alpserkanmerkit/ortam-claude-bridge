"""A stand-in for the Ortam Aurora web API, so the bridge can be tried without hardware.

  python fake_device.py                 a healthy device
  python fake_device.py --broken-strip  the device says "on", but the strip gives no light

Endpoints and field names follow firmware/ortam_aurora/ortam_aurora.ino.
"""
import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "demo-token-not-a-secret"


class Room:
    def __init__(self, broken_strip=False, ambient_lux=4.0):
        self.broken_strip, self.ambient_lux = broken_strip, ambient_lux
        self.mode, self.colour, self.brightness = "off", (0, 0, 0), 0
        self.posts = []

    def lux(self):
        if self.mode == "off" or self.broken_strip:
            return self.ambient_lux
        return round(self.ambient_lux + sum(self.colour) / 765 * self.brightness * 0.6, 1)

    def sensors(self):
        return {"sicaklik": 22.4, "nem": 46.0, "luks": self.lux(), "eco2": 612, "tvoc": 38, "mic": 7,
                "led_modu": self.mode, "dht_hata": False, "sgp30_hazir": True, "saat": "23:41:08",
                "alarm_aktif": True, "alarm_saati": "07:54"}


def make_server(room, port=0):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            if self.headers.get("Authorization") == f"Bearer {TOKEN}":
                return True
            self.reply(401, {"hata": "yetkisiz"})
            return False

        def do_GET(self):
            if self.allowed():
                self.reply(200, room.sensors()) if self.path == "/api/sensors" else self.reply(404, {})

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            if not self.allowed():
                return
            room.posts.append(self.path)
            form = {key: int(values[0]) for key, values in urllib.parse.parse_qs(body).items()}
            if self.path == "/api/led/set":
                room.mode, room.colour = "manuel", (form["r"], form["g"], form["b"])
                room.brightness = min(form["brightness"], 160)
                self.reply(200, room.sensors())
            elif self.path == "/api/led/off":
                room.mode = "off"
                self.reply(200, {"durum": "kapatildi"})
            else:
                self.reply(404, {})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    server = make_server(Room(broken_strip="--broken-strip" in sys.argv), port=8787)
    print(f"fake device on http://127.0.0.1:8787  token: {TOKEN}", flush=True)
    server.serve_forever()
