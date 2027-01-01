                      
"""Approach Guard v0.1.0-beta — MSFS 2024 micro-realism advisory utility.

Read-only SimConnect client. Warns about:
  1. ILS localizer disturbance (traffic in the sensitive area / CDI swing)
  2. Wake turbulence separation behind traffic ahead
  3. Runway condition / braking action estimate

It never writes to the simulator. Windows + PC MSFS 2024 for live mode;
--simulate runs anywhere (Mac/Linux/Windows) with fake telemetry.

Usage:
  ApproachGuard.exe                 live mode (start MSFS first, load a flight)
  ApproachGuard.exe --simulate      demo with simulated approach data
  ApproachGuard.exe --log my.csv    choose log file (default approach_guard_log.csv)
"""
import argparse
import csv
import math
import struct
import sys
import time
from datetime import datetime, timezone

from core import (IlsSituation, WakeSituation, RunwaySituation,
                  disturbance_dots, loc_alert, wake_alert, runway_condition,
                  precip_from_simconnect, haversine_nm, bearing_deg,
                  angle_diff_deg)

VERSION = "0.1.0-beta"
TRAFFIC_DEF_ID = 9001
TRAFFIC_REQ_ID = 9002
TRAFFIC_RADIUS_M = 30000          


def log_row(writer, **fields):
    fields.setdefault("time_utc", datetime.now(timezone.utc).isoformat())
    writer.writerow(fields)


def evaluate(user, traffic):
    """user/traffic dicts -> (loc_msg, wake_msg, runway_msg, detail dict)."""
    agl = user.get("agl_ft") or 0
                                                                           
                                                                        
    intruder, intruder_m = False, 9999.0
    leader, leader_nm = None, None
    for t in traffic:
        d_nm = haversine_nm(user["lat"], user["lon"], t["lat"], t["lon"])
        if d_nm < 0.05:
            continue                      
        brg = bearing_deg(user["lat"], user["lon"], t["lat"], t["lon"])
        ahead = angle_diff_deg(brg, user.get("heading_deg") or 0) < 45
        if t.get("on_ground") and ahead and d_nm < 0.35:
            intruder, intruder_m = True, d_nm * 1852
        if not t.get("on_ground") and ahead and abs((t.get("alt_ft") or 0)
                                                     - (user.get("alt_ft") or 0)) < 2000:
            if leader_nm is None or d_nm < leader_nm:
                leader, leader_nm = t, d_nm
    dots = disturbance_dots(IlsSituation(
        distance_to_threshold_nm=max(0.5, agl / 318.0),                    
        altitude_agl_ft=agl,
        intruder_in_sensitive_area=intruder,
        intruder_distance_m=intruder_m,
        cdi_rate_dots_per_sec=user.get("cdi_rate") or 0.0))
    loc_msg = f"{loc_alert(dots)} ({dots:.2f} dots)" if user.get("has_localizer") else "LOC n/a (no localizer tuned)"

    if leader is not None:
        wake_msg = wake_alert(WakeSituation(
            leader_type=leader.get("atc_type", ""), follower_type=user.get("atc_type", ""),
            distance_nm=leader_nm, altitude_agl_ft=agl,
            crosswind_kt=user.get("crosswind_kt") or 0.0,
            leader_title=leader.get("title", ""), follower_title=user.get("title", "")))
    else:
        wake_msg = "WAKE NORMAL (no traffic ahead)"

    precip = precip_from_simconnect(user.get("precip_state"), user.get("precip_rate"))
    code, action, factor = runway_condition(RunwaySituation(
        temp_c=user.get("temp_c") if user.get("temp_c") is not None else 15,
        precip=precip, standing_water=(precip == "heavy_rain")))
    runway_msg = f"RWYCC {code} braking {action}, landing distance x{factor}"
    return loc_msg, wake_msg, runway_msg, {"dots": dots, "leader_nm": leader_nm,
                                            "rwycc": code, "precip": precip}


                                                                           
