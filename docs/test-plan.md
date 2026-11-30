# Sniff-and-test plan (thermostat firmware CESR131339-06)

**Goal:** find out whether a -06 UID control answers reads from, and accepts writes from, an emulated SAM. Each stage adds one risk, and you can stop at any stage.

## Stage 0: Preparation (do this once)

- [ ] Photograph **every** installer and setup screen on the wall control (ADVANCED, held for 10 s). Stage 4 recommissions the control, so you need a record of all the settings.
- [ ] Note the indoor and outdoor unit model numbers from **Service Info**.
- [ ] Check the spare control's version too. It may differ, and it can serve as a bench test unit.
- [x] `firmware/esphome/secrets.yaml` filled in. Its WiFi values match the production device config.
- [x] ESPHome 2026.11.1 installed in `.venv`.

## Stage 1: Bench check (USB power, not connected to the bus)

1. Flash `infinity-sniffer.yaml` over USB-C. On this board esptool resets into download mode on its own; holding BOOT is not needed.
2. Confirm the board joins WiFi and that `esphome logs firmware/esphome/infinity-sniffer.yaml` works.
3. Confirm the **120R termination jumper is OFF**.

## Stage 2: Listen only (the ESP sends no data; the transceiver is held in receive)

1. With the board powered and **not** connected, fit the 120 Ω jumper and measure DC volts from A+ to B−. It must read about 0 V. About ±2.8 V means the RS485 driver is on: do not connect. **Remove the jumper.** (Without the jumper the board reads about +3.2 V from its bias resistors, which is normal.)
   Then power off the HVAC at the furnace switch. Connect only **A to A+**, **B to B−** and, optionally, C to GND. Power the board from USB or a 5 V supply.
2. Turn the HVAC back on and run:
   ```bash
   .venv/bin/esphome logs firmware/esphome/infinity-sniffer.yaml --device $INFINITY_HOST | python3 tools/decode_frames.py
   ```
3. **Pass:** you see steady frames from `Thermostat` to `IndoorUnit` and `OutdoorUnit`, and the summary line reports a single CRC variant.
   **Fail:** you see garbage or no CRC-valid frames. Swap A and B and try again.
4. Save about 10 minutes of the decoded output to `captures/` for reference.
5. Look for any frames to or from `SAM` (0x92). There should be none. If there are, a SAM is already installed.

## Stage 3: InfinitESP passive (`sam_address: 0`), reads only

In passive mode InfinitESP snoops the bus and sends only two kinds of frame, both reads from 0x93: a 3B05 poll to the thermostat (to learn °F/°C) and a table-name discovery probe. It sends no writes. It does **not** poll the thermostat's zone tables, so zone temperature and setpoints are unavailable in this mode on any thermostat firmware; they arrive only with SAM emulation (Stage 4).

1. **Turn off the HVAC** (GPIO21 floats while the board reboots). Flash the production firmware. OTA works directly over the sniffer, because neither config sets an OTA password; the upload falls back to plaintext after the encrypted handshake fails (that fallback is removed in ESPHome 2027.3.0). Compile from a local copy of the production YAML and its `secrets.yaml`, so no build files land in the HA config folder:
   ```bash
   .venv/bin/esphome compile <copy>/carrier-infinity.yaml
   .venv/bin/esphome upload  <copy>/carrier-infinity.yaml --device $INFINITY_HOST
   ```
   USB (`esphome run`) also works. After this, Device Builder can update the board over WiFi.
2. Turn the HVAC back on. Watch the `STATS` lines in `esphome logs`: `crc_fail` low, `overflow_evts=0`.
3. Run `nc $INFINITY_HOST 23`, type `REPORT?`, and save the output to `captures/report-passive.json`. Serials are partly masked since InfinitESP v2026.9.4.
4. Add the device in Home Assistant through the ESPHome integration.
5. **Pass:** the wall control stays normal, the furnace and outdoor-unit sensors read correctly, and CRC failures stay rare. Note whether the thermostat replies to the 0x93 3B05 poll (`20>93` in REPORT `traffic`). A reply proves -06 answers reads; silence leaves it open.
6. If you see many CRC errors or dropped replies, check whether GPIO21 is the DE pin (`flow_control_pin`); if it isn't, switch to `uart_rmtx`.

## Stage 4: SAM emulation (`sam_address: 0x92`), writes

1. In ESPHome Device Builder, edit `carrier-infinity.yaml` to `sam_address: 0x92` and install it over WiFi. Commit the change to wherever you keep your HA config.
2. **Recommission:** on the wall control, open ADVANCED, then **Install**. This re-learns all the equipment on the bus. Afterwards, check that it lists the SAM.
   - If it **detects a SAM**, continue.
   - If it **doesn't**, that is strong evidence that -06 has no SAM support. Set `sam_address: 0`, run Install again, and stay at Stage 3.
3. Check every setting against your Stage 0 photos.
4. Test the writes one at a time, standing at the wall control:
   1. Heat setpoint +1°, then the cool setpoint
   2. Mode (heat, cool, auto, off). Some firmware rejects OFF.
   3. Fan (auto, low, med, high)
   4. Hold, and resuming the schedule
