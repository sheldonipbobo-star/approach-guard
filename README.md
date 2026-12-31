# Approach Guard — MSFS 2024 micro-realism advisory (beta)

The approach realism MSFS forgot. A free, **read-only** SimConnect utility
that warns you on approach about:

1. **ILS localizer disturbance** — traffic in the sensitive area and
   sudden CDI needle swing (`LOC CAUTION` / `LOC UNSTABLE`)
2. **Wake turbulence separation** — too close behind a heavy ahead
   (`WAKE CAUTION` / `WAKE TURBULENCE WARNING`)
3. **Runway condition** — estimated RWYCC, braking action and
   landing-distance factor from temperature and precipitation

It never writes to the simulator, never touches your aircraft files,
and does not go in the Community folder.

## Beta testers (Windows)
1. Start MSFS 2024 (PC) and load into a flight.
2. Run `ApproachGuard.exe`. Keep the window visible on approach.
3. Fly 2–3 approaches, ideally with AI/live traffic and an ILS tuned.
4. Send back `approach_guard_log.csv` (created next to the exe) plus a
   screenshot of the window. That log is how bugs get fixed.

Windows SmartScreen may warn about an unsigned exe from a new developer:
**More info → Run anyway**. The source is in this repo if you want to
check it or build it yourself.

## Build it yourself
```
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --name ApproachGuard approach_guard.py
```
No Windows? `python approach_guard.py --simulate` runs the full logic
with simulated telemetry on Mac/Linux. CI builds the Windows exe on
GitHub Actions (`.github/workflows/build-windows.yml`).

## Status / honesty box
v0.1.0-beta. Developed on a Mac by a simmer who flies on Xbox — the
core logic is unit-tested with simulated data, but the live SimConnect
traffic feed has **not yet been verified on a real Windows PC**. That
is exactly what beta testing is for. Wake/LOC/runway figures are
advisory estimates for simulation, not real-world procedures.

## Roadmap
- Verify traffic feed on Windows, tune thresholds from beta logs
- In-sim toolbar panel instead of a console window
- Cold-temperature altimetry correction, bird-risk advisor
- Free release on Flightsim.to once beta is stable
