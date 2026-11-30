# Integration alternatives

Research date: 2026-11-27.

## Constraints

- The system is an older Carrier Infinity with a non-touch wall control, probably SYSTXCCUID01 or SYSTXCCUIZ01.
- The existing thermostat stays in place and stays the bus master. Any new device joins the ABCD bus as a peer.
- The bridge is a Waveshare ESP32-S3-Relay-1CH reaching Home Assistant over WiFi.
- The goal is full HVAC control in HA: mode, setpoints, fan, hold, and sensors.

## How control works on the ABCD bus

The wall control owns the system. It polls the furnace or fan coil, the outdoor unit, and any zone boards over RS485 at 38400 8N1. Third-party control works by acting as a **System Access Module (SAM)**. The SAM is a Carrier accessory at bus address `0x92` that the thermostat accepts setpoint, mode, fan, and hold changes from. All of the projects below that can write to the bus use this approach. None of them replaces the thermostat, which keeps working as the local manual control. Changes made in HA show up on the wall control, and changes made at the wall control show up in HA.

> The "ESPHome integration" you heard about is **InfinitESP** (`nebulous/infinitesp`). It is a third-party ESPHome firmware, not an official ESPHome component. It does apply to this system, with the caveats below.

## Options

| # | Option | Runs on | HA path | Write control | Fits the constraints? | Effort |
|---|---|---|---|---|---|---|
| **A** | **InfinitESP**: ESPHome SAM emulator | The ESP32 itself | ESPHome native API; climate entity per zone, plus sensors | Yes: setpoints, mode, fan, hold, vacation, clock | **Yes.** Targets "legacy UID/UIZ controls with firmware 14+" | Low to medium |
| B | Infinitive (Go) with an RS485 adapter | Raspberry Pi or other Linux host; the ESP could act as a TCP serial bridge | REST API, or MQTT via community forks and HA custom components | Yes: setpoints, mode, fan, hold. Multi-zone is partial | Yes. It is the project written for non-touch thermostats | Medium. Needs a host, unmaintained since 2018 |
| C | Infinitude with `EMULATE_SAM=1` and the ESP as a serial-over-TCP bridge (`SERIAL_SOCKET`) | Docker host, with the ESP as a "dumb" bridge | MQTT Discovery | Yes, but the serial SAM path is described as experimental | Partly. Its main path is a cloud proxy for *Touch* thermostats | Medium. Needs a host and an MQTT broker |
| D | Custom ESPHome component written from scratch from the protocol notes | The ESP32 | ESPHome native API | Whatever you implement | Yes | High. This repeats InfinitESP's reverse-engineering work |
| E | A real Carrier SAM (SYSTXCCSAM01) plus an RS232-to-WiFi bridge | SAM and an ESP | Custom, over the SAM's ASCII protocol | Yes | Yes | Medium. The SAM is discontinued and costs about $150–300 used |
| F | Replace the wall control with an Infinity Touch or Côr, plus Infinitude or the `carrier_api` cloud integration | Host or cloud | MQTT or cloud | Yes | **No.** It replaces the existing thermostat | Low software effort, high cost |
| G | Read-only monitoring with finitude, or a listen-only ESP | ESP or host | Prometheus, or ESPHome sensors | No | Yes, but it does not meet the control goal | Low |
| H | Bypass the bus with conventional relay control (R/W/Y/G) | ESP relays | ESPHome | Yes | **No.** It loses the communicating features and fights the Infinity control | — |

### Notes per option

**A. InfinitESP:** ESPHome 2026.1 or newer, esp-idf framework, MIT license. As of this research the repo had about 160 commits, no tagged releases, and the author confirmed only their own system. It reads zone temperatures, setpoints, mode, fan, hold, outdoor temperature, blower RPM and CFM, staging, faults, and more. It writes through a 3B03 change notification followed by a data write. It also offers a SAM-ASCII TCP port (23) and a JSONL bus-capture port (2373), which are useful for debugging. Hazards it documents:

