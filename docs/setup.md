# Setup

## Local values

The docs and tools use placeholders instead of real network addresses:

| Placeholder | Meaning | Default |
|---|---|---|
| `$INFINITY_HOST` | The ESP32 board's IP or hostname | `carrier-infinity.local` (mDNS) |
| `<ha-host>` | Your Home Assistant server | — |
| `<usb-port>` | The board's USB serial port, for example `/dev/cu.usbmodem*` on macOS | — |

Put your real values in `local.env` (gitignored), copied from [`local.env.example`](../local.env.example):

```bash
cp local.env.example local.env   # then edit it
source local.env
```

`tools/regdump.py` and `tools/regwrite.py` read `INFINITY_HOST` from the environment; `--host` overrides it.

## ESPHome

Install ESPHome in a project venv:

```bash
python3 -m venv .venv
.venv/bin/pip install esphome
cp firmware/esphome/secrets.yaml.example firmware/esphome/secrets.yaml   # then fill it in
```

This project was built with ESPHome 2026.11.1.

## Sniffer (listen-only)

```bash
.venv/bin/esphome compile firmware/esphome/infinity-sniffer.yaml
.venv/bin/esphome upload  firmware/esphome/infinity-sniffer.yaml --device <usb-port>        # USB
.venv/bin/esphome upload  firmware/esphome/infinity-sniffer.yaml --device $INFINITY_HOST    # WiFi
.venv/bin/esphome logs    firmware/esphome/infinity-sniffer.yaml --device $INFINITY_HOST | python3 tools/decode_frames.py
```

`upload` reuses the last build, so run `compile` first after any change to the config or secrets. The sniffer sets `logger.baud_rate: 0`, so logs come only over WiFi. OTA updates use the API encryption key.

## Production firmware (InfinitESP)

The production device runs [InfinitESP](https://github.com/nebulous/infinitesp), built from the fork [rjeffl/infinitesp](https://github.com/rjeffl/infinitesp) on branch `local-fixes`. The fork is upstream plus three fixes: `REG?` reads no longer time out ([handoff-2026-11-30-read-timeouts.md](handoff-2026-11-30-read-timeouts.md)), the bus capture on port 2373 carries exact `ms` timestamps, and an outdoor unit at a class-0 address such as 0x0E no longer updates class-matched entities. [`carrier-infinity.example.yaml`](../firmware/esphome/carrier-infinity.example.yaml) is a sanitized copy of its config. It uses the same `secrets.yaml` keys as the sniffer. Change `odu_address` to match your outdoor unit, and read [test-plan.md](test-plan.md) Stages 3 and 4 before setting `sam_address`.

```bash
.venv/bin/esphome run firmware/esphome/carrier-infinity.example.yaml --device $INFINITY_HOST
```

Turn the system off at the wall before flashing on a live bus ([troubleshooting.md](troubleshooting.md#hvac)).

## Captures

Bus captures can contain equipment serials and network identifiers. Before committing any:

```bash
python3 tools/mask_serials.py captures/            # mask in place
python3 tools/mask_serials.py --check captures/    # exit 1 if anything remains
```

Serials to mask go in the gitignored `tools/.serials`, one per line. The tool also masks private IPv4 addresses, MAC addresses and WiFi SSIDs.
