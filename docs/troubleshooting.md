# Troubleshooting

Problems hit during this project, and what fixed them. Stage numbers refer to [test-plan.md](test-plan.md).

## Bus and wiring

**The wall control shows a critical error as soon as A/B are connected.**
The board's RS485 driver is on and jamming the bus. On the Waveshare 1CH, GPIO21 is the driver enable (active high), and direction is not automatic. A firmware that never drives GPIO21 leaves it floating, which can turn the driver on. Disconnect A/B at once. Then make sure the firmware holds GPIO21 low: `flow_control_pin: GPIO21` in the UART config, or an output held low in a listen-only build such as [infinity-sniffer.yaml](../firmware/esphome/infinity-sniffer.yaml). Before reconnecting, fit the 120 Ω jumper and measure A+ to B−: about 0 V is safe, about ±2.8 V means the driver is still on. Remove the jumper afterwards. ([hardware.md](hardware.md#direction-pin-bench-test-2026-11-28))

**The sniffer shows garbage, or no CRC-valid frames.**
Swap A and B; vendors label polarity differently. Check that the 120 Ω jumper is off and the baud rate is 38400 8N1.

**InfinitESP logs many CRC failures or dropped replies.**
About 1% CRC failures is normal here (frames running together). Much more than that usually means the direction pin is wrong. If your board has automatic direction (as on the Waveshare 6CH), switch to InfinitESP's `uart_rmtx`.

**About 12% of thermostat requests are sent twice.**
Normal on this bus: the thermostat retries once when a device doesn't answer in time.

## InfinitESP on old thermostat firmware

**The outdoor unit doesn't show up.**
Some outdoor units answer at 0x0E rather than 0x50–0x52, and InfinitESP matches by class nibble 5 by default. Find the address in a sniffer capture and set `odu_address: 0x0E` (or whatever you see).

**The climate entity stays empty, and `MODE?` or `Z1RT?` answer NAK.**
The thermostat firmware has no table 3B. On CESR131339-06, `REG? 3B02` is refused with code 4. SAM emulation still registers (the wall control lists "Remote access"), but there's no zone data to show. Use direct control through row 3003 ([direct-control.md](direct-control.md)), or a control with firmware 14 or later.

**The thermostat never answers InfinitESP's 3B05 poll in passive mode.**
Same cause: there's no table 3B on -06. It doesn't mean reads are blocked; `REG? 0104` from 0x93 is answered.

**Fault history entities stay empty.**
InfinitESP's `fault_history` reads thermostat table 0x42, which UID/UIZ controls don't serve. Read the furnace's own log in row 0317 instead ([register-map.md](register-map.md#furnace-0x40)).

## Raw reads and writes (port 23)

| Reply | Meaning | Fix |
|---|---|---|
| `REG: NAK LOCKED` | `raw_writes` is off | Set `sam_ascii: raw_writes: true` and reflash |
| `REG: NAK BUSY` | Another `REG?`/`REG!`, or InfinitESP's own polling, is in flight. 10–20% of reads during a sweep | Wait about 1 s and retry. Don't run two port-23 tools at once |
| `REG: NAK VAL` | Bad hex or wrong length | Send the whole row as hex |
| `REG: NAK PROT` / `NAK REDACTED` | Protected row | Not writable through InfinitESP |
| `"status":"refused","code":4` | The table doesn't exist on this device | |
| `"status":"refused","code":10` | The row exists but the device won't serve it to a bus client | |
| `"status":"timeout"` | No reply after the board's own retry, about 2 s after the request. Rare on the `local-fixes` firmware. On upstream InfinitESP it took 5 s and hit about 1 in 8 reads ([handoff-2026-11-30-read-timeouts.md](handoff-2026-11-30-read-timeouts.md)) | Retry |

**A write gets `noack`, or the board retries 2–3 times.**
Writes took up to 3 attempts and about 20 s here. Allow 40 s, then retry the whole read-modify-write. Trust the `readback`, not the ACK.

**A write gets no ACK and no NAK, and nothing changes.**
The row was short. Writes must send the full row, including its first 3 bytes (`00 00 01` on 3003), which look like a header but are row data. A 125-byte write to 3003 was silently ignored.

**The wall display didn't change after a write.**
Check the readback first. If you changed setpoints with hold off, the schedule overrode them: set hold on in the same write.

**Row 3006's fan byte disagrees with 3003.**
3006 mirrors fan changes made at the wall only. The control follows 3003; ignore 3006.

**Port 23 drops the connection.**
Idle clients are closed after 300 s. Reconnect, or keep the session active. Skip the ASCII-art banner the board sends on connect.

## ESPHome and Home Assistant

**The board reboots every 15 minutes.**
ESPHome reboots when no Home Assistant API client connects within `reboot_timeout` (15 min by default). Add the device in HA, or set `api: reboot_timeout: 0s` while testing.

**No logs over USB.**
Both configs set `logger.baud_rate: 0`. Read logs over WiFi: `esphome logs <config> --device $INFINITY_HOST`.

**`esphome upload` flashed the old firmware.**
`upload` reuses the last build. Run `compile` first, or use `run`.

**OTA upload warns about falling back to plaintext.**
Neither config sets an OTA password, so the upload falls back after the encrypted handshake fails. That fallback is removed in ESPHome 2027.3.0; set an OTA password before then.

**Entity IDs in HA have a `_2` suffix.**
Another device in HA already used the same name. Rename one of them.

## HVAC

**Fault 33 (limit circuit) after flashing.**
HVAC power was cut while the furnace was heating. The fault cleared on its own. Before flashing or rebooting with HVAC power off, turn the system off at the wall and wait for the blower to stop.

**Masked capture frames fail CRC checks.**
Expected. `tools/mask_serials.py` replaces serial bytes in the frames, which breaks their CRCs.
