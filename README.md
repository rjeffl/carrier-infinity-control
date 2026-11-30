# Carrier Infinity Control

Home Assistant control of an older Carrier Infinity HVAC system whose thermostat firmware is too old for the usual integrations.

The system has a non-touch Infinity wall control (SYSTXCCUID01) on firmware **CESR131339-06**. [InfinitESP](https://github.com/nebulous/infinitesp), the ESPHome-based bridge this project builds on, needs firmware 14 or later for its System Access Module (SAM) emulation. This project tested how far -06 can go on the ABCD RS485 bus and found a working path around the gap. The wall control stays in place as the bus master and the local control throughout.

## Hardware

- **Bridge:** a [Waveshare ESP32-S3-Relay-1CH](https://www.waveshare.com/wiki/ESP32-S3-Relay-1CH) on the ABCD bus, running InfinitESP on ESPHome, connected to Home Assistant over WiFi.
- **Equipment:** a variable-speed gas furnace (58CVA) and an outdoor unit that sits at bus address 0x0E rather than the usual 0x5x.
- See [docs/hardware.md](docs/hardware.md) for the pinout, wiring and power.

## Results

| Test | Result |
|---|---|
| Listen-only sniffing of the bus | **Works.** CRC-valid frames from the thermostat, furnace and outdoor unit |
| InfinitESP passive mode | **Works.** Furnace and outdoor-unit sensors read correctly in Home Assistant |
| SAM emulation (address 0x92) | **Registers but gets no data.** -06 lists the board as "Remote access" but doesn't serve table 3B (zone state and setpoints), so InfinitESP's climate entity stays empty |
| Direct register control (row 3003) | **Works.** Mode, heat and cool setpoints, hold and fan all write and persist through power cycles, and the wall display follows |

The key finding: on -06 the live control state sits in thermostat **row 3003**, and room and outdoor temperatures in **row 3120**. Both can be read, and 3003 written, from bus address 0x93 using InfinitESP's raw register commands (`REG?` / `REG!` with `raw_writes: true`). Writes must send the full 128-byte row. See [docs/direct-control.md](docs/direct-control.md) for the byte map.

A Home Assistant custom integration built on that path is specified in [docs/ha-integration.md](docs/ha-integration.md). Current progress is in [docs/project-log.md](docs/project-log.md).

## Docs

| Doc | Contents |
|---|---|
| [docs/setup.md](docs/setup.md) | Local values, ESPHome install, flashing the sniffer, masking captures |
| [docs/protocol.md](docs/protocol.md) | ABCD bus primer: wiring, addresses, frame format, CRC, tables and rows |
| [docs/register-map.md](docs/register-map.md) | Every -06 thermostat, furnace and outdoor-unit row decoded so far |
| [docs/troubleshooting.md](docs/troubleshooting.md) | Problems hit along the way and their fixes |
| [docs/alternatives.md](docs/alternatives.md) | The integration options considered and why InfinitESP was chosen |
| [docs/hardware.md](docs/hardware.md) | Board pinout, ABCD wiring, power (USB as installed; 24 VAC option) |
| [docs/test-plan.md](docs/test-plan.md) | Staged sniff-and-test procedure, with results for each stage |
| [docs/direct-control.md](docs/direct-control.md) | Why the SAM gets no data on -06, the tables -06 serves, and the row 3003 byte map |
| [docs/ha-integration.md](docs/ha-integration.md) | Spec for the HA custom integration, including diagnostics and the furnace fault log |
| [docs/thermostat-replacement.md](docs/thermostat-replacement.md) | Whether the ESP could replace the wall control |
| [docs/project-log.md](docs/project-log.md) | Status, handoff notes and next steps |

## Repo contents

- [firmware/esphome/infinity-sniffer.yaml](firmware/esphome/infinity-sniffer.yaml): listen-only bus sniffer for the Waveshare board. It holds the RS485 driver-enable pin low so it can never transmit.
- [firmware/esphome/carrier-infinity.example.yaml](firmware/esphome/carrier-infinity.example.yaml): the production InfinitESP config, sanitized, with `odu_address`, `sam_address` and `raw_writes` set for this system.
- [tools/decode_frames.py](tools/decode_frames.py): decodes ABCD frames and checks CRCs in sniffer logs.
- [tools/regdump.py](tools/regdump.py): reads and diffs register rows through InfinitESP's SAM ASCII port.
- [tools/regwrite.py](tools/regwrite.py): read-modify-write of one register row. It refuses the rows that hold serials and the dealer phone.
- [tools/mask_serials.py](tools/mask_serials.py): masks serials and network identifiers in captures before they're committed.
- [captures/](captures/): bus captures from each test stage, with serials and network identifiers masked. Masked frames no longer pass CRC checks.

## Safety

Writing to an HVAC bus can upset or lock out the thermostat. If you try any of this on your own system:
- Start listen-only, and measure the RS485 lines before connecting (see Stage 2 in [docs/test-plan.md](docs/test-plan.md)). A floating driver-enable pin jams the bus.
- Make one write at a time, standing at the wall control, and read the row fresh right before each write.
- Never enable zone-controller or NIM emulation on a system that has no such hardware.
- Don't cut HVAC power while the furnace is heating; it caused a limit-circuit fault here.

## Acknowledgments

- [InfinitESP](https://github.com/nebulous/infinitesp) by nebulous, which does the bus work.
- [Infinitive](https://github.com/acd/infinitive), whose table map helped decode -06.

## License

[MIT](LICENSE). The example InfinitESP config is adapted from InfinitESP (MIT); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
