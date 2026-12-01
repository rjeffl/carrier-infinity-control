# HA integration spec (firmware -06 direct control)

This is the spec for a Home Assistant custom integration that controls the Carrier Infinity system through row 3003 on the thermostat. Everything in it was checked on the live system on 2026-11-28 ([test-plan.md](test-plan.md#results), direct-control row).

## Where things are

| Item | Value |
|---|---|
| Board | InfinitESP on ESPHome, `$INFINITY_HOST`, hostname `carrier-infinity` |
| Control port | TCP **23** (SAM ASCII). Line protocol, `\r\n` terminated |
| Bus capture port | TCP 2373 (JSONL, one frame per line). Useful for debugging; the integration doesn't need it |
| Device config | `/config/esphome/carrier-infinity.yaml` in the HA config. `sam_ascii: raw_writes: true` must stay set, or `REG!` answers `REG: NAK LOCKED` |
| Integration code | `config/custom_components/carrier_infinity_06/` (suggested name) in the HA config |
| Reference code | `tools/regdump.py` and `tools/regwrite.py` in this repo hold a working client for the commands below |

The board is already in HA through the ESPHome integration, with furnace and outdoor-unit sensors. InfinitESP's own climate entity stays empty on -06 because the firmware has no table 3B. The new integration replaces it.

## Port 23 protocol

On connect the board sends an ASCII-art banner. Skip any line that doesn't start with `{` unless it contains `NAK`.

**Read:** send `REG? 3003`.
```
{"ev":"sent","cmd":"REG?","dst":"20","reg":"3003","from":"93"}
{"ev":"reply","ts":...,"reg":"3003","status":"ok","data":"0000010000..."}
```
- `status` is `ok`, `timeout` or `refused` (with `code`).
- `data` is the **full row** in hex, with no table/row echo. Row 3003 is 128 bytes; row 3120 is 20 bytes.
- The reply takes about 50–300 ms. If the thermostat doesn't answer, the board retries once and then sends `status: timeout`, about 2 s after the request. Allow 5 s. (Before the `local-fixes` firmware, the board sent no retry and took 5 s to report a timeout. See [handoff-2026-11-30-read-timeouts.md](handoff-2026-11-30-read-timeouts.md).)

**Write:** send `REG! 3003 <256 hex chars>`.
```
{"ev":"queued","cmd":"REG!","dst":"20","reg":"3003","bytes":128,"rowsize_known":false}
{"ev":"write","ts":...,"reg":"3003","status":"ack","attempts":1}
{"ev":"readback","ts":...,"reg":"3003","status":"ok","data":"..."}
```
- The board retries 3 times on its own. `status` is `ack` or `noack`.
- The board re-reads the row after the write. **The readback, not the ACK, is the result.**
- A write can take up to about 25 s (up to 3 attempts). Allow 40 s.
- The hex must be the whole 128-byte row. A short row gets no ACK and no NAK and is ignored.

**Errors** come back as plain text: `REG: NAK BUSY` (another read or write is in flight), `REG: NAK VAL` (bad hex or length), `REG: NAK LOCKED` (`raw_writes` is off), and `REG: NAK PROT` or `REG: NAK REDACTED` (protected row).

**One at a time:** the board runs one `REG?` or `REG!` at a time, shared by all clients. The port is in `fanout` mode with up to 4 clients, so every client sees every event. Match events by `ev` and `reg`, not by order, and don't trust `ts` ordering (it jitters). Serialize all calls in the integration, and treat `NAK BUSY` as retry-later. Don't run `tools/regwrite.py` or other port-23 tools while the integration is polling.

The port closes idle clients after 300 s. Either hold one connection open and reconnect on drop, or connect per poll.

## Row map

The offsets below count from byte 0 of the row as `REG?` returns it. docs/direct-control.md uses offsets 3 lower; for example its "byte 13" is index 16 here.

**3003 (control, 128 bytes):**

| Index | Field | Values |
|---|---|---|
| 8 | System mode | `00` heat, `01` cool, `02` auto, `04` off. `03` is unknown; never write it |
| 16 | Heat setpoint | Whole °F (`0x48` = 72) |
| 24 | Cool setpoint | Whole °F (`0x50` = 80) |
| 63 | Hold | `01` on, `00` off (follow the schedule) |
| 64 | Fan | `00` auto, `01` low, `02` med, `03` high |

Indexes 17–23 and 25–31 are the unused zones 2–8. Leave them as read.

**3120 (live, 20 bytes):**

| Index | Field | Format |
|---|---|---|
| 3–4 | Room temperature | Signed big-endian, 1/16 °F (`0x0469` = 70.6) |
| 5–6 | Outdoor temperature | Same format |

## Write rules

1. **Read-modify-write:** read 3003 fresh, change only the target bytes, and write the full row back. Never write a cached row, because the wall control may have changed it.
2. **Confirm:** after `ack`, compare the `readback` data with the row that was written. If it doesn't match, treat the write as failed and refresh state from the readback.
3. **Retry:** on `noack` or `NAK BUSY`, back off and retry the whole read-modify-write, up to about 3 times. Then report an error and don't loop.
4. **Setpoint changes set hold on** (index 63 = `01`) in the same write. Without hold, the schedule periods (71/77 at last read) take over.
5. **Turning the system off also sets fan auto** (index 64 = `00`). That matches the wall control; a written off on its own leaves the fan running at its last speed.
6. **Bounds:** clamp the heat setpoint to 40–90 and cool to 50–99 °F (to be confirmed at the wall), and keep cool at least 2 °F above heat in auto. The control's own deadband is unverified, so read back rather than assume.
7. **No other rows.** Row 3006 mirrors the fan setting but goes stale when only 3003 is written; the control ignores it. Rows 3004 and 3006 hold the thermostat serial and the dealer phone, so never write or log them.

## Entities

**Climate** `climate.carrier_infinity`:

| Feature | Source |
|---|---|
| HVAC modes heat, cool, heat_cool, off | 3003 index 8. Map `02` to `heat_cool` |
| Target temperature (heat or cool mode) and target low/high (heat_cool) | Indexes 16 and 24 |
| Current temperature | 3120 index 3–4 |
| Fan modes auto, low, medium, high | Index 64 |
| Preset "hold" or "schedule" (optional) | Index 63. Setting "schedule" writes hold `00` only |
| HVAC action (optional) | Not in 3003. Derive it from the existing InfinitESP furnace and outdoor-unit sensors in HA if wanted |

**Sensors:** outdoor temperature from 3120. Optionally, the raw mode and hold bytes as diagnostic sensors.

Units are °F, with a precision of 1° for setpoints and 0.1° for temperatures.

## Diagnostics (bridge and equipment)

Added 2026-11-29. These are wanted in HA alongside the climate entity.

**Bridge (ESPHome device config, not the integration):**

| Entity | How |
|---|---|
| Boot count | A `globals` int with `restore_value: true`, incremented in `esphome: on_boot`, published by a template sensor (`entity_category: diagnostic`). ESPHome has no built-in counter |
| Uptime | `sensor: - platform: uptime` |
| Reset reason | `debug:` component, `text_sensor: - platform: debug` (`reset_reason`) |
| ESPHome version, IP | `text_sensor` platforms `version` and `wifi_info` |

The `restart` and `safe_mode` buttons and the WiFi signal sensor already exist. Don't flash the board while the furnace is heating.

**Equipment info (integration):** register **0104** (DEVCONFG device info) holds model, firmware version and serial. -06 answers it from 0x93. InfinitESP reads it but shows it only in `REPORT?`, and its "InfinitESP Version" entity is its own firmware, not the thermostat's. Read `REG? 0104` once at startup and then daily for:
- 0x20, the thermostat (expect firmware CESR131339-06)
- the furnace (address from `REPORT?`)
- 0x0E, the outdoor unit

Expose each one as a diagnostic text sensor, or as HA device-registry fields (model, sw_version). The 0104 field layout hasn't been decoded in this project yet: take it from InfinitESP's 0104 parser (`infinitesp.cpp`) and check it against a live read. Serials may live in HA, but **never log them or commit them** to any repo. Mask them in any debug output.

**InfinitESP entities that should already work:** the diagnostics group gives furnace and outdoor-unit cycle and hour counters and the manufacture dates. These come from the furnace and outdoor unit, not from table 3B, so they should populate on -06. Not yet checked in HA.

**Faults:**
- InfinitESP's `fault_history` and `fault_timestamp` read thermostat table 0x42. UIZ/UID-generation controls ignore those reads, and `SCAN? 20` on -06 found no 0x4x tables, so these entities stay empty here.
- There is no fault-active signal on the bus (InfinitESP `docs/entity-reference.md`). The wall banner stays inside the thermostat.
- **The furnace keeps its own fault log in row 0317** (found 2026-11-29). Read it with `REG? 40 0317`, which -06 answers from 0x93. The row is 43 bytes: a count byte, then 6-byte entries, newest first:

  | Bytes | Field |
  |---|---|
  | 0 | Number of entries (`07`) |
  | 1 + 6n | Fault code, decimal value (`0x21` = 33 limit circuit, `0x22` = 34) |
  | 2–3 + 6n | Hour, minute |
  | 4–6 + 6n | Day, month, two-digit year (the same format as thermostat row 0203) |

  The read on 2026-11-29 decoded to: 33 (no time), 33 (no time), 34 11:59 28 Nov 26, 34 07:46 28 Nov 26, 34 18:03 24 Mar 26, 34 03:19 19 Mar 26 and 34 18:32 14 Mar 26. The two 33 entries have `FF` in every time byte. The likely reason is that the furnace logged them while its clock was unset, right after the 2026-11-28 power cut.
- **The wall control's fault list is a separate log, and it isn't on the bus.** It has three classes, each with its own timestamp and an event count, for example:
  - `FN 11/28/26 8:43PM 33-LIMIT CIRCUIT FAULT 11 EVENTS` (furnace)
  - `11/28/26 1:11PM NO COMMUNICATIONS WITH INDOOR UNIT 1 EVENTS` (raised by the thermostat itself, with no prefix)
  - `AC 4/22/26 1:39PM VC STANDBY VOLTS 1 EVENTS` (outdoor unit)

  The wall keeps one line per fault code, with the latest time and a running count. For example, it shows 34 as 45 events dated 28 Nov 26, and that matches the newest 34 in row 0317, which confirms the code byte. Its oldest FN line is `1/6/2025 1:00PM 12-BLOWER ON AFTER POWER UP 5 EVENTS`, which row 0317 doesn't hold. So row 0317 is only the furnace's last 7 raw events, not its full history. For long-term counts, HA has to keep its own tally of new 0317 entries.

  None of those dates or times (28 Nov 26 20:43 and 13:11, 22 Apr 26 13:39, in either day-month or month-day order) appears in any row the thermostat serves to 0x93. That includes a fresh read of every row in tables 30 and 31. The thermostat answers many rows in table 04 (DELUXEUI) and table 03 with refusal code 10 rather than 4 (table missing), so the log is probably in one of those, and -06 won't serve it to a bus device. So:
  - **FN faults:** use furnace row 0317. It has the furnace's own timestamps and no event counts, and it won't match the wall line for line. The 33 at 8:43 PM shows there as an untimed entry.
  - **Communication faults:** no source. HA can raise its own alert from InfinitESP `bus_status` and from entities going unavailable.
  - **AC faults:** no source found. See below.
- **Searched with no fault log found** (2026-11-29, read-only):
  - Every row of thermostat tables 01–04, 30, 31, 32, 34, 3C and 3E, plus the 18 tables that timed out in the first scan. Those all refused on retry.
  - Furnace tables 01–04, the only tables it serves.
  - Outdoor unit 0x0E table 3E. 0x0E ignores `SCAN?` probes (its xx01 rows time out), and its 3E rows hold no dated entries. Outdoor-unit faults may not be stored anywhere the bus can reach.
- **Entities (FN only):** a "Furnace fault history" text sensor (for example `33; 33; 34 2026-11-28 11:59; …`), a "Last furnace fault" sensor, and an HA notification when the entry count or the newest entry changes. Poll row 0317 every 5 min; it changes rarely. Also notify on InfinitESP `bus_status` going down.
- `REG?` often answers `NAK BUSY` while InfinitESP runs its own polls, about 10–20% of reads during this sweep. Retry after about 1 s.

## Polling

- Poll 3003 and 3120 every 30–60 s with a DataUpdateCoordinator, one after the other, never in parallel.
- After a write, use the readback row as the new state, and refresh 3120 on the next poll.
- If a poll times out, keep the last values for one or two cycles, then mark the entities unavailable. The bus drops some replies normally.

## Testing (with someone at the wall control)

Repeat the passed bus tests through the HA UI, one at a time, checking the wall display each time:
1. Heat +1 and back
2. Cool +1 and back
3. Mode heat, cool, off and back to auto
4. Fan med and back to low
5. Hold off at the wall, then a setpoint change from HA, which must set hold on

Also check that a change made at the wall shows up in HA on the next poll.

**Restore state:** auto, heat 72, cool 80, hold on, fan low. The table-30 restore point is `captures/table30-restore-2026-11-28.json`. It is gitignored, so it isn't in the repo.

## Safety and rules

- Commit HA config changes before and after each edit, so every step can be rolled back.
- Don't flash or reboot the board with the furnace heating. Turn the system off at the wall and let the blower stop first. A power cut mid-heat caused fault 33 (limit circuit) on 2026-11-28.
- Never enable `zone_controller_address` or `nim_address` in the device config, and keep `sam_address: 0x92`.