- Only one device may use `0x92`. Do not also run Infinitive or Infinitude in SAM mode, and do not use it alongside a physical SAM.
- After a new SAM appears on the bus, the thermostat may need to be **recommissioned**.
- Do **not** enable zone-controller emulation (`0x60`) on a system that has no real zone board.
- Some firmware builds reject mode `OFF`, and the displayed-zone writes behave differently on UID/UIZ than on Touch controls.
- The author's board (Waveshare **Relay-6CH**) uses an auto-direction transceiver that drops out at 38400 baud. The bundled `uart_rmtx` component works around this. The 1CH's direction control differs; see [hardware.md](hardware.md).

**B. Infinitive:** This is the project that Infinitude's own README points to for "older non-touch thermostats." It is proven but stale, and it needs a Linux host plus an RS485 adapter. You could keep the ESP as a WiFi serial bridge, but Infinitive expects a local tty, so you would need `socat` or a pty shim. That is more moving parts than option A.

**C. Infinitude:** It has good MQTT Discovery output and supports a TCP serial socket natively. However, the RS485 SAM mode is a side feature of a project built around Touch thermostats.

**E. Physical SAM:** This is the safest protocol-wise because the hardware is Carrier's own, but it is discontinued and adds a second bridge.

## Recommendation: Option A (InfinitESP on the Waveshare 1CH), in phases

1. **Identify the hardware.** Find the wall control's model and firmware version in the thermostat's Service or Model info screen, and confirm the firmware is 14 or later. Note the indoor and outdoor unit models. Confirm that no SAM is installed already.
2. **Power and wire the board, listen only.** Flash [`firmware/esphome/infinity-sniffer.yaml`](../firmware/esphome/infinity-sniffer.yaml), which configures **RX only** and holds the transceiver in receive mode (RX-only alone is not enough on this board; see `docs/test-plan.md` Stage 2). Confirm clean frames at 38400 baud, the correct A/B polarity, and the addresses that are present (`0x20`, `0x40`, `0x50`, …).
3. **Run InfinitESP with read-only sensors.** Check that the values match the wall control.
4. **Enable SAM writes.** Recommission if the thermostat asks. Test each write (setpoint, then mode, then fan, then hold) while standing at the wall control.
5. **Make it the permanent configuration.** If InfinitESP stalls on your firmware, fall back to B or C. The ESP can stay as the bus bridge and a host runs the SAM logic, so the hardware work carries over.

Why A: it is the only option with native HA entities, no extra host, and no MQTT broker, and it runs on the hardware you already have. It is also the most actively developed of the four projects, and its known hazards are documented.

## Sources

- InfinitESP: https://github.com/nebulous/infinitesp
- Infinitive: https://github.com/acd/infinitive
- Infinitude: https://github.com/nebulous/infinitude
- finitude: https://github.com/dulitz/finitude
- HA community thread: https://community.home-assistant.io/t/carrier-bryant-infinitive-integration/119578
- Waveshare wiki: https://www.waveshare.com/wiki/ESP32-S3-Relay-1CH

## Finding: thermostat firmware is CESR131339-06 (2026-11-27)

The wall control reports software **CESR131339-06**, which is revision 6. Carrier released revisions -03, -05, -06, -08, -10 and -12; revisions 7, 9 and 11 never went into production.

- InfinitESP targets UID/UIZ controls with **firmware 14 or later**.
- ELAN's integration note requires **-10 or later** for SAM compatibility, which suggests the SAM interface may be missing or incomplete on -06.

What this means for the plan:

1. Phase 2, the listen-only sniffer, is unaffected. Run it.
2. Then test whether -06 accepts SAM writes at all. If it does not, writes from InfinitESP or Infinitive will be ignored or rejected; this is not expected to harm anything, but it is unverified.
3. If -06 does not accept SAM writes, the options are:
   - Have a dealer reflash the control, if Carrier tooling for the UID is still available.
   - Swap in a used SYSTXCCUID01/UIZ01 that runs -10, -12 or later. It's the same non-touch thermostat with newer firmware, often $50–150 used, and it is the most likely fix.
   - Settle for read-only monitoring (Option G) on -06.

Sources: [ELAN integration note](http://www.elanportal.com/supportdocs/catalog/carrier_infinity.pdf), [Carrier zoning troubleshooting guide](https://manualzz.com/doc/848291/carrier-38tdb-troubleshooting-guide), [HVAC-Talk thread](https://hvac-talk.com/vbb/threads/92375-Carreir-Infinity-Control)
