# Direct control on firmware -06

Research and bus probes, 2026-11-28. The emulated SAM at 0x92 is registered (Stage 4).

## Why the SAM gets nothing

Firmware CESR131339-06 does answer reads. Asked from 0x93, it replies to 0104 (device info). It refuses **3B02 and 3B03 with exception 4**, meaning the table doesn't exist. Table 3B (`SAM`) is where newer firmware keeps the zone state and setpoints. Every existing project reads and writes table 3B:

- **InfinitESP:** polls 3B02/3B03 and writes 3B03.
- **Infinitive:** reads `00 3B 02`/`00 3B 03` and writes 3B03 (`infinity/tables.go`).
- **Infinitude:** in SAM mode, uses the same tables.
- **A real Carrier SAM:** per ELAN's integration note, it needs -10 or later.

So none of them can control -06 as shipped. On UID01 software 16 and 18, InfinitESP works (issues [#41](https://github.com/nebulous/infinitesp/issues/41) and [#42](https://github.com/nebulous/infinitesp/issues/42)).

## What -06 serves instead

A `SCAN? 20` (read-only, from 0x93) found these tables:

| Table | Name | Rows | Notes |
|---|---|---|---|
| 01 | DEVCONFG | 6 | Device info |
| 02 | SYSTIME | 3 | Clock |
| 03 | RLCSMAIN | 27 | 030C carries room temp `0x0482` |
| 04 | DELUXEUI | 32 | |
| **30** | **EECONFIG** | 86 | Stored settings. See the rows below |
| **31** | **DUI DATA** | 49 | Live values. See the rows below |
| 32 | LCD CTRL | 2 | |
| 34 | 4 ZONE | 5 | |
| 3C | UI PARMS | 10 | |
| 3E | DCLEGACY | 15 | |

Rows decoded against the wall control. The wall showed room 72, outdoor 51, heat 72, cool 80, fan low, hold on.

| Row | Bytes | Meaning | Confidence |
|---|---|---|---|
| 3120 | 0–1 | Room temperature, 1/16 °F (`0x0483` = 72.2) | High: tracks over three reads |
| 3120 | 2–3 | Outdoor temperature, 1/16 °F (`0x0338` = 51.5) | High: same in 3124 |
| 3003 | 13 | Zone 1 heat setpoint (`0x48` = 72) | High |
| 3003 | 14–20 | Zones 2–8 heat setpoints (`0x42` = 66). The system has one zone, so these are unused defaults | Medium |
| 3003 | 21 | Zone 1 cool setpoint (`0x50` = 80). Bytes 22–28 are unused zones | High |
| 3003 | 5 | System mode: `00` heat, `01` cool, `02` auto, `04` off (`03` unknown, maybe emergency heat; don't write it) | High: all four changed at the wall and written |
| 3003 | 60 | Zone 1 hold: `01` on, `00` off | High: changed at the wall |
| 3003 | 61 | Zone 1 fan: `00` auto, `01` low, `02` med, `03` high | High: changed at the wall and written. Off at the wall also sets this to `00`; a written off doesn't. 3006 byte 17 mirrors wall changes only, and the control ignores it |
| 3005 | | Zone names (`ZONE 1`, …) | High |
| 300B–300E, 3014–3056 | | 13-byte program/schedule periods, for example heat 68/60 and cool 76/85 | Medium. This system doesn't use the schedule |

**Byte offsets** count from byte 3 of the row as `REG?` returns it. The row is 128 bytes; its first 3 bytes (`000001`) were once taken for a table/row echo but are row data, and a write must include them. `tools/regwrite.py` takes these doc offsets.

**Writes work (2026-11-28).** `REG! 3003 <full row>` from 0x93 is ACKed, applied live, shown on the wall display, and survives a power cycle. See the direct-control row in [test-plan.md](test-plan.md#results).

Single zone, with no schedule (hold and manual setpoints only), so control needs just five values, all in **row 3003**: mode (byte 5), heat (13), cool (21), hold (60) and fan (61). It is the -06 counterpart of 3B03. Turning hold off made the setpoints drop to the current program period (72/80 to 71/77). So a setpoint write from HA must also set hold on, as InfinitESP does on newer firmware.

Mapping method, 2026-11-28: read the candidate rows twice to find bytes that change on their own (3120 bytes 12–14, 3124 bytes 13–14, 030C byte 0, and the 3C rows, which come back inconsistent). Then change one setting at the wall control and diff. Order: fan low to auto, mode auto to heat, hold on to off.

Raw data: `captures/tstat-scan-2026-11-28.jsonl` (committed). The row dumps `captures/tstat-tables-2026-11-28-{a,b}.json` are gitignored, local only; 3004 and 3006 hold the serial and dealer phone.

## Options

| # | Option | Gets | Cost and risk |
|---|---|---|---|
| **1** | **Replace the wall control with a used SYSTXCCUID01 (-B, software 14 or later).** The InfinitESP config works unchanged | Full HA control, supported upstream | About $50–150 used. Recommission once. Lowest engineering risk |
| 2 | **Direct table control on -06.** Read 3120/3003 for HA. Write 3003 (the heat or cool byte changed, everything else as read) with `REG!` (`raw_writes: true`), or with a small InfinitESP fork that maps these rows to a climate entity | Setpoints in HA for certain. Mode, fan and hold once located. The schedule isn't needed here | **Unproven.** -06 may refuse writes from a non-thermostat address, ACK and ignore them, or write the value to EEPROM. A bad row could corrupt the stored settings, so test on the **spare -06 control** first and keep a full dump of table 30 for restore |
| 3 | Read-only now (Stage 3/4 as it stands), plus the -06 room and setpoint readings from table 31/30 | Room temp, setpoints, furnace and outdoor data in HA. No control | Low. Needs only reads, which are already proven |
| 4 | Dealer firmware update of the existing control | Same as 1 | Unclear whether Carrier tooling for UID01 -A still exists. Not verified |
| 5 | 24 V conventional control, or master emulation | See [thermostat-replacement.md](thermostat-replacement.md) | Loses Infinity features, or months of work |

## Recommendation

Option 1 is the dependable path. If you want to try option 2 first, this is the order:

1. **Map mode, fan and hold, read-only.** Change one at a time at the wall control and re-read 3003 and 3006.
2. **Run one write test on the spare control**, on the bench bus or with the spare swapped in:
   1. Read 3003.
   2. Write it back unchanged.
   3. Write it with heat +1.
   4. Check the readback and the display.
3. Only then write to the installed control, and add read-only HA sensors for 3120/3003 in the meantime.

Option 2 needs `raw_writes: true` in `sam_ascii`, which is a change to the production device config.

## Sources

- InfinitESP issues [#40](https://github.com/nebulous/infinitesp/issues/40), [#41](https://github.com/nebulous/infinitesp/issues/41), [#42](https://github.com/nebulous/infinitesp/issues/42), [#61](https://github.com/nebulous/infinitesp/issues/61)
- InfinitESP `docs/sam-ascii.md` (Bus Workbench: `SCAN?`, `REG?`, `REG!`)
- Infinitive [`infinity/tables.go`](https://github.com/acd/infinitive/blob/master/infinity/tables.go)
- [ELAN Carrier Infinity integration note](http://www.elanportal.com/supportdocs/catalog/carrier_infinity.pdf) (SAM needs -10 or later)
- [SAM01 product data](https://www.shareddocs.com/hvac/docs/1009/Public/06/SAM01-02PD.pdf) (lists UID01 -B at version 14 or later)