5. Record each result as ACK and applied, ACK but ignored, or NAK. The SAM ASCII session and `nc carrier-infinity.local 2373` show the exchanges.

## Rollback

Flash `infinity-sniffer.yaml`, or simply disconnect A/B, then run **Install** on the wall control so that it forgets the SAM. The thermostat runs the system on its own throughout every stage.

## Results

| Stage | Date | Result | Notes |
|---|---|---|---|
| 1 | 2026-11-27 | Pass | Flashed over USB (/dev/cu.usbmodem*). ESP32-S3 with 8 MB PSRAM and 16 MB flash detected. Joined WiFi by DHCP, signal -46 dBm. Logs only over WiFi. |
| 2 | 2026-11-28 | Fail (attempt 1) | Wall control showed a critical error as soon as A/B were connected; cleared when A/B were removed. Termination open (>200 kΩ). Board powered and unconnected read 3.3 V across A/B: the SP3485 driver was on with GPIO17/GPIO21 floating. Sniffer now holds GPIO17 high and GPIO21 low; bench test then confirmed GPIO21 = DE (active high), GPIO17 = data; see `docs/hardware.md`. |
| 2 | 2026-11-28 | Pass (attempt 2) | 10-min capture: `captures/stage2-2026-11-28-raw.log` / `-decoded.txt` (serials masked). 4589 CRC-valid frames, all `arc-le`; A/B polarity as labeled. Wall control stayed normal. Devices: Thermostat, IndoorUnit (58CVA070 variable-speed furnace), the **outdoor unit at 0x0E** (not the usual 0x5x; answers table 3E: 3E08 model `38TDB037301`, 3E01 outdoor 59.0 °F / coil 57.0 °F), unknown **0x41** (written by Thermostat, read by IndoorUnit, never replies). InfinitESP needs `odu_address: 0x0E` because it otherwise matches outdoor units by class nibble 5. No SAM (0x92). About 12% of Thermostat requests are retried once with no reply in between. |
| 3 | 2026-11-28 | Pass (bus), no thermostat replies | Flashed over WiFi on top of the sniffer. Wall control normal. ~1% CRC failures (frames run together, not our TX), no overflows; our TX echoes CRC-valid. Furnace (0x40) and outdoor unit (0x0E) data read correctly. **The thermostat never answered the 0x93 3B05 poll** (24+ polls, no ACK or NAK). After the HVAC power-up the thermostat polled 0x92 (table 040E), 0x80 and 0x42, which it never did in Stage 2; likely an optional-device scan, and a hint that -06 looks for a SAM. `captures/report-passive.json`, `captures/stage3-2026-11-28-log.txt` (stray-FF lines removed). |
| 4 | 2026-11-28 | SAM registered; reads ignored; writes not testable | `sam_address: 0x92` flashed over WiFi (HVAC off). Install listed the board as **Remote access**. In steady state the thermostat reads the SAM's 040E (interface P/N) every ~6 s and the board answers. The board's 3B02 (zone state) and 3B03 (setpoints) reads every 3 s get **no reply and no NAK**, so InfinitESP has no zone image and NAKs every `Z1…?`/`MODE?` query; writes need that image, so none were sent. Conclusion: -06 accepts a SAM but doesn't serve the 3B tables to it, consistent with InfinitESP's firmware 14+ requirement. Kept at 0x92 (harmless; wall control normal) pending newer thermostat firmware. `captures/report-sam-0x92.json`, `captures/stage4-2026-11-28-bus.jsonl`. |
| Direct control | 2026-11-28 | **Pass, all seven write tests** | `raw_writes: true` flashed over WiFi. `REG! 3003 <128-byte row>` from 0x93 (read-modify-write with `tools/regwrite.py`). Every write was ACKed (a few needed 2–3 attempts, up to ~20 s), the readback matched, and the wall display followed: (1) unchanged row; (2) heat 72→73; (3) cool 80→81; (4) mode auto→heat→cool→off→auto, values `00`/`01`/`04`/`02`, mapped at the wall first; (5) fan high→med→low, `03`/`02`/`01`, blower speed followed; (6) hold off at the wall, then one write of heat 72 + cool 80 + hold on, which held; (7) heat 68 written, furnace power-cycled: row unchanged, no faults. Notes: a 125-byte write (row minus its first 3 bytes) got no ACK and no NAK and changed nothing. Writing 3003 doesn't update the 3006 fan mirror (stuck at `03`); the control follows 3003, including after the power cycle. Writing mode off leaves the fan byte as is, whereas off at the wall sets fan auto. Cutting HVAC power for the flash while the furnace was heating caused fault 33 (limit circuit), which cleared; next time turn the system off at the wall first or skip the power cut. Restored to the restore point (auto, 72/80, hold on, fan low). `captures/table30-restore-2026-11-28.json`, `captures/writes-2026-11-28.jsonl` (local). |
