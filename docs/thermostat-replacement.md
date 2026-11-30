# Can the ESP32 replace the thermostat entirely?

**Short answer:** it is technically possible but not practical. No open-source project does it, and it is the riskiest option. Treat it as a last resort, behind the SAM path and behind conventional 24 V control.

## Why it's hard

The wall control is the **bus master and the system's brain**, not just a user interface. To replace it, the ESP would have to reproduce everything it does:

- **Discovery and commissioning:** find the indoor unit, outdoor unit and any NIM or zone controller, and read their capabilities.
- **Continuous polling** of every device. The equipment drops into a fault or fallback state if the master goes silent.
- **Demand writes:** blower CFM, heat stage and modulation to the furnace or fan coil; compressor stage or speed to the outdoor unit.
- **Control logic Carrier never published:** staging and timers, minimum on and off times, Ideal Humidity and dehumidify, heat-pump defrost coordination, dual-fuel lockouts, static-pressure and airflow checkout, and fault handling.

All of this would have to be reverse-engineered from captures, with no specification to check against. Mistakes can mean short-cycled compressors, coil freeze-up, or no heat in winter. The equipment's own safeties cover the worst cases, but not every case. Realistically this is months of work.

Existing projects emulate **slave** devices only: SAM, zone controller and NIM. None of them emulates the master.

## What makes it feasible at all

- You have a **spare -06 control**. Recording its full traffic in every mode (heat, cool, fan, defrost, staging) would give you the reference for an emulator.
- The Stage 2 and Stage 3 captures in [test-plan.md](test-plan.md) are the first step either way.

## A more practical fallback: conventional 24 V control

Most Infinity furnaces and fan coils also accept a standard **non-communicating** thermostat on R/C/W1/W2/Y1/Y2/G. The ESP would drive relays, and HA would run the control loop, for example with `generic_thermostat` or ESPHome's `thermostat` component.

- **Pros:** simple and documented; it uses the equipment's own staging safeties.
- **Cons:**
  - You lose Infinity features: modulation, Ideal Humidity, airflow tailoring, and full diagnostics.
  - Variable-speed outdoor units (e.g. 25VNA) **cannot** run in 24 V mode; two-stage units usually can.
  - You need 4–6 relays. The 1CH board has 1; the 6CH has 6.

Whether this works depends on the indoor and outdoor model numbers, which still need to be collected (Stage 0).

## Recommendation

1. Run the test plan. If -06 accepts SAM writes, the problem is solved and the thermostat stays.
2. If it accepts reads only, you still get read-only HA integration plus the existing wall control.
3. Only if you still need HA control after that, evaluate 24 V conventional control using the model numbers. Leave full master emulation as a long-term research project.
