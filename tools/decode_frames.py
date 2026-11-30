#!/usr/bin/env python3
"""Decode Carrier Infinity ABCD bus frames from infinity-sniffer logs.

Usage:
    esphome logs firmware/esphome/infinity-sniffer.yaml | python3 tools/decode_frames.py
    python3 tools/decode_frames.py capture.log
    python3 tools/decode_frames.py --selftest

Frame layout:
    dst, dst_bus, src, src_bus, len, pid, ext, func, payload[len], crc16

The CRC variant is not documented consistently between sources, so the decoder
tries each candidate variant and reports which one validates on real traffic.
"""
import re
import sys
from collections import Counter

DEVICES = {0x0E: "OutdoorUnit3E",  # 2-stage 38TDB on this system (table 3E)
           0x20: "Thermostat", 0x40: "IndoorUnit", 0x42: "IndoorUnit2", 0x50: "OutdoorUnit",
           0x51: "OutdoorUnit2", 0x52: "OutdoorUnitVS", 0x60: "ZoneCtl", 0x61: "ZoneCtl2",
           0x80: "NIM", 0x92: "SAM", 0x93: "FakeSAM", 0xF1: "Broadcast"}
FUNCS = {0x06: "ACK", 0x0B: "READ", 0x0C: "WRITE", 0x15: "NAK", 0x1E: "ALARM"}
HEADER = 8
HEX_RE = re.compile(r"(?:<<<|>>>)\s*(.*)$")


def crc16(data, init, poly=0xA001):
    crc = init
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ poly if crc & 1 else crc >> 1
    return crc


# (name, init, byte order of the CRC on the wire)
CRC_VARIANTS = [("arc-le", 0x0000, "little"), ("arc-be", 0x0000, "big"),
                ("modbus-le", 0xFFFF, "little"), ("modbus-be", 0xFFFF, "big")]


def check_crc(frame):
    body, tail = frame[:-2], frame[-2:]
    for name, init, order in CRC_VARIANTS:
        if crc16(body, init) == int.from_bytes(tail, order):
            return name
    return None


def frames(stream):
    """Resynchronizing frame splitter: yields (frame_bytes, crc_variant)."""
    buf = bytearray()

    def scan(final):
        while len(buf) >= HEADER + 2:
            total = HEADER + buf[4] + 2
            if len(buf) < total:
                if not final:
                    return  # wait for more bytes
                del buf[0]  # end of input: this can't be a frame start
                continue
            variant = check_crc(buf[:total])
            if variant:
                yield bytes(buf[:total]), variant
                del buf[:total]
            else:
                del buf[0]  # skip one byte and try to resync

    for chunk in stream:
        buf.extend(chunk)
        yield from scan(False)
    yield from scan(True)


def describe(frame):
    dst, src, n, func = frame[0], frame[2], frame[4], frame[7]
    payload = frame[HEADER:HEADER + n]
    reg = ""
    if func in (0x0B, 0x0C, 0x06) and len(payload) >= 3:
        reg = f" reg={payload[0]:02X}{payload[1]:02X}{payload[2]:02X}"
    name = lambda a: DEVICES.get(a, f"0x{a:02X}")
    return (f"{name(src):>12} -> {name(dst):<12} {FUNCS.get(func, f'F{func:02X}'):<5}"
            f" len={n:<3}{reg}  {payload.hex(' ')}")


def read_bytes(lines):
    for line in lines:
        m = HEX_RE.search(line)
        if not m:
            continue
        toks = re.findall(r"\b[0-9A-Fa-f]{2}\b", m.group(1))
        if toks:
            yield bytes(int(t, 16) for t in toks)


def selftest():
    body = bytes([0x40, 0x01, 0x20, 0x01, 0x03, 0x00, 0x00, 0x0B, 0x00, 0x03, 0x02])
    for name, init, order in CRC_VARIANTS:
        f = body + crc16(body, init).to_bytes(2, order)
        got = list(frames([b"\x00\xff" + f]))
        assert got and got[0][0] == f, name
    print("selftest ok")


def main():
    if "--selftest" in sys.argv:
        return selftest()
    src = open(sys.argv[1]) if len(sys.argv) > 1 else sys.stdin
    seen_dev, seen_crc = Counter(), Counter()
    try:
        for f, variant in frames(read_bytes(src)):
            seen_crc[variant] += 1
            seen_dev[f[2]] += 1
            print(describe(f), flush=True)
    except KeyboardInterrupt:
        pass
    print("\n# CRC variants:", dict(seen_crc), file=sys.stderr)
    print("# Sources:", {DEVICES.get(a, hex(a)): c for a, c in seen_dev.items()}, file=sys.stderr)


if __name__ == "__main__":
    main()
