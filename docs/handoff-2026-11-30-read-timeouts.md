# Handoff 2026-11-30: about 1 in 5 `REG?` reads time out on the bus

Start here in a new session. Read `CLAUDE.md`, `README.md`, `docs/project-log.md` and `docs/ha-integration.md` first. Network addresses are placeholders: see [setup.md](setup.md#local-values).

## Resolution (2026-12-01)

**Fixed in firmware.** The cause was a scheduling bug in InfinitESP, not the thermostat, the network or the RS485 turnaround.

**Cause.** `loop()` in `infinitesp.cpp` keeps each of its pollers out of a loop pass in which another one has already sent. The `REG?` sender, `diag_service_()`, runs last and had no such check. It also reused a bus-idle value computed at the top of the pass, before the pollers ran. So a `REG?` read could go out about 4 ms behind the board's own 3-second poll from 0x92 (a read of 3B02 or 3B03), and the thermostat answered at most one of the two. Upstream's own comment on the slow poll describes the same failure.

**Answers to the questions below:**
1. **Bus timeout and retries:** before the fix, each `REG?` was sent once, with no retry, against a fixed 5000 ms deadline (`POLL_REPLY_TIMEOUT_MS`, a compiled-in constant). That is why the `status: timeout` reply came after more than 4 s and why a second `REG?` got `NAK BUSY` meanwhile.
2. **Why the thermostat didn't answer:** in an 8-minute capture on port 2373, 4 of 34 `REG?` reads got no reply. 3 of them went out 4 ms after a 0x92 poll. The fourth went out alone, 66 ms into the thermostat's own burst of reads to the outdoor unit, and looks like a collision.
3. **RS485 turnaround:** not the cause. `transmit_frame_()` waits for the frame to finish sending, then drops DE at once. Replies arrive in about 11–20 ms.
4. **A fix in the YAML:** there was none, so the fix is a source patch. It lives in the fork [rjeffl/infinitesp](https://github.com/rjeffl/infinitesp), branch `local-fixes` (commit `c0e1153`, on upstream `8c36236`):
   - `diag_service_()` re-checks the 200 ms post-transmit busy window before the `REG?` send, the `REG!` write drain and `SCAN?` probes.
   - `REG?` gets its own 1000 ms per-try deadline and one bus retry. `POLL_REPLY_TIMEOUT_MS` stays 5000 ms for the other pollers.
5. **Doc update:** done in [ha-integration.md](ha-integration.md#port-23-protocol) and [troubleshooting.md](troubleshooting.md).

**Result.** After installing the fork, an 8-minute capture showed 32 of 32 `REG?` reads answered, none sent within 200 ms of the board's previous frame (the closest was 204 ms), and no bus retries.

**Production config.** The device config on the HA server now pulls InfinitESP from the fork, and [carrier-infinity.example.yaml](../firmware/esphome/carrier-infinity.example.yaml) matches it. To upgrade InfinitESP, rebase `local-fixes` onto a newer upstream commit, re-pin `infinitesp_ref`, rebuild, and repeat the capture.

**Retry seen.** A 2-minute run of `tools/reg_monitor.py` on 2026-12-01 caught one bus retry. A `REG? 3003` went out 2.1 s after the board's last frame, while the thermostat was re-sending a read of furnace row 0306, and got no reply. The board re-sent it 1.3 s later, 207 ms after its own 3B02 poll, and the thermostat answered in 54 ms. So the retry works, and this kind of miss, a collision with the thermostat's own traffic, is the one the retry is for.

**24 h monitor: passed (scored 2026-12-15).** The third run of `tools/reg_monitor.py`, 2026-12-13 18:34 to 2026-12-14 18:34 EST on firmware `31a337d`, met every pass criterion. The first two runs didn't count: in run 1 the capture stream stalled after 5.3 h, and in run 2 the `bus_jsonl` timestamp error made the timing figures wrong. Full history, procedure and criteria are in ww-home-assistant `docs/carrier-infinity-monitor-runs.md` (issue 23 in `docs/open-issues.md`).

| Measure | Run 3 | Pass criterion |
|---|---|---|
| `REG?` reads | 5,569 (5,538 answered first time) | |
| `close_tx` (sent within 200 ms of the board's previous frame) | 0 (closest 203 ms) | 0 |
| Bus retries | 30, 29 answered (`retry_ok`) | most `retry_ok`; at least 3 |
| Retry delay after the read | 1,021–1,331 ms | at least the 1 s timeout |
| `final_miss` | 1 (0.018%) | under about 0.5% |
| Disconnects / `ts_only` | 0 / 0 | low / 0 |
| HA `stale_polls`, `last_error` | 0, null all day (longest poll gap 33.8 s) | few or none |

The one final miss (row 3003): the read and its retry 1,052 ms later both went out while the thermostat was polling the outdoor unit and furnace, and it answered neither. The integration's own 1.5 s retry covered it.

**Still open:**
- **HA integration:** deploy `carrier_infinity_06` 0.1.4 (read timeout 10 s to 5 s). A failed read now reports `status: timeout` after about 2 s. Steps are in ww-home-assistant issue 23.
- **Upstream issue: posted 2026-12-15** as [nebulous/infinitesp#70](https://github.com/nebulous/infinitesp/issues/70) (text in [upstream-issue-reg-timeouts-draft.md](upstream-issue-reg-timeouts-draft.md)). The class-gate fix is [nebulous/infinitesp#71](https://github.com/nebulous/infinitesp/issues/71). Wait for the maintainer before opening PRs; the `bus_jsonl` fix can go as a PR without an issue. If upstream fixes the bugs, go back to pinning upstream.
- **Port 2373 stalls** (capture only; port 23 and HA are unaffected): about 4 h after a client connects, the stream starts stopping at :07 and :37 past the hour. Next check is the board's WiFi logs at one of those times.

The original handoff follows.

## Problem

About 1 in 5 `REG? 3003` / `REG? 3120` reads from the board (`$INFINITY_HOST`, port 23, SAM at 0x93) fail. Both rows are affected about equally. Port 23 docs say a reply takes 50–300 ms. The failed reads instead end with the board's own bus-level failure:

```
{"ev":"reply","reg":"3003","status":"timeout"}
```

That reply arrives **more than 4 s** after the request, and earlier than 10 s. While the read is pending, another `REG?` gets `REG: NAK BUSY`. A retry about 1.5 s after the timeout reply works.

## Evidence (from the HA side, `carrier_infinity_06` integration, debug logs 2026-11-30 20:53–21:54 EST)

- **Polling:** every 30 s; each poll reads 3003, then 3120 over one held connection.
- **0.1.2** (4 s client timeout, immediate retry): 20 reads hit the 4 s client timeout, and every immediate retry got `NAK BUSY`. So the board was still waiting on the bus past 4 s.
- **0.1.3** (10 s client timeout, retry after 1.5 s): 6 of about 32 polls had a first read fail with `status: timeout` from the board. All 6 retries succeeded.
- **Not the network:** no TCP disconnects, and the ESPHome API to the same board stayed connected throughout (Wi‑Fi -60 to -71 dBm).
- **Rate:** in the 48 h before the fix, about 460 failed polls, roughly one every 2–5 minutes, at any time of day.
- **Other port-23 clients:** none should have been connected; only the integration was polling.

HA now hides this: a poll that hits a miss takes about 12 s instead of under 1 s. Nothing user-visible breaks. This is about the root cause, and about whether the board can fail faster.

## Questions to answer

1. **The board's bus-read timeout and retries:** what are they for `REG?` in InfinitESP? Find them in the InfinitESP source (its SAM ASCII/port-23 docs and the SAM read code). Does it retry the bus read itself, and how long does it wait per try?
2. **Why the thermostat doesn't answer:** is it collisions with the wall control's own traffic? Is it SAM 0x93 timing, or a reply sent outside the SAM's turn? A listen-only capture (`firmware/esphome/infinity-sniffer.yaml`, or the board's own logs over Wi‑Fi) during a failing `REG?` would show whether the request went out and whether the thermostat answered.
3. **RS485 turnaround:** does the board release DE (GPIO21) quickly enough after sending to catch a fast reply? See `docs/hardware.md`.
4. **Fixes in config, if any:** can the per-try bus timeout be shortened, or bus retries added, through the ESPHome YAML, so a miss costs under 1 s? The production config lives with the Home Assistant config, not in this repo (see `CLAUDE.local.md`). Follow that server's change rules before editing it.
5. **Doc update:** whether `docs/ha-integration.md` ("Allow 4 s") should say that a `status: timeout` reply can take over 4 s.

## Constraints

- **Bus safety:** read-only investigation first. No `REG!` writes. No `sam_address` change except by Stage 4 of `docs/test-plan.md`.
- **Port 23:** don't connect to it while the HA integration is polling. To test there, ask the user to disable the `carrier_infinity_06` config entry in HA first.
- **This repo is public:** mask serials and keep secrets, real addresses and private paths out, as `CLAUDE.md` says.

## Related

- `docs/ha-integration.md`: the integration spec
- `carrier_infinity_06` 0.1.3: 10 s read timeout, one retry after 1.5 s