def run_simulate(writer):
    print(f"Approach Guard {VERSION} — SIMULATE mode (no sim needed)")
    print("Simulated approach: VHHH 07L, A359 ahead, A20N following, heavy rain\n")
    user = {"lat": 22.30, "lon": 113.90, "alt_ft": 1500, "agl_ft": 1200,
            "heading_deg": 73, "has_localizer": True, "cdi_rate": 0.25,
            "temp_c": 21, "precip_state": 4, "precip_rate": 12.0,
            "atc_type": "A20N", "title": "Airbus A320neo", "crosswind_kt": 4}
    traffic = [
        {"title": "Airbus A350-900", "atc_type": "A359", "lat": 22.315,
         "lon": 113.955, "alt_ft": 1100, "on_ground": False},
        {"title": "Boeing 777-300ER", "atc_type": "B77W", "lat": 22.303,
         "lon": 113.905, "alt_ft": 30, "on_ground": True},
    ]
    for step in range(5):
        loc, wake, rwy, detail = evaluate(user, traffic)
        print(f"[{step}] {loc} | {wake} | {rwy}")
        log_row(writer, mode="simulate", loc=loc, wake=wake, runway=rwy, **detail)
        user["agl_ft"] -= 200
        user["alt_ft"] -= 200
        time.sleep(0.2)
    print("\nSimulate OK. On Windows with MSFS running, run without --simulate.")


                                                                       
class TrafficFeed:
    """Nearby-aircraft data via RequestDataOnSimObjectType.

    The Python-SimConnect library only handles single-value user requests,
    so we register our own multi-field definition and intercept its
    dispatch handler for our request ID. If anything here fails on a
    tester's machine, the app keeps running with wake alerts disabled
    and logs the error — that log is exactly what beta testing is for.
    """
    FIELDS = [                                              
        (b"TITLE", None, 9, "256s", 256),                     
        (b"ATC TYPE", None, 6, "32s", 32),                   
        (b"PLANE LATITUDE", b"Degrees", 4, "d", 8),
        (b"PLANE LONGITUDE", b"Degrees", 4, "d", 8),
        (b"PLANE ALTITUDE", b"Feet", 4, "d", 8),
        (b"SIM ON GROUND", b"Bool", 4, "d", 8),
        (b"GROUND VELOCITY", b"Knots", 4, "d", 8),
    ]

    def __init__(self, sm):
        self.sm = sm
        self.aircraft = {}
        self.error = None
        try:
            from ctypes import DWORD
            for name, unit, dtype, _fmt, _size in self.FIELDS:
                err = sm.dll.AddToDataDefinition(
                    sm.hSimConnect, TRAFFIC_DEF_ID, name, unit, dtype, 0,
                    DWORD(0xFFFFFFFF))
                if not sm.IsHR(err, 0):
                    raise RuntimeError(f"AddToDataDefinition failed for {name}")
            original = sm.handle_simobject_event

            def handler(obj_data):
                if obj_data.dwRequestID == TRAFFIC_REQ_ID:
                    self._parse(obj_data)
                else:
                    original(obj_data)

            sm.handle_simobject_event = handler
        except Exception as exc:                                 
            self.error = repr(exc)

    def _parse(self, obj_data):
        try:
            from ctypes import addressof
            base = addressof(obj_data.dwData)
            offset, values = 0, []
            for _name, _unit, _dtype, fmt, size in self.FIELDS:
                raw = struct.unpack_from("<" + fmt,
                                         (bytes(__import__("ctypes").string_at(
                                             base + offset, size))), 0)[0]
                values.append(raw)
                offset += size
            title = values[0].split(b"\x00")[0].decode(errors="replace")
            atc = values[1].split(b"\x00")[0].decode(errors="replace")
            self.aircraft[obj_data.dwObjectID] = {
                "title": title, "atc_type": atc, "lat": values[2],
                "lon": values[3], "alt_ft": values[4],
                "on_ground": bool(values[5]), "gs_kt": values[6],
                "seen": time.time()}
        except Exception as exc:
            self.error = repr(exc)

    def request(self):
        if self.error:
            return
        try:
            from SimConnect.Enum import SIMCONNECT_SIMOBJECT_TYPE
            self.sm.dll.RequestDataOnSimObjectType(
                self.sm.hSimConnect, TRAFFIC_REQ_ID, TRAFFIC_DEF_ID,
                TRAFFIC_RADIUS_M,
                SIMCONNECT_SIMOBJECT_TYPE.SIMCONNECT_SIMOBJECT_TYPE_AIRCRAFT)
        except Exception as exc:
            self.error = repr(exc)

    def snapshot(self):
        cutoff = time.time() - 10
        return [a for a in self.aircraft.values() if a["seen"] > cutoff]


def _num(aq, key):
    try:
        v = aq.get(key)
        return float(v) if v is not None else None
    except Exception:
        return None


