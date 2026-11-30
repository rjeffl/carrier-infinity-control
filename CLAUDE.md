# Carrier Infinity Control

This project bridges an older Carrier Infinity HVAC system to Home Assistant through a Waveshare ESP32-S3-Relay-1CH on the ABCD RS485 bus, using InfinitESP. The existing non-touch wall control stays in place. Read `README.md`, then `docs/project-log.md` (status and handoff), `docs/register-map.md` and `docs/direct-control.md`. SAM emulation is blocked by thermostat firmware -06; the work now is direct control through thermostat row 3003.

Real addresses, hostnames and private paths are in `CLAUDE.local.md` and `local.env`, both gitignored. If they're missing, ask the user for the values.

## Environment
- **ESPHome CLI:** `.venv/bin/esphome`, version 2026.11.1, in the project venv.
- **Board:** reachable at `$INFINITY_HOST`. Firmware logs go **only over WiFi**: `logger.baud_rate: 0` means nothing comes over USB.
- **Thermostat:** SYSTXCCUID01 with firmware **CESR131339-06**, below the version InfinitESP targets (14 or later).

## Where things live
- **This repo** holds the research and docs, the listen-only sniffer (`firmware/esphome/infinity-sniffer.yaml`, flashed over USB), the tools in `tools/`, and bus captures (`captures/`).
- **The production device config** (`carrier-infinity.yaml`) lives with the Home Assistant config, not here. See `CLAUDE.local.md`. `firmware/esphome/carrier-infinity.example.yaml` is a sanitized snapshot of it for other users: never edit it as the live config; refresh it from the production copy when that changes, keeping the generic secret names and no local paths.
- **Secrets:** `firmware/esphome/secrets.yaml` (gitignored). Never print secret values into chat or commit them.

## Rules
- **Bus safety:**
  - Never enable `zone_controller_address` or `nim_address` emulation; this system has no such hardware.
  - Change `sam_address` only by following Stage 4 of `docs/test-plan.md`, with the user standing at the wall control.
- **RS485 pins:** GPIO17 TX and GPIO21 DE (active high) are bench-confirmed. Any firmware on this board must hold GPIO21 low unless it is transmitting; floating it jams the bus. RX GPIO18 is confirmed by live frames (Stage 2); relay GPIO47 is still unconfirmed. See `docs/hardware.md`.
- **Builds:** `esphome upload` reuses the last build. After any change to the config or secrets, run `compile` first, or use `run`.
- **Public repo:** never commit equipment serials, the thermostat serial, the dealer phone (rows 3004/3006), any `REPORT?` JSON, real IP or MAC addresses, SSIDs, or hostnames of the user's machines. Use the placeholders in `docs/setup.md`. Run `python3 tools/mask_serials.py --check captures/` before committing captures.
- **Writes to the thermostat** (`REG!`, `raw_writes`) happen one at a time, only with the user at the wall control. Read the row fresh right before each write and change only the target byte.
