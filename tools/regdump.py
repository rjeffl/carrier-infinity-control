#!/usr/bin/env python3
"""Read thermostat (or any device) registers through InfinitESP's SAM ASCII port.

Each register is read with `REG? <reg>`, which the board sends from bus
address 0x93. These are reads only.

    python3 tools/regdump.py OUT.json 3003 3120 3124 [--host HOST]   # default: $INFINITY_HOST
    python3 tools/regdump.py --diff A.json B.json

Output maps each register to InfinitESP's JSONL reply event, or to null on
a timeout. The data field is the full row in hex (no table/row echo).
Byte offsets in docs/direct-control.md count from byte 3 of it.

Rows 3004 and 3006 hold the thermostat serial and the dealer phone.
captures/*.json is gitignored, so keep dumps there.
"""
import argparse
import json
import os
import socket
import time


def dump(host, regs, timeout=3.0):
    s = socket.create_connection((host, 23), timeout=5)
    s.settimeout(0.2)
    buf = b""

    def wait_reply(t, want=b""):
        nonlocal buf
        end = time.time() + t
        while time.time() < end:
            try:
                d = s.recv(65536)
                if d:
                    buf += d
            except socket.timeout:
                pass
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.strip()
                if line.startswith(b"{") and b'"reply"' in line and want in line:
                    return json.loads(line)
        return None

    wait_reply(1.0)  # drain the banner
    out = {}
    for r in regs:
        s.sendall(f"REG? {r}\r\n".encode())
        out[r] = wait_reply(timeout, f'"reg":"{r}"'.encode())
    s.close()
    return out


def row(v):
    return bytes.fromhex(v["data"][6:]) if v and v.get("status") == "ok" else None


def diff(a, b):
    for r in a:
        x, y = row(a.get(r)), row(b.get(r))
        if x is None or y is None:
            continue
        d = [(i, x[i], y[i]) for i in range(min(len(x), len(y))) if x[i] != y[i]]
        if d:
            print(r, " ".join(f"b{i}:{p:02X}->{q:02X}" for i, p, q in d))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("INFINITY_HOST", "carrier-infinity.local"))
    ap.add_argument("--diff", action="store_true")
    ap.add_argument("args", nargs="+")
    o = ap.parse_args()
    if o.diff:
        diff(*(json.load(open(p)) for p in o.args[:2]))
    else:
        res = dump(o.host, o.args[1:])
        json.dump(res, open(o.args[0], "w"), indent=0)
        ok = sum(1 for v in res.values() if v and v.get("status") == "ok")
        print(f"{ok}/{len(res)} ok")
