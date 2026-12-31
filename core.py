"""Approach Guard core logic. Pure Python, no Windows/SimConnect dependency.

Read-only advisory only: nothing here modifies the simulator, the
localizer needle, or the autopilot.
"""
from dataclasses import dataclass
import math

# ---------- ILS localizer disturbance ----------
@dataclass
class IlsSituation:
    distance_to_threshold_nm: float
    altitude_agl_ft: float
    intruder_in_sensitive_area: bool = False
    intruder_distance_m: float = 9999.0
    terrain_blockage: float = 0.0  # 0..1
    cdi_rate_dots_per_sec: float = 0.0


def disturbance_dots(s: IlsSituation) -> float:
    proximity = max(0.0, min(1.5, 6.0 / max(s.distance_to_threshold_nm, 0.5) / 4.0))
    score = 0.0
    if s.intruder_in_sensitive_area:
        closeness = max(0.0, 1.0 - s.intruder_distance_m / 600.0)
        score += 0.9 * closeness
    score += 0.7 * max(0.0, min(1.0, s.terrain_blockage))
    score += min(0.8, abs(s.cdi_rate_dots_per_sec) * 1.5)
    if s.altitude_agl_ft < 200:
        score *= 0.6
    return round(min(2.5, score * (0.5 + proximity)), 3)


def loc_alert(dots: float) -> str:
    if dots >= 1.0:
        return "LOC UNSTABLE"
    if dots >= 0.45:
        return "LOC CAUTION"
    return "LOC NORMAL"


# ---------- Wake turbulence separation ----------
WAKE_SEPARATION_NM = {
    ("SUPER", "HEAVY"): 6, ("SUPER", "MEDIUM"): 7, ("SUPER", "LIGHT"): 8,
    ("HEAVY", "HEAVY"): 4, ("HEAVY", "MEDIUM"): 5, ("HEAVY", "LIGHT"): 6,
    ("MEDIUM", "LIGHT"): 5,
}
SUPER_TYPES = {"A388", "A225"}
HEAVY_TYPES = {"A388", "B744", "B748", "B772", "B773", "B77W", "B788", "B789",
               "B78X", "A332", "A333", "A339", "A343", "A346", "A359", "A35K",
               "B763", "B764", "MD11", "B742", "A306", "A310", "B77L", "A124"}
# Title keywords for traffic whose ATC type is missing/generic
HEAVY_TITLE_WORDS = ("747", "777", "787", "767", "A330", "A340", "A350",
                     "A380", "MD-11", "MD11")
LIGHT_TITLE_WORDS = ("Cessna 152", "Cessna 172", "C172", "C152", "DA40",
                     "SR22", "Piper", "Bonanza")


def wake_category(icao_type: str = "", title: str = "") -> str:
    t = (icao_type or "").upper().strip()
    if t in SUPER_TYPES:
        return "SUPER"
    if t in HEAVY_TYPES:
        return "HEAVY"
    if t.startswith(("C15", "C17", "PA2", "PA3", "BE3", "DA4", "SR2")):
        return "LIGHT"
    ttl = title or ""
    if "A380" in ttl:
        return "SUPER"
    if any(w in ttl for w in HEAVY_TITLE_WORDS):
        return "HEAVY"
    if any(w in ttl for w in LIGHT_TITLE_WORDS):
        return "LIGHT"
    return "MEDIUM"


@dataclass
class WakeSituation:
    leader_type: str
    follower_type: str
    distance_nm: float
    altitude_agl_ft: float
    crosswind_kt: float = 0.0
    leader_title: str = ""
    follower_title: str = ""


def wake_alert(s: WakeSituation) -> str:
    required = WAKE_SEPARATION_NM.get(
        (wake_category(s.leader_type, s.leader_title),
         wake_category(s.follower_type, s.follower_title)), 3)
    if abs(s.crosswind_kt) >= 10:
        required -= 1
    leader = s.leader_type or s.leader_title or "traffic"
    if s.altitude_agl_ft > 3000:
        return "WAKE NORMAL"
    if s.distance_nm < required * 0.7:
        return (f"WAKE TURBULENCE WARNING - {s.distance_nm:.1f} NM behind "
                f"{leader}, need {required} NM")
    if s.distance_nm < required:
        return (f"WAKE CAUTION - {s.distance_nm:.1f} NM behind "
                f"{leader}, need {required} NM")
    return "WAKE NORMAL"


# ---------- Runway condition / braking action ----------
@dataclass
class RunwaySituation:
    temp_c: float
    precip: str = "none"  # none | rain | heavy_rain | snow | ice
    standing_water: bool = False


def runway_condition(s: RunwaySituation) -> tuple[int, str, float]:
    """(RWYCC 0-6, braking action, landing-distance factor)."""
    if s.precip == "ice" or (s.temp_c <= 0 and s.precip in ("rain", "heavy_rain")):
        return 1, "POOR", 1.9
    if s.precip == "snow":
        return 2, "MEDIUM TO POOR", 1.6
    if s.standing_water or s.precip == "heavy_rain":
        return 3, "MEDIUM", 1.45
    if s.precip == "rain":
        return 5, "GOOD TO MEDIUM", 1.25
    return 6, "GOOD", 1.0


def precip_from_simconnect(state_mask, rate_mm) -> str:
    """AMBIENT PRECIP STATE mask: 2=None, 4=Rain, 8=Snow."""
    try:
        mask = int(state_mask or 0)
        rate = float(rate_mm or 0)
    except (TypeError, ValueError):
        return "none"
    if mask & 8:
        return "snow"
    if mask & 4:
        return "heavy_rain" if rate >= 7.6 else "rain"
    return "none"


# ---------- Geometry helpers ----------
def haversine_nm(lat1, lon1, lat2, lon2) -> float:
    r_nm = 3440.065
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r_nm * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def angle_diff_deg(a, b) -> float:
    return abs((a - b + 180) % 360 - 180)
