# Handoff 2026-11-30: about 1 in 5 `REG?` reads time out on the bus

Start here in a new session. Read `CLAUDE.md`, `README.md`, `docs/project-log.md` and `docs/ha-integration.md` first. Network addresses are placeholders: see [setup.md](setup.md#local-values).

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
