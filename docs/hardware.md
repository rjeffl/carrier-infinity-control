# Hardware: Waveshare ESP32-S3-Relay-1CH on the Infinity ABCD bus

## Board facts

The **Verified?** column says where each fact comes from: the Waveshare wiki, the schematic PDF, or the board itself (confirmed). Schematic readings come from a dense, low-resolution page and are **unconfirmed** until checked on the bench.

| Item | Value | Verified? |
|---|---|---|
| MCU | ESP32-S3R8 (8 MB embedded PSRAM), 16 MB flash | **Confirmed** by esptool at flash time (2026-11-27) |
| Network | WiFi, with a DHCP reservation on the router | Confirmed |
| USB | Native USB-Serial/JTAG (`/dev/cu.usbmodem*`). Flashing works without the BOOT button | Confirmed |
| Power in | **5 V DC only**, on the screw terminal or USB-C | Wiki |
| RS485 transceiver | SP3485EN behind a π131M31 digital isolator and a B0505S isolated DC-DC | Schematic |
| RS485 protection | TVS diodes, PTC fuses, SM712 | Schematic |
| 120 Ω termination | Fitted but disconnected; enabled by a jumper | Wiki |
| RS485 TX / RX | GPIO17 / GPIO18. GPIO17 sets the driver's output level (bench-confirmed). GPIO18 as RX is unconfirmed until frames are seen | GPIO17 **confirmed** 2026-11-28; GPIO18 unconfirmed |
| RS485 direction | **GPIO21 is DE, active high.** Direction is **not** automatic. Use `flow_control_pin: GPIO21`; `uart_rmtx` is not needed | **Confirmed** 2026-11-28 (see bench test below) |
| RS485 bias | About 4.7 kΩ pull-up on A and pull-down on B (weak). Unloaded A/B reads about +3.2 V even with the driver off | Measured 2026-11-28 |
| Relay | `CH1`, apparently GPIO47 (1NO, 10 A) | **Unconfirmed** |
| RTC | PCF85063 on I²C, around GPIO38–40 | Unconfirmed |

### Direction-pin bench test (2026-11-28)

Board on USB, not on the bus. A+ to B−, red lead on A+.

| GPIO17 | GPIO21 | Open circuit | With 120 Ω jumper |
|---|---|---|---|
| high | low | +3.2 V | +0.04 V |
| high | high | +3.3 V | +2.8 V |
| low | low | +3.2 V | +0.04 V |
| low | high | −3.3 V | −2.8 V |

GPIO21 high turns the driver on, and GPIO17 then sets the line level. With GPIO21 low the driver is off, and only the weak bias remains. Floating GPIO17/GPIO21 caused the Stage 2 critical error. An open-circuit reading can't tell bias from drive, so check with a load.

**Boot window:** GPIO21 floats from power-on or reset until the firmware sets it low, when the UART is set up early in boot. A 10 kΩ pull-down from GPIO21 to GND would close that gap.

**Decision (2026-11-28): no pull-down mod.** GPIO21 runs to the transceiver on the board, and there's no layout, adequate schematic or silkscreen to locate a fitting point on the SMD PCB, so the mod isn't practical. The window looks small enough to accept:
- The board boots well before it transmits. The blue LED starts flashing for bus traffic about 5 s after power-up, and GPIO21 is set low before that.
- Several OTA reboots on the live bus (Stages 3 and 4, and the 2026-11-28 write prep) caused no wall-control errors. The one bus jam (Stage 2, attempt 1) came from firmware that never drove GPIO21 at all.

Remaining risk: a firmware that boot-loops, or one that never drives GPIO21 low, would float it repeatedly or permanently. After a bad flash, if the wall control shows errors, disconnect A/B first. Bench first-boots still connect A/B only after boot.

Bench check: with the sniffer firmware running and the bus connected, the blue RX LED should flicker steadily. If GPIO21 is in fact a DE pin, use it as `flow_control_pin` in ESPHome and skip InfinitESP's `uart_rmtx` workaround. If direction is automatic, as on the 6CH, and you see dropped replies, use `uart_rmtx`.

## ABCD terminal mapping

| Carrier terminal | Signal | Connects to |
|---|---|---|
| A | RS485 data + | Board **A+** |
| B | RS485 data − | Board **B−** |
| C | 24 VAC common | Optional board GND; 24VAC-to-5VDC converter input if powering from the bus |
| D | 24 VAC hot | Not connected with USB power; converter input otherwise |

If the sniffer shows only garbage or CRC failures, swap A and B. Polarity labels differ between vendors.

**Leave the 120 Ω termination jumper OFF.** The Infinity bus is already set up by Carrier, and an extra terminator in the middle of the bus loads it.

## Power

**As installed:** the board runs from a standard USB power adapter and a USB-A to USB-C cable. That was what was on hand, and it seems adequate so far. Only A and B (and optionally C as ground) go to the bus. This keeps the board off the furnace transformer's limited VA budget, at the cost of needing an outlet near the ABCD terminals.

### Optional: powering from the 24 VAC on C/D

Not done here. The board accepts only 5 V, so you need a converter between C/D and the board:

- **Option 1 (simplest):** an off-the-shelf "AC 24V to DC 5V" module. Pick one rated for at least 1 A, with input up to 30 VAC, and preferably isolated.
- **Option 2:** a bridge rectifier, a capacitor of 470 µF or more, and a 5 V buck converter rated for **≥ 50 V input**. With a lightly loaded transformer, 24 VAC nominal rectifies to roughly 34–40 V DC, so the margin matters. A suitable buck is a Pololu D36V28F5 or similar.
- Put a 1 A fuse or PTC in series with D.
- The RS485 side is galvanically isolated on the board. The ESP's ground can therefore share C through a non-isolated converter without tying the logic ground to the RS485 reference.
- The furnace transformer's VA budget is small (typically 40 VA, shared with the gas valve, the thermostat, and the outdoor unit's controls). An ESP32-S3 on WiFi draws about 1–2 W, which is fine, but don't add other heavy loads.

With USB power, whether on the bench or installed, connect **only A/B** (and GND, if you choose to).

## Physical install

Connect at the furnace or fan coil ABCD terminal strip. That point is usually the easiest place to get power (USB or 24 VAC), and it is closer to the WiFi access point than the inside of a wall. Use the same 4-conductor thermostat wire the bus already uses. Keep the stub short; under 3 m is good practice for 38400 baud on an unterminated stub.

## Onboard relay

The relay isn't needed for bus control. Possible uses: a dry contact for a humidifier, a whole-house fan, or an alarm input. Do not wire it in parallel with W/Y/G on a communicating system.
