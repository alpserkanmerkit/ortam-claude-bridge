# ortam-claude-bridge

**Lets Claude read a real room and switch a real light, and check with a sensor that it actually happened.**

An [MCP](https://modelcontextprotocol.io) server for [Ortam Aurora](https://github.com/alpserkanmerkit/ortam-aurora),
an ESP32-S3 room monitor. One Python file, standard library only.

[![Watch the film: act, then measure (74 seconds)](docs/film_poster.jpg)](docs/act_then_measure.mp4)

*74 seconds: the real device, real voice commands live in class, and the bridge to Claude. Click to play.*

## Why

On a factory floor, quality is not claimed, it is measured. This bridge gives Claude the same discipline in a real
room: act, then measure. After every light command it reads the separate light sensor and returns a verdict:

```text
$ python demo.py
Working light
  device says : manuel
  light sensor: 4.0 -> 54.4 lux
  verdict     : confirmed (the light sensor changed in the expected direction)

Simulated fault
  device says : manuel
  light sensor: 4.0 -> 4.0 lux
  verdict     : not_confirmed (the device accepted the command, but the light sensor did not see it)
```

(`manuel` is the firmware's own word for "manual colour".)

## Status

- **Works today:** the full loop against a simulated device, 9 passing tests (`python -m unittest -v`), and a verified
  connection from Claude Code 2.1.354.
- **Next:** a conversation with Claude on the real Ortam Aurora hardware, on video.

## Tools

| Tool | Default | What it does |
|---|---|---|
| `read_room` | on | temperature, humidity, light, air quality, sound, strip and alarm state |
| `set_light` | off | colour and brightness, then measures the room |
| `light_off` | off | turns the strip off, then measures the room |

## Limits by design

- Read-only unless `ORTAM_ALLOW_CONTROL=1`.
- Brightness is capped at 160 of 255, like the firmware.
- The sunrise alarm can be read but not changed: a wrong toggle means someone oversleeps.
- The device speaks plain HTTP, so the token is sent only to a private or loopback IP address, without redirects.
- In daylight, or if the strip was already in that state, the verdict is `inconclusive`, not a guess.

## Setup

```bash
export ORTAM_URL=http://192.168.1.50 ORTAM_TOKEN=...   # shown by the device on first boot
claude mcp add ortam -e ORTAM_URL="$ORTAM_URL" -e ORTAM_TOKEN="$ORTAM_TOKEN" -- python3 /path/to/ortam_bridge.py
```

This stores the token in your local Claude Code configuration; do not commit that file.

Built by Alp Serkan Merkit with Claude Code. [MIT](LICENSE)
