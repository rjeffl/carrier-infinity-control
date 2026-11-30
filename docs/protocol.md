# ABCD bus protocol primer

A short reference for the Carrier Infinity (and Bryant Evolution) ABCD bus, as observed on this system and as used by [InfinitESP](https://github.com/nebulous/infinitesp) and [Infinitive](https://github.com/acd/infinitive). It covers what you need to read the captures and tools in this repo. For the rows this thermostat serves, see [register-map.md](register-map.md).

## Wiring and physical layer

| Terminal | Signal |
|---|---|
| A | RS485 data + |
| B | RS485 data − |
| C | 24 VAC common (ground reference) |
| D | 24 VAC hot |

- RS485, half duplex, **38400 baud, 8N1**.
- Every device shares the same pair. Only one device may drive it at a time, so a transceiver whose driver is left on (for example a floating DE pin) jams the whole bus. See [hardware.md](hardware.md).
- The bus is already terminated by the installed equipment. Don't add a 120 Ω terminator.

## Bus roles

The **thermostat (wall control) is the bus master**. It polls the other devices in turn and writes commands to them; they only answer. Other devices may talk only when they are addressed, or, for a SAM, when the thermostat polls it. InfinitESP's raw register commands send from address **0x93**, a spare address the thermostat doesn't poll; the thermostat still answers its reads and writes.

## Addresses

| Address | Device | On this system |
|---|---|---|
| 0x20 | Thermostat (UID/UIZ wall control) | Yes |
| 0x40, 0x42 | Indoor unit (furnace or fan coil) | 0x40, a variable-speed furnace |
| 0x50–0x52 | Outdoor unit (class nibble 5) | No |
| 0x0E | Outdoor unit that answers table 3E | Yes. InfinitESP needs `odu_address: 0x0E` |
| 0x41 | Unknown. Written by the thermostat, read by the furnace, never replies | Seen |
| 0x60, 0x61 | Zone controller | No |
| 0x80 | Network interface module (NIM) | No |
| 0x92 | System Access Module (SAM) | InfinitESP emulates it |
| 0x93 | Spare address used by InfinitESP for raw reads and writes | InfinitESP |
| 0xF1 | Broadcast | |

The high nibble is the device class. Some tools match outdoor units by class 5, which is why the 0x0E unit here needs an explicit address.

## Frame format

```
dst  dst_bus  src  src_bus  len  pid  ext  func  payload[len]  crc16
 1      1      1      1      1    1    1     1     len bytes     2
```

- `dst` and `src` are the addresses above. `dst_bus` and `src_bus` are `01` on this system.
- `len` is the payload length only. A frame is 8 header bytes + `len` + 2 CRC bytes.
- `pid` and `ext` are `00` in every frame captured here.
- **CRC:** CRC-16/ARC (polynomial 0xA001 reflected, initial value 0x0000) over the header and payload, sent **little-endian**. `tools/decode_frames.py` tries four variants and every frame on this bus validated as `arc-le`.

### Function codes

| Code | Name | Payload |
|---|---|---|
| 0x0B | READ | 3-byte register: `00 TT RR` |
| 0x06 | ACK | For a read: the register, then the row data. For a write: a single `00` |
| 0x0C | WRITE | The register, then the row data |
| 0x15 | NAK | An exception code. InfinitESP reports `4` for "table doesn't exist" |
| 0x1E | ALARM | Seen in the literature; not seen on this bus |

## Tables and rows

Data is organized as **tables** of **rows**. A register is written as four hex digits, table then row: `3003` is table 0x30, row 0x03. On the wire it is three bytes, `00 30 03`.

Row 01 of most tables is a header with the table's name (for example `DEVCONFG`, `EECONFIG`), its size and its row count. InfinitESP's `SCAN?` reads these to list the tables a device serves.

A write replaces the **whole row**. There's no partial-row write: a shorter payload is ignored with no ACK and no NAK.

### Byte offsets

The docs in this repo count row bytes two ways:
- **Row index:** from byte 0 of the row, exactly as `REG?` returns it. [ha-integration.md](ha-integration.md) uses this.
- **Doc offset:** row index minus 3. [direct-control.md](direct-control.md) and `tools/regwrite.py` use this, because the first 3 bytes were once mistaken for a table/row echo. They are real row data and must be included in writes.

[register-map.md](register-map.md) gives both.

## Example exchange

Two frames from `captures/stage2-2026-11-28-raw.log`: the thermostat writing row 0403 to device 0x41, and the furnace acknowledging one of the thermostat's writes to it:

```
41 01 20 01 07 00 00 0C | 00 04 03 00 01 01 00 | 0C A7    WRITE 0403, 4 data bytes
20 01 40 01 01 00 00 06 | 00                   | 26 78    ACK to a write
```

## InfinitESP's ports

InfinitESP exposes the bus on two TCP ports:

| Port | Protocol | Use |
|---|---|---|
| 23 | SAM ASCII: line commands such as `REPORT?`, `SCAN? 20`, `REG? 3003` and `REG! 3003 <hex>` | Reads and writes. `REG!` needs `raw_writes: true` |
| 2373 | JSONL, one bus frame per line, with serials removed | Watching traffic |

The port 23 reply format is in [ha-integration.md](ha-integration.md#port-23-protocol).

## Further reading

- InfinitESP `docs/sam-ascii.md` and `docs/entity-reference.md`
- Infinitive [`infinity/tables.go`](https://github.com/acd/infinitive/blob/master/infinity/tables.go), the most complete public table map for newer firmware
- [Infinitude](https://github.com/nebulous/infinitude) and [finitude](https://github.com/dulitz/finitude)
