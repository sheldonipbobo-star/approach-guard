import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import *
from approach_guard import evaluate


def test_loc():
    assert disturbance_dots(IlsSituation(5, 1500)) == 0
    d = disturbance_dots(IlsSituation(3, 900, True, 80, 0.5, 0.4))
    assert loc_alert(d) == "LOC UNSTABLE"


def test_wake():
    assert "WARNING" in wake_alert(WakeSituation("A359", "A20N", 3.2, 1200))
    assert wake_alert(WakeSituation("A359", "A20N", 6.0, 1200)) == "WAKE NORMAL"
    assert wake_category("", "Boeing 777-300ER") == "HEAVY"
    assert wake_category("A388") == "SUPER"


def test_runway():
    assert runway_condition(RunwaySituation(24)) == (6, "GOOD", 1.0)
    assert runway_condition(RunwaySituation(-1, "rain"))[0] == 1
    assert precip_from_simconnect(4, 12) == "heavy_rain"
    assert precip_from_simconnect(8, 1) == "snow"
    assert precip_from_simconnect(2, 0) == "none"


def test_evaluate_simulated_approach():
    user = {"lat": 22.30, "lon": 113.90, "alt_ft": 1500, "agl_ft": 1200,
            "heading_deg": 73, "has_localizer": True, "cdi_rate": 0.25,
            "temp_c": 21, "precip_state": 4, "precip_rate": 12.0,
            "atc_type": "A20N", "title": "Airbus A320neo", "crosswind_kt": 4}
    traffic = [{"title": "Airbus A350-900", "atc_type": "A359",
                "lat": 22.315, "lon": 113.955, "alt_ft": 1100,
                "on_ground": False}]
    loc, wake, rwy, detail = evaluate(user, traffic)
    assert "WAKE" in wake and "RWYCC 3" in rwy


if __name__ == "__main__":
    test_loc(); test_wake(); test_runway(); test_evaluate_simulated_approach()
    print("all tests passed")
