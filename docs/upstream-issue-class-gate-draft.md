<!-- Posted 2026-12-15 as https://github.com/nebulous/infinitesp/issues/71. Kept as the record of what was sent. -->

**Title:** Class gate lets any class-0 source through, so an outdoor unit at 0x0E updates IDU entities

## Summary

`notify_entities_()` and `notify_entities_dropped_()` skip the device-class check whenever the source address's class nibble is 0. The bypass looks meant for the `notify_entities_(0, 0)` calls (bus online or offline), but it also matches real devices at 0x01–0x0F. On this system the outdoor unit answers at 0x0E, so its registers reach every unpinned class-matched entity. The visible result: the IDU manufacture date flipped between the furnace's date and the outdoor unit's, about 1,100 times an hour.

## Setup

| | |
|---|---|
| InfinitESP | 2026.11.3 (`8c36236`), esp-idf. The same code is in current `main` (`e00dbd2`) |
| Wall control | SYSTXCCUID01, firmware CESR131339-06 (single zone) |
| Bus devices | furnace at 0x40, outdoor unit at 0x0E |
| Config | `odu_address: 0x0E`; `idu_address` not set (class matching) |

## Symptom

The IDU manufacture date sensor alternated between two dates, one from each unit. A 40 s listen on port 2373 showed both sources, each about every 6 s:

- the furnace (0x40), register 0104, which gives the right date;
- the outdoor unit (0x0E), register 3E09, which gives the outdoor unit's own date.

Both reached the IDU sensor, so it took whichever arrived last.

## Cause

```cpp
uint8_t src_class = device_addr >> 4;
...
uint8_t dc = entity->get_bus_class();
if (dc != 0 && src_class != 0 && dc != src_class)
  continue;
```

For a source at 0x0E, `src_class` is 0, so the check never skips an entity, whatever its `bus_class`. The IDU entities (class 4) accept the outdoor unit's 3E09 row. `notify_entities_dropped_()` has the same test.

The docs give `bus_class` a range of 1–15, and the `notify_entities_(0, 0)` calls are the only ones that pass no device. So the bypass should probably key on `device_addr == 0`, not on the class nibble.

## Workaround

Setting `idu_address: 0x40` pins the IDU entities to the furnace, and the pin takes precedence over the class gate. With that set, neither date changed in the following hour. So the bug needs a fix in code only for installs that rely on class matching.

## Patch

Commit [`131b143`](https://github.com/rjeffl/infinitesp/commit/131b143d6b34ecefd34e4de8dd4d010352596aa9) on the fork, in `infinitesp.cpp`. It rebases without conflicts onto current `main`:

```diff
-      if (dc != 0 && src_class != 0 && dc != src_class)
+      if (dc != 0 && device_addr != 0 && dc != src_class)
```

in both `notify_entities_()` and `notify_entities_dropped_()`. With the patch (and both pins set), both dates hold, and the outdoor unit's temperatures still update.

**Behaviour change.** Today an install with an outdoor unit at a class-0 address and no `odu_address` gets its ODU entities updated only through this bypass. With the patch, those entities stop updating until `odu_address` is set. I couldn't test that case here, since this system already sets `odu_address`. Possible ways to handle it:

1. Take the patch and document that a class-0 outdoor unit needs `odu_address`.
2. Also log a warning when frames arrive from a class-0 source that no pin covers, naming the address to pin.
3. Leave the gate alone and document the `idu_address` workaround for systems with a class-0 outdoor unit.

I'm happy to open a PR for whichever you prefer.
