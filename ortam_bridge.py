"""MCP server that connects Claude to an Ortam Aurora room monitor.

Rule: the device's own "done" is never accepted as proof. After every light
command the bridge reads the independent light sensor and reports what changed.

Standard library only. Configuration (environment variables):
  ORTAM_URL            http://<device-ip>   (private or loopback address only)
  ORTAM_TOKEN          the API token shown by the device on first boot
  ORTAM_ALLOW_CONTROL  "1" enables the light tools; default is read-only
  ORTAM_SETTLE_S       seconds to wait before measuring again (default 3;
                       the firmware refreshes the light reading every 2 seconds)
"""
import ipaddress
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_BRIGHTNESS = 160      # same safety cap as the firmware
MIN_CHANGE_LUX = 3.0      # smaller changes are treated as sensor noise
BRIGHT_ROOM_LUX = 200.0   # above this the strip cannot be told from daylight


class BridgeError(Exception):
    """A problem the user can act on."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # never carry the token to another address


def check_url(url):
    """The token travels over plain HTTP, so it may only go to the local network."""
    try:
        parts = urllib.parse.urlsplit(url)
        address, port = ipaddress.IPv4Address(parts.hostname or ""), parts.port or 80
    except ValueError:
        raise BridgeError("ORTAM_URL must be http://<ip-address>, not a host name") from None
    if parts.scheme != "http" or not (address.is_private or address.is_loopback):
        raise BridgeError("ORTAM_URL must be a plain http address on your own network")
    return f"http://{address}:{port}"  # rebuilt from the checked parts, never the raw text


class Device:
    def __init__(self, url, token):
        if not token:
            raise BridgeError("ORTAM_TOKEN is not set")
        self.url, self.token = check_url(url), token
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)

    def call(self, method, path, form=None):
        data = urllib.parse.urlencode(form or {}).encode() if method == "POST" else None
        request = urllib.request.Request(self.url + path, data=data, method=method)
        request.add_header("Authorization", f"Bearer {self.token}")
        try:
            with self.opener.open(request, timeout=5) as response:
                return json.loads(response.read(65536))
        except urllib.error.HTTPError as error:
            reason = "the device rejected the token" if error.code == 401 else f"HTTP {error.code}"
            raise BridgeError(reason) from None
        except (OSError, ValueError) as error:
            raise BridgeError(f"no usable answer from the device ({type(error).__name__})") from None


def read_room(device):
    raw = device.call("GET", "/api/sensors")
    air_ok, climate_ok = raw.get("sgp30_hazir", False), not raw.get("dht_hata", True)
    return {
        "temperature_c": raw.get("sicaklik") if climate_ok else None,
        "humidity_percent": raw.get("nem") if climate_ok else None,
        "light_lux": raw.get("luks"),
        "eco2_ppm": raw.get("eco2") if air_ok else None,
        "tvoc_ppb": raw.get("tvoc") if air_ok else None,
        "sound_level_0_100": raw.get("mic"),
        "light_strip_mode": raw.get("led_modu"),
        "sunrise_alarm": {"enabled": raw.get("alarm_aktif"), "time": raw.get("alarm_saati")},
        "device_time": raw.get("saat"),
    }


def judge(direction, before, after):
    """Compare two lux readings. direction: +1 for light on, -1 for light off."""
    if before is None or after is None:
        return "inconclusive", "the light sensor gave no reading"
    change = (after - before) * direction
    if change >= MIN_CHANGE_LUX:
        return "confirmed", "the light sensor changed in the expected direction"
    if before >= BRIGHT_ROOM_LUX:
        return "inconclusive", "the room is too bright to see the strip"
    return "not_confirmed", "the device accepted the command, but the light sensor did not see it"


def act_and_measure(device, direction, path, form, settle):
    start = read_room(device)
    device.call("POST", path, form)
    time.sleep(settle)
    end = read_room(device)
    was_on = start["light_strip_mode"] != "off"
    if was_on == (direction > 0):
        verdict, reason = "inconclusive", "the strip was already in that state before the command"
    else:
        verdict, reason = judge(direction, start["light_lux"], end["light_lux"])
    return {
        "device_says": end["light_strip_mode"],
        "lux_before": start["light_lux"],
        "lux_after": end["light_lux"],
        "verdict": verdict,
        "reason": reason,
    }


def whole(arguments, name, low, high, default):
    value = arguments.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise BridgeError(f"{name} must be a whole number from {low} to {high}")
    return value


def set_light(device, arguments, settle):
    form = {name: whole(arguments, name, 0, 255, default)
            for name, default in (("r", 255), ("g", 180), ("b", 100))}
    form["brightness"] = whole(arguments, "brightness", 1, MAX_BRIGHTNESS, 80)
    if not (form["r"] or form["g"] or form["b"]):
        raise BridgeError("r, g and b are all 0; use light_off instead")
    return act_and_measure(device, 1, "/api/led/set", form, settle)


def light_off(device, arguments, settle):
    return act_and_measure(device, -1, "/api/led/off", None, settle)


VERIFY = (" Returns the light sensor reading before and after. Tell the user the verdict; "
          "if it is not 'confirmed', do not say the light changed.")
NUMBER = {"type": "integer", "minimum": 0, "maximum": 255}
TOOLS = {
    "read_room": {
        "run": lambda device, arguments, settle: read_room(device),
        "control": False,
        "description": "Read the room: temperature, humidity, light, air quality, sound, strip and alarm state. "
                       "null means the sensor is not ready.",
        "schema": {"type": "object", "properties": {}},
    },
    "set_light": {
        "run": set_light,
        "control": True,
        "description": "Turn the LED strip on with a colour and brightness." + VERIFY,
        "schema": {"type": "object", "properties": {
            "r": NUMBER, "g": NUMBER, "b": NUMBER,
            "brightness": {"type": "integer", "minimum": 1, "maximum": MAX_BRIGHTNESS}}},
    },
    "light_off": {
        "run": light_off,
        "control": True,
        "description": "Turn the LED strip off." + VERIFY,
        "schema": {"type": "object", "properties": {}},
    },
}


def available(environment):
    control = environment.get("ORTAM_ALLOW_CONTROL") == "1"
    return {name: tool for name, tool in TOOLS.items() if control or not tool["control"]}


def call_tool(params, environment):
    tool = available(environment).get(params.get("name"))
    try:
        if tool is None:
            raise BridgeError("this tool is unknown or disabled (the bridge is read-only by default)")
        device = Device(environment.get("ORTAM_URL", ""), environment.get("ORTAM_TOKEN", ""))
        settle = float(environment.get("ORTAM_SETTLE_S", "3"))
        text, failed = json.dumps(tool["run"](device, params.get("arguments") or {}, settle)), False
    except BridgeError as error:
        text, failed = f"Error: {error}", True
    return {"content": [{"type": "text", "text": text}], "isError": failed}


def handle(message, environment):
    """Answer one JSON-RPC message; notifications get no answer."""
    method, params = message.get("method"), message.get("params") or {}
    if "id" not in message:
        return None
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "ortam-claude-bridge", "version": "0.1.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{"name": name, "description": tool["description"], "inputSchema": tool["schema"],
                             "annotations": {"readOnlyHint": not tool["control"]}}
                            for name, tool in available(environment).items()]}
    elif method == "tools/call":
        result = call_tool(params, environment)
    else:
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "method not found"}}
    return {"jsonrpc": "2.0", "id": message["id"], "result": result}


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            message = None
        if isinstance(message, dict):
            answer = handle(message, os.environ)
        else:
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if answer is not None:
            print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()
