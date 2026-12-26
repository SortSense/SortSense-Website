"""
SortSense Janitor Work-Area & Campus Zone Policy Service.

Implements station-level janitor area restrictions with On-Campus / Off-Campus
zone grouping:
  - ADMIN: Always has full visibility and servicing access across all stations.
  - JANITOR with >= 1 explicit station assignments: Restricted strictly to
    those assigned station codes (whether on-campus or off-campus).
  - JANITOR with 0 explicit station assignments: Automatically falls back to
    all ON_CAMPUS stations while blocking OFF_CAMPUS stations until an admin
    explicitly assigns them.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

CAMPUS_ZONES: Tuple[str, str] = ("ON_CAMPUS", "OFF_CAMPUS")
DEFAULT_CAMPUS_ZONE = "ON_CAMPUS"


def normalize_campus_zone(raw: Optional[str]) -> str:
    """Normalize a raw campus zone tag into 'ON_CAMPUS' or 'OFF_CAMPUS'."""
    if not raw or not isinstance(raw, str):
        return DEFAULT_CAMPUS_ZONE
    cleaned = raw.strip().upper().replace("-", "_").replace(" ", "_")
    if cleaned in ("OFF_CAMPUS", "OFFCAMPUS", "OUTSIDE_CAMPUS", "OUTSIDE"):
        return "OFF_CAMPUS"
    return "ON_CAMPUS"


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def extract_station_code(station: Any) -> str:
    """Extract canonical station code from a StationLiveStatus or dict."""
    code = _field(station, "station_code") or _field(station, "station_id") or ""
    return str(code).strip()


def extract_station_zone(station: Any) -> str:
    """Extract normalized campus_zone from a StationLiveStatus or dict."""
    return normalize_campus_zone(_field(station, "campus_zone", DEFAULT_CAMPUS_ZONE))


def normalize_station_codes(codes: Optional[Iterable[str]]) -> List[str]:
    """Deduplicate and preserve sorted canonical station codes."""
    if not codes:
        return []
    cleaned = {str(c).strip() for c in codes if c is not None and str(c).strip()}
    return sorted(cleaned)


def is_station_allowed_for_staff(
    role: Optional[str],
    station: Any,
    assigned_station_codes: Optional[Iterable[str]] = None,
) -> Tuple[bool, str]:
    """
    Determine whether a staff member (ADMIN or JANITOR) is authorized to view
    and service a given station.

    Returns (allowed, reason).
    """
    norm_role = str(role or "").strip().upper()
    code = extract_station_code(station)
    zone = extract_station_zone(station)
    assigned = set(normalize_station_codes(assigned_station_codes))

    if norm_role == "ADMIN":
        return True, "Admin has unrestricted campus and off-campus access."

    if norm_role != "JANITOR":
        return False, "Active ADMIN or JANITOR role required."

    if assigned:
        if code in assigned:
            return True, f"Station {code} is in your assigned work area."
        return False, f"Station {code} is outside your assigned work area."

    # Fallback when janitor has 0 explicit assignments: allow ON_CAMPUS only
    if zone == "ON_CAMPUS":
        return True, f"Station {code} is included in default On-Campus coverage."
    return (
        False,
        f"Off-campus station {code} requires explicit admin work-area assignment.",
    )


def filter_stations_for_staff(
    role: Optional[str],
    stations: Sequence[Any],
    assigned_station_codes: Optional[Iterable[str]] = None,
) -> List[Any]:
    """Filter a sequence of stations to those permitted for the staff member."""
    return [
        st
        for st in stations
        if is_station_allowed_for_staff(role, st, assigned_station_codes)[0]
    ]


def resolve_janitor_work_area(
    role: Optional[str],
    stations: Sequence[Any],
    assigned_station_codes: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """
    Compute full work-area summary metadata and permitted station codes for a
    staff user, ready to return from /api/dashboard/staff-stations.
    """
    norm_role = str(role or "").strip().upper() or "JANITOR"
    normalized_assigned = normalize_station_codes(assigned_station_codes)
    allowed_stations = filter_stations_for_staff(norm_role, stations, normalized_assigned)
    allowed_codes = [extract_station_code(st) for st in allowed_stations]
    allowed_set = set(allowed_codes)

    off_campus_codes = [
        extract_station_code(st)
        for st in stations
        if extract_station_zone(st) == "OFF_CAMPUS"
    ]
    blocked_off_campus_count = sum(1 for c in off_campus_codes if c not in allowed_set)
    blocked_total_count = max(0, len(stations) - len(allowed_stations))

    if norm_role == "ADMIN":
        mode = "ALL_STATIONS"
        summary = f"All Stations ({len(allowed_stations)})"
    elif normalized_assigned:
        mode = "CUSTOM"
        summary = (
            f"Assigned Area · {len(allowed_stations)} "
            f"{'Station' if len(allowed_stations) == 1 else 'Stations'}"
        )
    else:
        mode = "ON_CAMPUS_DEFAULT"
        summary = f"On-Campus Only ({len(allowed_stations)})"

    return {
        "role": norm_role,
        "assignment_mode": mode,
        "summary_label": summary,
        "assigned_station_codes": normalized_assigned,
        "allowed_station_codes": allowed_codes,
        "allowed_station_count": len(allowed_stations),
        "total_station_count": len(stations),
        "blocked_station_count": blocked_total_count,
        "blocked_off_campus_count": blocked_off_campus_count,
    }


def group_stations_by_zone(stations: Sequence[Any]) -> Dict[str, List[Any]]:
    """Group stations into ON_CAMPUS and OFF_CAMPUS buckets."""
    grouped: Dict[str, List[Any]] = {"ON_CAMPUS": [], "OFF_CAMPUS": []}
    for st in stations:
        grouped[extract_station_zone(st)].append(st)
    return grouped
