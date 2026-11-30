# Register map (thermostat firmware CESR131339-06)

The rows this project has decoded on a SYSTXCCUID01 running **CESR131339-06**, plus the furnace and outdoor-unit rows it reads. Newer firmware (14 and later) serves table 3B instead, which InfinitESP and Infinitive already handle; this map is for the older firmware they can't control.

Everything here was read from bus address 0x93 with InfinitESP's `REG?` (read) and `REG!` (write, needs `raw_writes: true`). Decoding was done by changing one setting at the wall control and diffing the row; see [direct-control.md](direct-control.md) for the method and [protocol.md](protocol.md) for frame and register basics.

**Offsets.** Each table gives the **row index** (byte 0 = the first byte `REG?` returns) and, where the other docs use it, the **doc offset** (row index − 3, used by `tools/regwrite.py` and [direct-control.md](direct-control.md)).

**Confidence:** *High* means the value tracked the wall control across several reads or writes. *Medium* means it was inferred from one dump.

## Thermostat (0x20)

### Tables served

| Table | Name | Rows | Notes |
|---|---|---|---|
| 01 | DEVCONFG | 6 | Device info (0104) |
| 02 | SYSTIME | 3 | Clock |
| 03 | RLCSMAIN | 27 | Many rows refuse with code 10 |
| 04 | DELUXEUI | 32 | Many rows refuse with code 10 |
| **30** | **EECONFIG** | 86 | Stored settings, including the live control row 3003 |
| **31** | **DUI DATA** | 49 | Live values, including temperatures in 3120 |
| 32 | LCD CTRL | 2 | |
| 34 | 4 ZONE | 5 | |
| 3C | UI PARMS | 10 | Rows come back inconsistent between reads |
| 3E | DCLEGACY | 15 | |

A scan of tables 01–FF found only these. Every other table refuses with code 4 (table doesn't exist), including 18 that timed out on the first pass and refused on retry. **There is no table 3B** (SAM), which is why SAM emulation gets no data on -06. Tables 0x4x (fault history on other models) aren't served either. Source: `captures/tstat-scan-2026-11-28.jsonl`.

### 3003: control (128 bytes, read/write)

The -06 counterpart of 3B03. Writable: all writes in the [test-plan results](test-plan.md#results) were ACKed, applied live, shown on the wall display, and kept across a power cycle.

| Row index | Doc offset | Field | Values | Confidence |
|---|---|---|---|---|
| 0–2 | — | Row data (`00 00 01`) | Leave as read; include in writes | High |
| 8 | 5 | System mode | `00` heat, `01` cool, `02` auto, `04` off. `03` unknown (maybe emergency heat): never write it | High |
| 16 | 13 | Zone 1 heat setpoint | Whole °F (`0x48` = 72) | High |
| 17–23 | 14–20 | Zones 2–8 heat setpoints | Unused defaults on a single-zone system (`0x42` = 66) | Medium |
| 24 | 21 | Zone 1 cool setpoint | Whole °F (`0x50` = 80) | High |
| 25–31 | 22–28 | Zones 2–8 cool setpoints | Unused defaults | Medium |
| 63 | 60 | Zone 1 hold | `01` on, `00` off (follow the schedule) | High |
| 64 | 61 | Zone 1 fan | `00` auto, `01` low, `02` med, `03` high | High |

Behavior to match the wall control when writing:
- A setpoint write should also set hold on. Otherwise the schedule period's setpoints take over.
- Turning off at the wall also sets fan `00`; a written mode off leaves the fan byte alone, so write both.
- Write the whole 128-byte row, read fresh just before. A short row is silently ignored.

### 3120: live temperatures (20 bytes, read-only)

| Row index | Doc offset | Field | Format | Confidence |
|---|---|---|---|---|
| 3–4 | 0–1 | Room temperature | Signed big-endian, 1/16 °F (`0x0483` = 72.2) | High |
| 5–6 | 2–3 | Outdoor temperature | Same format (`0x0338` = 51.5) | High |
| 15–17 | 12–14 | Unknown | Change between reads on their own | — |

### Other thermostat rows

| Row | Contents | Confidence |
|---|---|---|
| 0104 | Device info: model, firmware version, serial. Field layout not decoded yet; see InfinitESP's 0104 parser | High (contents), layout open |
| 030C | Room temperature again, 1/16 °F (`0x0482`), at doc offset 0 | Medium |
| 3004 | **Thermostat serial.** Never log or commit | High |
| 3005 | Zone names (`ZONE 1`, …) | High |
| 3006 | **Dealer phone.** Never log or commit. Doc offset 17 mirrors the fan setting for wall changes only; it goes stale when 3003 is written, and the control ignores it | High |
| 300B–300E, 3014–3056 | 13-byte schedule periods, for example heat 68/60 and cool 76/85 | Medium |
| 3124 | Outdoor temperature again; doc offsets 13–14 change on their own | Medium |

## Furnace (0x40)

Serves tables 01–04 only.

| Row | Contents |
|---|---|
| 0104 | Device info: model, firmware, serial |
| **0317** | **Fault log**, 43 bytes, row index from 0: a count byte, then up to seven 6-byte entries, newest first |

0317 entry layout (n = 0…6):

| Bytes | Field |
|---|---|
| 0 | Number of entries |
| 1 + 6n | Fault code as its decimal value (`0x21` = 33, limit circuit; `0x22` = 34) |
| 2–3 + 6n | Hour, minute |
| 4–6 + 6n | Day, month, two-digit year. `FF` in every time byte means the furnace's clock was unset |

This holds only the furnace's last seven raw events. The wall control's fault list, with event counts and outdoor-unit faults, isn't readable from the bus on -06. See [ha-integration.md](ha-integration.md#diagnostics-bridge-and-equipment).

## Outdoor unit (0x0E)

Answers table 3E only, and ignores `SCAN?` probes.

| Row | Contents |
|---|---|
| 3E01 | Outdoor air and coil temperatures |
| 3E08 | Model number |

## Open questions

- Mode value `03` in 3003.
- The 0104 field layout.
- Heat and cool setpoint limits and the control's deadband in auto.
- Where -06 keeps the wall control's fault list (probably a refused row in table 03 or 04).
