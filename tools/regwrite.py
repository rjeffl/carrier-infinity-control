#!/usr/bin/env python3
"""Read-modify-write one register row through InfinitESP's `REG!` (needs raw_writes).

Reads the row fresh, applies byte edits, writes the full row, then prints every
JSONL event (queued / write ack / readback) and the readback diff.

    python3 tools/regwrite.py 3003                 # write back unchanged
    python3 tools/regwrite.py 3003 13=49           # heat setpoint byte -> 0x49
    python3 tools/regwrite.py 3003 13=49 --dry-run # show the change, send nothing

Edits are offset=hexvalue, offsets counted from the first row byte (as in
docs/direct-control.md). Rows are logged to captures/writes-<date>.jsonl, which
is gitignored-safe only for rows without serials: never use this on 3004/3006.
"""
import argparse
import datetime
import json
import os
import socket
import time

PRIVATE = {"3004", "3006"}
# docs/direct-control.md counts offsets after the row's first 3 bytes
# (written when they were taken for a table/row echo). Edits use doc offsets.
DOC_OFFSET = 3


class Port:
    def __init__(self, host):
        self.s = socket.create_connection((host, 23), timeout=5)
        self.s.settimeout(0.2)
        self.buf = b""
        self.events(1.0)  # drain banner

    def send(self, line):
        self.s.sendall(line.encode() + b"\r\n")

    def events(self, t, until=None):
        out, end = [], time.time() + t
        while time.time() < end:
            try:
                d = self.s.recv(65536)
                if d:
                    self.buf += d
            except socket.timeout:
                pass
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                line = line.strip()
                if not line:
                    continue
                ev = json.loads(line) if line.startswith(b"{") else {"text": line.decode(errors="replace")}
                out.append(ev)
                if until and until(ev):
                    return out
        return out


def read_row(p, reg):
    p.send(f"REG? {reg}")
    evs = p.events(4.0, lambda e: e.get("ev") == "reply" and e.get("reg") == reg)
    rep = next((e for e in evs if e.get("ev") == "reply" and e.get("reg") == reg), None)
    if not rep or rep.get("status") != "ok":
        raise SystemExit(f"read {reg} failed: {rep or 'timeout'}")
    return bytes.fromhex(rep["data"])  # full row: REG? data carries no table/row echo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reg")
    ap.add_argument("edits", nargs="*")
    ap.add_argument("--host", default=os.environ.get("INFINITY_HOST", "carrier-infinity.local"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--wait", type=float, default=15.0)
    o = ap.parse_args()
    reg = o.reg.upper()
    if reg in PRIVATE:
        raise SystemExit(f"{reg} holds private data; not writing it with this tool")

    p = Port(o.host)
    before = read_row(p, reg)
    new = bytearray(before)
    for e in o.edits:
        off, val = e.split("=")
        new[int(off) + DOC_OFFSET] = int(val, 16)
    changed = [(i, before[i], new[i]) for i in range(len(new)) if before[i] != new[i]]
    print(f"{reg} len {len(before)}; changes: " + (" ".join(f"b{i-DOC_OFFSET}:{a:02X}->{b:02X}" for i, a, b in changed) or "none (unchanged write)"))
    if o.dry_run:
        return

    p.send(f"REG! {reg} {new.hex().upper()}")
    evs = p.events(o.wait, lambda e: e.get("ev") == "readback" or "NAK" in e.get("text", ""))
    for e in evs:
        print(json.dumps(e) if "text" not in e else e["text"])
    rb = next((e for e in evs if e.get("ev") == "readback"), None)
    after = bytes.fromhex(rb["data"]) if rb and rb.get("data") else read_row(p, reg)
    diff = [(i, before[i], after[i]) for i in range(min(len(before), len(after))) if before[i] != after[i]]
    print("readback vs before: " + (" ".join(f"b{i-DOC_OFFSET}:{a:02X}->{b:02X}" for i, a, b in diff) or "identical"))
    print("readback matches written row:", after == bytes(new))
    with open(f"captures/writes-{datetime.date.today()}.jsonl", "a") as f:
        f.write(json.dumps({"ts": time.time(), "reg": reg, "before": before.hex(), "written": new.hex(),
                            "after": after.hex(), "events": evs}) + "\n")


if __name__ == "__main__":
    main()