def run_live(writer):
    try:
        from SimConnect import SimConnect, AircraftRequests
    except ImportError:
        print("SimConnect library not found. On Windows: pip install SimConnect")
        print("Or run with --simulate to test the logic.")
        return 2
    print(f"Approach Guard {VERSION} — connecting to MSFS (load a flight first)...")
    try:
        sm = SimConnect()
    except Exception as exc:
        print(f"Could not connect: {exc}")
        print("Start MSFS 2024, load into a flight, then run Approach Guard again.")
        log_row(writer, mode="live", error=repr(exc))
        return 2
    aq = AircraftRequests(sm, _time=500)
    feed = TrafficFeed(sm)
    if feed.error:
        print(f"Traffic feed unavailable ({feed.error}); wake alerts disabled.")
        log_row(writer, mode="live", error=f"traffic: {feed.error}")
    print("Connected. Ctrl+C to stop. Alerts print here and go to the log.\n")
    prev_cdi, prev_t, last_msgs = None, None, None
    try:
        while True:
            feed.request()
            cdi = _num(aq, "NAV_CDI:1")
            now = time.time()
            cdi_rate = 0.0
            if cdi is not None and prev_cdi is not None and prev_t:
                                                     
                cdi_rate = abs(cdi - prev_cdi) / 51.0 / max(now - prev_t, 0.1)
            prev_cdi, prev_t = cdi, now
            heading_rad = _num(aq, "PLANE_HEADING_DEGREES_MAGNETIC")
            wind_dir = _num(aq, "AMBIENT_WIND_DIRECTION")
            wind_kt = _num(aq, "AMBIENT_WIND_VELOCITY") or 0
            heading = math.degrees(heading_rad) % 360 if heading_rad is not None else 0
            crosswind = (wind_kt * math.sin(math.radians((wind_dir or 0) - heading))
                         if wind_dir is not None else 0)
            title = aq.get("TITLE")
            atc = aq.get("ATC_TYPE")
            user = {
                "lat": _num(aq, "PLANE_LATITUDE") or 0,
                "lon": _num(aq, "PLANE_LONGITUDE") or 0,
                "alt_ft": _num(aq, "PLANE_ALTITUDE"),
                "agl_ft": _num(aq, "PLANE_ALT_ABOVE_GROUND"),
                "heading_deg": heading,
                "has_localizer": bool(_num(aq, "NAV_HAS_LOCALIZER:1")),
                "cdi_rate": cdi_rate,
                "temp_c": _num(aq, "AMBIENT_TEMPERATURE"),
                "precip_state": _num(aq, "AMBIENT_PRECIP_STATE"),
                "precip_rate": _num(aq, "AMBIENT_PRECIP_RATE"),
                "crosswind_kt": crosswind,
                "title": title.decode(errors="replace") if isinstance(title, bytes) else str(title or ""),
                "atc_type": atc.decode(errors="replace") if isinstance(atc, bytes) else str(atc or ""),
            }
            if user["agl_ft"] is not None and user["agl_ft"] < 4000:
                loc, wake, rwy, detail = evaluate(user, feed.snapshot())
                msgs = (loc, wake, rwy)
                if msgs != last_msgs:
                    print(f"{loc} | {wake} | {rwy}")
                    log_row(writer, mode="live", loc=loc, wake=wake, runway=rwy,
                            agl_ft=user["agl_ft"], traffic=len(feed.snapshot()),
                            traffic_error=feed.error or "", **detail)
                    last_msgs = msgs
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\nStopped. Please send the log CSV to the developer. Thanks!")
    finally:
        try:
            sm.exit()
        except Exception:
            pass
    return 0


def main():
    parser = argparse.ArgumentParser(description="Approach Guard for MSFS 2024")
    parser.add_argument("--simulate", action="store_true",
                        help="run with simulated data (works on Mac/Linux)")
    parser.add_argument("--log", default="approach_guard_log.csv")
    args = parser.parse_args()
    with open(args.log, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=[
            "time_utc", "mode", "loc", "wake", "runway", "dots", "leader_nm",
            "rwycc", "precip", "agl_ft", "traffic", "traffic_error", "error"],
            extrasaction="ignore")
        if fh.tell() == 0:
            writer.writeheader()
        if args.simulate:
            run_simulate(writer)
            return 0
        return run_live(writer)


if __name__ == "__main__":
    sys.exit(main())
