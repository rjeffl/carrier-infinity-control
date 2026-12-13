#!/usr/bin/env python3
"""Watch the board's bus-capture port (TCP 2373) and score every read sent from 0x93.

Listen-only: it never connects to port 23 and never sends anything to the board,
so it can run while the HA integration polls. Use it to check the REG? fix in
rjeffl/infinitesp `local-fixes` over a long run, and to catch a bus retry.

    python3 tools/reg_monitor.py [--host HOST] [--hours 24] [--out captures/monitor]
    python3 tools/reg_monitor.py --summarize captures/monitor/<run>

HOST defaults to $INFINITY_HOST. Each run writes a folder under --out:
  summary.jsonl  one line per hour, plus a final line, with the counts below
  events.jsonl   one line per miss, retry or close_tx read, with the bus frames
                 around it

Counts, for reads from 0x93 (the board's REG? and SCAN? seat):
  reads          read frames sent from 0x93
  answered       reads that got a REPLY or EXCEPTION from their target within 1.2 s
  missed         reads with no answer
  retries        reads re-sent to the same target and row within 2.5 s of an
                 unanswered one (the firmware's own bus retry, or a client's)
  retry_ok       retries that were answered
  final_miss     misses not followed by a retry (the board reports status: timeout)
  close_tx       reads sent within 200 ms of the board's previous frame (0x92/0x93);
                 the fix should keep this at 0, on firmware that sends "ms"
  min_gap_ms     the smallest gap seen between the board's previous frame and a read
  latency_ms     p50/p95/max reply time for answered reads
  frames         bus frames received (0 for an hour means the stream was silent)
  stalls         times the stream went silent for --stall-s seconds on an open
                 connection; the monitor then reconnects
  stall_s        seconds lost to stalls and disconnects (no frames received)
  ts_only        frames with no "ms" field; if this isn't 0, don't trust close_tx,
                 min_gap_ms, latency_ms.max or a retry's after_ms

Timing uses each frame's "ms" field (the board's millis()). Firmware older than
the bus_jsonl timestamp fix sends only "ts", which is off by up to several
hundred ms across a second boundary: the first frame of each second is always
stamped .000. The monitor falls back to "ts" there and counts ts_only.

Output stays under captures/, which is gitignored for these files. Frames on
port 2373 already have serials and credentials removed.
"""
import argparse
import json
import os
import socket
import statistics
import sys
import time
from collections import deque
from datetime import datetime, timezone

OWN = {"92", "93"}
ANSWER_MS = 1200          # firmware per-try deadline is 1000 ms
RETRY_MAX_MS = 2500
CLOSE_TX_MS = 200
CONTEXT_BEFORE_MS, CONTEXT_AFTER_MS = 600, 1500
STALL_S = 60               # the bus carries several frames a second


class Stalled(Exception):
    pass


