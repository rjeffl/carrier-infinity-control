<!-- Draft, not posted. On hold until the 24 h reg_monitor.py run passes; add its totals and the retry example first. -->

**Title:** `REG?` read can go out a few ms behind the board's own poll, and the reply is lost

## Summary

`diag_service_()` can transmit a `REG?` read in the same `loop()` pass as a poll the board has just sent. The two READ frames reach the thermostat about 4 ms apart, and the thermostat answers at most one of them. The port-23 client then waits the full 5 s `POLL_REPLY_TIMEOUT_MS` for a `status: timeout` reply, and any other `REG?` in that window gets `REG: NAK BUSY`.

In an 8-minute capture, 4 of 34 `REG?` reads got no reply, and 3 of those 4 went out 4 ms after a 0x92 poll. With the patch below, a second 8-minute capture showed 32 of 32 reads answered.

## Setup

| | |
|---|---|
| InfinitESP | 2026.11.3 (`8c36236`), esp-idf |
| Wall control | SYSTXCCUID01, firmware CESR131339-06 (single zone) |
| Bus devices | furnace at 0x40, outdoor unit at 0x0E (`odu_address: 0x0E`) |
| `sam_address` | `0x92`; `REG?` reads are sent from 0x93 |
| Transport | direct UART on a Waveshare ESP32-S3-Relay-1CH, DE on GPIO21 through `uart: flow_control_pin` |
| Client | a Home Assistant integration that sends `REG? 3003` then `REG? 3120` every 30 s over port 23 |

## Cause

`loop()` keeps each poller out of a pass in which another has already sent: the slow poll checks `!fast_poll_sent`, the ODU poll checks `!tstat_slow_sent`, and so on. `diag_service_()` runs last in the pass and has no such check. It also receives `bus_idle_ms`, which `loop()` computes once at the top of the pass, before any poller transmits. So when the fast poll fires in a pass, a pending `REG?` read goes out right behind it.

The comment on the slow poll describes the result: two READ frames sent back to back to the thermostat lose one of the replies.

## Capture

From port 2373, reply data elided. The fast poll from 0x92 and the `REG?` read from 0x93 go out 4 ms apart, and the thermostat answers neither of them:

```jsonl
{"ts":"2026-12-01T15:37:22.508Z","src":"0E","dst":"20","func":"06","reg":"3E07","data":"…"}
{"ts":"2026-12-01T15:37:22.561Z","src":"92","dst":"20","func":"0B","reg":"3B03","data":""}
{"ts":"2026-12-01T15:37:22.565Z","src":"93","dst":"20","func":"0B","reg":"3120","data":""}
{"ts":"2026-12-01T15:37:23.000Z","src":"20","dst":"40","func":"0B","reg":"0402","data":""}
{"ts":"2026-12-01T15:37:23.022Z","src":"40","dst":"20","func":"06","reg":"0402","data":"…"}
```

| Capture (8 min each) | `REG?` reads | No reply | Sent within 200 ms of the board's previous frame |
|---|---|---|---|
| `8c36236` | 34 | 4 | 3 (each 4 ms after a 0x92 poll) |
| `8c36236` plus the patch | 32 | 0 | 0 (closest: 204 ms) |

The fourth miss on `8c36236` went out alone, 66 ms into the thermostat's own read burst to the outdoor unit. It looks like an ordinary collision.

## Patch

Commit [`c0e1153`](https://github.com/rjeffl/infinitesp/commit/c0e1153caae70542c85d318e0b331fd77931ace4) on `8c36236`, in `infinitesp.cpp` and `infinitesp.h`:

1. At the start of `diag_service_()`, re-check the 200 ms post-transmit busy window against `last_own_tx_ms_`. When the board has transmitted within that window, the `REG?` send, the `REG!` write drain and the `SCAN?` probe wait for a later pass.
2. Give `REG?` its own 1000 ms per-try deadline (`DIAG_READ_TIMEOUT_MS`) and one bus retry (`DIAG_READ_ATTEMPTS = 2`). `POLL_REPLY_TIMEOUT_MS` stays at 5000 ms, because the pollers' miss counting uses it. With this change, a read that gets no reply reports `status: timeout` after about 2 s instead of 5 s.

Part 1 fixes the lost replies. Part 2 is optional: it covers the occasional collision and makes a miss cheaper for the client. The retry path hasn't fired on this bus since the patch went in, so it hasn't been exercised. I'm happy to open a PR with either part or both.
