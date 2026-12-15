# Project log

Working state and handoff notes, newest at the top. The README holds the public overview; this file holds where the work stands. Network addresses are placeholders: see [setup.md](setup.md#local-values).

## Read timeouts fixed (2026-12-01; 24 h monitor passed 2026-12-15)

About 1 in 5 `REG?` reads used to end with a bus-level `status: timeout` after about 5 s. The cause was an InfinitESP scheduling bug: a `REG?` read could go out a few ms behind the board's own poll, and the thermostat answered only one of them. The board now builds InfinitESP from the fork [rjeffl/infinitesp](https://github.com/rjeffl/infinitesp), branch `local-fixes`, which fixes that and gives `REG?` a 1 s timeout with one retry. A capture after the install showed 32 of 32 reads answered, and a short run of `tools/reg_monitor.py` caught one bus retry that worked. The first two 24 h monitor runs were invalid (a capture stall, then wrong timestamps on port 2373, fixed in fork commit `31a337d`). The third run, 2026-12-13 to 12-14, passed: 5,569 reads, no read sent within 200 ms of the board's previous frame, 30 bus retries (29 answered), 1 final miss (0.018%), and no stale polls in HA. The board also runs a third fork fix since 2026-12-15 (`131b143`, device-class gate). Upstream issues posted 2026-12-15: [nebulous/infinitesp#70](https://github.com/nebulous/infinitesp/issues/70) (`REG?` timeouts) and [nebulous/infinitesp#71](https://github.com/nebulous/infinitesp/issues/71) (class gate). Still to do: deploy the lower read timeout in the HA integration (0.1.4), and open PRs once the maintainer replies. See [handoff-2026-11-30-read-timeouts.md](handoff-2026-11-30-read-timeouts.md#resolution-2026-12-01).

## Status (2026-11-28)

| Step | Status |
|---|---|
| Thermostat model and firmware | SYSTXCCUID01, firmware **CESR131339-06**, which is below InfinitESP's 14+. See [alternatives.md](alternatives.md) |
| Stage 0: preparation | Done: ESPHome venv, secrets. **Still to do:** photograph the installer screens, record the indoor and outdoor unit model numbers, check the spare thermostat's firmware |
| Stage 1: bench flash of the sniffer | **Pass.** The board is on WiFi, with a DHCP reservation |
| Stage 2: listen-only on the bus | **Pass** (2026-11-28). Outdoor unit at 0x0E |
| Stage 3: InfinitESP passive | **Pass on the bus** (2026-11-28): furnace and outdoor data read |
| Stage 4: SAM writes | **Blocked by firmware** (2026-11-28): the SAM registers at 0x92, but -06 has no table 3B |
| Direct control (row 3003) | **Pass** (2026-11-28): all seven write tests. Mode, setpoints, hold and fan write and persist ([direct-control.md](direct-control.md)) |

## Handoff (2026-11-28)

**Where things stand**
- The board runs InfinitESP with `sam_address: 0x92`. The wall control lists it as "Remote access".
- Firmware -06 has no table 3B, so the SAM gets no zone data, and InfinitESP's climate entity stays empty.
- The live control state is in **row 3003**: mode (byte 5), heat setpoint (13), cool setpoint (21), hold (60) and fan (61). Room and outdoor temperature are in 3120. See [direct-control.md](direct-control.md).
- Reads and writes work from 0x93: `REG?`, and `REG!` with `raw_writes: true` in the device config. All seven write tests passed on 2026-11-28 ([test-plan.md](test-plan.md#results)). Writes must send the full 128-byte row.
- The wall control is back at auto, hold on, heat 72, cool 80, fan low.

**Done**
1. 2026-11-28: the device is added to HA (ESPHome integration, name `carrier-infinity`). Uptime passed 900 s, so the 15-minute API reboots have stopped. Another HA device has the same name, so expect suffixed entity IDs. The GPIO21 pull-down mod was dropped: the SMD board has no usable layout info, and the boot float window ends well before the board transmits ([hardware.md](hardware.md)).
2. 2026-11-28: write prep (`raw_writes: true`; table 30 restore point saved locally) and all seven write tests. Use `tools/regwrite.py` for manual writes.

**Next**
1. **HA integration** (spec in [ha-integration.md](ha-integration.md)):
   - **Prototype:** an HA custom integration that talks to the board's port 23. It polls `REG? 3120` and `REG? 3003` and writes 3003 by read-modify-write of the full row. Retry until it gets an ACK (some writes took 3 attempts), and set fan `00` along with mode off to match the wall. A setpoint write also sets hold on.
   - **Then:** a "legacy -06" mode in InfinitESP. Open an issue with the table map first; the author fixed UID01 issues #41 and #42 quickly.
2. **Still open:**
   - Stage 0 items (unit model numbers, spare control's firmware).
   - OTA password.
   - ~~Permanent 24 VAC power~~: running on a USB power adapter, which seems adequate ([hardware.md](hardware.md#power)).

**Building the device firmware without touching the HA config share:** copy the production `carrier-infinity.yaml` and its `secrets.yaml` to a temp folder, run `esphome compile` there, then `esphome upload … --device $INFINITY_HOST`.

## Network history

- The board's IP changed once, when its DHCP reservation took effect (Stage 1 → Stage 2).
- Its hostname was `infinity-sniffer` until Stage 3, then `carrier-infinity`.