def frame_ms(f):
    if f.get("ms") is not None:
        return f["ms"]
    t = f.get("ts")
    if isinstance(t, str):
        return round(datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() * 1000)
    return None


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Scorer:
    def __init__(self, events_path):
        self.events = open(events_path, "a")
        self.recent = deque()          # frames within the context window
        self.pending = []              # reads awaiting an answer
        self.closing = []              # misses waiting for after-context / a retry
        self.close = []                # close_tx reads waiting for after-context
        self.last_own_ms = None
        self.last_t = None
        self.reset()

    def reset(self):
        self.c = dict(reads=0, answered=0, missed=0, retries=0, retry_ok=0, final_miss=0,
                      close_tx=0, min_gap_ms=None, disconnects=0, frames=0, stalls=0, stall_s=0, ts_only=0)
        self.lat = []

    def drop_open(self):
        """Forget reads in flight when the stream breaks, so a gap isn't scored as misses."""
        self.pending, self.closing, self.close = [], [], []
        self.last_own_ms = self.last_t = None
        self.recent.clear()

    def feed(self, f):
        t = f["_t"]
        if self.last_t is not None and t < self.last_t - 1000:
            self.drop_open()           # the board rebooted, or its clock wrapped or stepped
        self.last_t = t
        self.c["frames"] += 1
        if f.get("ms") is None:
            self.c["ts_only"] += 1
        self.recent.append(f)
        while self.recent and t - self.recent[0]["_t"] > CONTEXT_BEFORE_MS + CONTEXT_AFTER_MS + RETRY_MAX_MS:
            self.recent.popleft()

        src, dst, func, reg = f.get("src"), f.get("dst"), f.get("func"), f.get("reg")

        # An answer to a pending read: the newest one, since the board has
        # given up on any earlier read by the time it sends another.
        if dst == "93" and func in ("06", "15"):
            for p in reversed(self.pending):
                if p["dst"] == src and (p["reg"] == reg or func == "15"):
                    p["answered_ms"] = t
                    break

        # A read from the board's 0x93 seat.
        if src == "93" and func == "0B":
            self.c["reads"] += 1
            gap = t - self.last_own_ms if self.last_own_ms is not None else None
            if gap is not None:
                self.c["min_gap_ms"] = gap if self.c["min_gap_ms"] is None else min(self.c["min_gap_ms"], gap)
                if gap < CLOSE_TX_MS:
                    self.c["close_tx"] += 1
            # A read still pending for the same row is already a miss: the board
            # runs one REG? at a time, so it re-sends only after giving up.
            for p in list(self.pending):
                if p["dst"] == dst and p["reg"] == reg:
                    self.pending.remove(p)
                    self.c["missed"] += 1
                    self.closing.append(p)
            retry_of = None
            for m in self.closing:
                if m["dst"] == dst and m["reg"] == reg and t - m["t"] <= RETRY_MAX_MS and not m.get("retry"):
                    retry_of = m
                    break
            p = dict(t=t, dst=dst, reg=reg, gap=gap, retry_of=retry_of, answered_ms=None, ts=f.get("ts"))
            if retry_of:
                retry_of["retry"] = p
                self.c["retries"] += 1
            self.pending.append(p)
            if gap is not None and gap < CLOSE_TX_MS:
                self.close.append(p)

        if src in OWN:
            self.last_own_ms = t

        self.settle(t)

    def settle(self, t):
        still = []
        for p in self.pending:
            if p["answered_ms"] is not None:
                self.c["answered"] += 1
                self.lat.append(p["answered_ms"] - p["t"])
                if p["retry_of"]:
                    self.c["retry_ok"] += 1
            elif t - p["t"] > ANSWER_MS:
                self.c["missed"] += 1
                self.closing.append(p)
            else:
                still.append(p)
        self.pending = still

        keep = []
        for m in self.closing:
            done_by = m["t"] + max(CONTEXT_AFTER_MS, RETRY_MAX_MS) + ANSWER_MS
            if t < done_by:
                keep.append(m)
                continue
            if not m.get("retry"):
                self.c["final_miss"] += 1
            self.write_event(m)
        self.closing = keep

        keep = []
        for p in self.close:
            if t < p["t"] + CONTEXT_AFTER_MS:
                keep.append(p)
            else:
                self.write_event(p, "close_tx")
        self.close = keep

    def write_event(self, m, kind=None):
        r = m.get("retry")
        kind = kind or ("retry_of_miss" if r else "miss_after_retry" if m["retry_of"] else "final_miss")
        lo, hi = m["t"] - CONTEXT_BEFORE_MS, m["t"] + CONTEXT_AFTER_MS
        if r:
            hi = max(hi, r["t"] + ANSWER_MS)
        ctx = [{k: v for k, v in f.items() if k != "_t"} for f in self.recent if lo <= f["_t"] <= hi]
        ev = dict(kind=kind, ts=m["ts"], dst=m["dst"], reg=m["reg"], gap_from_own_tx_ms=m["gap"],
                  retry=None if not r else dict(ts=r["ts"], after_ms=r["t"] - m["t"],
                                                answered=r["answered_ms"] is not None),
                  answered=m["answered_ms"] is not None, context=ctx)
        self.events.write(json.dumps(ev) + "\n")
        self.events.flush()

    def snapshot(self, start, end):
        lat = sorted(self.lat)
        out = dict(start=start, end=end, **self.c)
        if lat:
            out["latency_ms"] = dict(p50=lat[len(lat) // 2], p95=lat[int(len(lat) * 0.95)], max=lat[-1])
        return out


def run(host, hours, out_root, stall_s=STALL_S):
    run_dir = os.path.join(out_root, datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(run_dir, exist_ok=True)
    summary = open(os.path.join(run_dir, "summary.jsonl"), "a")
    sc = Scorer(os.path.join(run_dir, "events.jsonl"))
    totals = None
    print(f"monitoring {host}:2373 for {hours} h -> {run_dir}", flush=True)

    deadline = time.time() + hours * 3600
    hour_start, hour_t = now_iso(), time.time()
    hourly = []

    def flush_hour():
        nonlocal hour_start, hour_t
        snap = sc.snapshot(hour_start, now_iso())
        hourly.append(snap)
        summary.write(json.dumps(snap) + "\n")
        summary.flush()
        print(json.dumps(snap), flush=True)
        sc.reset()
        hour_start, hour_t = now_iso(), time.time()

    backoff = 2
    last_data = None   # time of the last bytes received; None until the first connect
    while time.time() < deadline:
        s = None
        try:
            s = socket.create_connection((host, 2373), timeout=10)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            s.settimeout(min(30, stall_s))
            backoff = 2
            connected = time.time()
            buf = b""
            if last_data is not None:
                gap = time.time() - last_data
                sc.c["stall_s"] += round(gap)
                print(f"{now_iso()} reconnected after {gap:.0f} s without frames", flush=True)
            last_data = time.time()
            while time.time() < deadline:
                try:
                    d = s.recv(65536)
                except socket.timeout:
                    d = None
                if d == b"":
                    raise ConnectionError("closed by board")
                if not d and time.time() - last_data >= stall_s:
                    raise Stalled(f"no data for {time.time() - last_data:.0f} s, "
                                  f"{last_data - connected:.0f} s after connecting")
                if d:
                    last_data = time.time()
                    buf += d
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        line = line.strip()
                        if not line.startswith(b"{"):
                            continue
                        try:
                            f = json.loads(line)
                            f["_t"] = frame_ms(f)
                        except Exception:
                            continue
                        if f["_t"] is not None and "src" in f:
                            sc.feed(f)
                if time.time() - hour_t >= 3600:
                    flush_hour()
            s.close()
        except Stalled as e:
            s.close()
            sc.c["stalls"] += 1
            sc.drop_open()
            print(f"{now_iso()} stream stalled ({e}); reconnecting", flush=True)
        except (OSError, ConnectionError) as e:
            if s:
                s.close()
            sc.c["disconnects"] += 1
            sc.drop_open()
            print(f"{now_iso()} connection lost ({e}); retrying in {backoff} s", flush=True)
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)
            if time.time() - hour_t >= 3600:
                flush_hour()
        except KeyboardInterrupt:
            break
    flush_hour()
    totals = combine(hourly)
    summary.write(json.dumps(dict(final=True, **totals)) + "\n")
    print("TOTAL " + json.dumps(totals), flush=True)


def combine(rows):
    rows = [r for r in rows if not r.get("final")]
    keys = ("reads", "answered", "missed", "retries", "retry_ok", "final_miss", "close_tx", "disconnects",
            "frames", "stalls", "stall_s", "ts_only")
    tot = {k: sum(r.get(k, 0) for r in rows) for k in keys}
    gaps = [r["min_gap_ms"] for r in rows if r.get("min_gap_ms") is not None]
    tot["min_gap_ms"] = min(gaps) if gaps else None
    tot["hours"] = len(rows)
    if rows:
        tot["start"], tot["end"] = rows[0]["start"], rows[-1]["end"]
    return tot


def summarize(run_dir):
    rows = [json.loads(l) for l in open(os.path.join(run_dir, "summary.jsonl"))]
    tot = combine(rows)
    print(json.dumps(tot, indent=1))
    ev_path = os.path.join(run_dir, "events.jsonl")
    if os.path.exists(ev_path):
        evs = [json.loads(l) for l in open(ev_path)]
        kinds = {}
        for e in evs:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        print("events:", kinds)
        for e in evs[:20]:
            r = e["retry"]
            print(f'  {e["ts"]} {e["kind"]:16} {e["dst"]} {e["reg"]} gap={e["gap_from_own_tx_ms"]}'
                  + (f' retry +{r["after_ms"]} ms answered={r["answered"]}' if r else ""))


def replay(path, out_root):
    run_dir = os.path.join(out_root, "replay-" + os.path.basename(path).rsplit(".", 1)[0])
    os.makedirs(run_dir, exist_ok=True)
    for name in ("summary.jsonl", "events.jsonl"):
        open(os.path.join(run_dir, name), "w").close()
    sc = Scorer(os.path.join(run_dir, "events.jsonl"))
    start = None
    last = None
    for line in open(path):
        if not line.startswith("{"):
            continue
        f = json.loads(line)
        f["_t"] = frame_ms(f)
        if f["_t"] is None or "src" not in f:
            continue
        start = start or f.get("ts")
        last = f
        sc.feed(f)
    if last:  # let pending reads and misses age out
        sc.settle(last["_t"] + 10_000)
    snap = sc.snapshot(start, last and last.get("ts"))
    with open(os.path.join(run_dir, "summary.jsonl"), "a") as fh:
        fh.write(json.dumps(snap) + "\n")
    summarize(run_dir)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=os.environ.get("INFINITY_HOST"))
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--out", default="captures/monitor")
    ap.add_argument("--stall-s", type=float, default=STALL_S,
                    help="reconnect after this many seconds with no frames (default %(default)s)")
    ap.add_argument("--summarize", metavar="RUN_DIR")
    ap.add_argument("--replay", metavar="JSONL", help="score a saved port-2373 capture instead of the live port")
    a = ap.parse_args()
    if a.summarize:
        summarize(a.summarize)
        return
    if a.replay:
        replay(a.replay, a.out)
        return
    if not a.host:
        sys.exit("set --host or $INFINITY_HOST")
    run(a.host, a.hours, a.out, a.stall_s)


if __name__ == "__main__":
    main()
