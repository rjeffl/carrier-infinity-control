#!/usr/bin/env python3
"""Mask equipment serial numbers in capture files before committing them.

This repo is public. The serials themselves live in `tools/.serials`, which
is gitignored, one per line. Each serial keeps its first 4 characters (the
week and year) and the rest become X. The tool matches ASCII, hex and
space-separated hex, plus the 6-character tail that the sniffer log
sometimes splits onto the next line.

It also masks private IPv4 addresses (10/8, 172.16/12, 192.168/16) as
`<ip>` and MAC addresses as `XX:XX:XX:XX:XX:XX`, and
WiFi SSIDs in ESPHome log lines.

    python3 tools/mask_serials.py captures/            # rewrite files in place
    python3 tools/mask_serials.py --check captures/    # exit 1 if any remain

Masked frames no longer pass CRC checks in tools/decode_frames.py.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def forms(b):
    return [b, b.hex().encode(), b.hex().upper().encode(),
            " ".join(f"{c:02x}" for c in b).encode(),
            " ".join(f"{c:02X}" for c in b).encode()]


def pairs(serials):
    out = []
    for s in serials:
        m = s[:4] + "X" * (len(s) - 4)
        out += list(zip(forms(s.encode()), forms(m.encode())))
        tail, mtail = s[-6:].encode(), b"X" * 6
        for f in (lambda x: " ".join(f"{c:02X}" for c in x), lambda x: " ".join(f"{c:02x}" for c in x)):
            out.append((f(tail).encode() + b" 00", f(mtail).encode() + b" 00"))
    return out


NET = [
    (re.compile(rb"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}\b"), b"<ip>"),
    (re.compile(rb"(?<![B])SSID: '[^'\r\n]*'"), b"SSID: '<ssid>'"),
    (re.compile(rb"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b"), b"XX:XX:XX:XX:XX:XX"),
]


def main(argv):
    check = "--check" in argv
    roots = [a for a in argv if a != "--check"]
    serials = [l.strip() for l in open(os.path.join(HERE, ".serials")) if l.strip()]
    P = pairs(serials)
    found = False
    for root in roots:
        files = [root] if os.path.isfile(root) else [
            os.path.join(dp, n) for dp, _, fn in os.walk(root) for n in fn]
        for p in files:
            if True:
                d = open(p, "rb").read()
                o = d
                for a, b in P:
                    d = d.replace(a, b)
                for rx, rep in NET:
                    d = rx.sub(rep, d)
                if d != o:
                    found = True
                    print(("unmasked: " if check else "masked: ") + p)
                    if not check:
                        open(p, "wb").write(d)
    return 1 if (check and found) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
