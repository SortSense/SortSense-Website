"""
SortSense Campus Geospatial Locator and Nearest-Station Ranking Service.

Provides Haversine distance calculation, walking time estimation, per-bin
availability classification, relative timestamp formatting, and multi-criteria
nearest-station ranking & recommendation for campus users.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote

from api.services.categories import (
    CATEGORY_CATALOG,
    CATEGORY_CODE_PREFIX,
    CATEGORY_LABELS,
    STANDARD_CATEGORY_SLUGS,
)

EARTH_RADIUS_METERS = 6_371_000.0
DEFAULT_WALK_SPEED_M_PER_MIN = 80.0
_TEST_STATION_RE = re.compile(r"\btest\b", re.IGNORECASE)

AVAILABILITY_RANK: Dict[str, int] = {
    "available": 0,
    "nearly-full": 1,
    "unknown": 2,
    "full": 3,
}


def _as_dict(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        return item
    if hasattr(item, "model_dump"):
        return item.model_dump()
    if hasattr(item, "dict"):
        return item.dict()
    raise TypeError(f"Unsupported record type: {type(item)!r}")


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def has_valid_coordinates(latitude: Any, longitude: Any) -> bool:
    """Return True when lat/lng are finite, in range, and not placeholder (0, 0)."""
    if not (_is_finite_number(latitude) and _is_finite_number(longitude)):
        return False
    lat = float(latitude)
    lng = float(longitude)
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return False
    return lat != 0.0 or lng != 0.0


def _format_coord(value: float) -> str:
    formatted = f"{float(value):.7f}".rstrip("0").rstrip(".")
    return "0" if formatted in ("", "-0") else formatted


def build_google_maps_directions_url(
    *,
    latitude: Any = None,
    longitude: Any = None,
    address: Optional[str] = None,
    name: Optional[str] = None,
    destination_place_id: Optional[str] = None,
) -> Optional[str]:
    """
    Build a Google Maps Directions URL in driving mode:
      https://www.google.com/maps/dir/?api=1&destination={lat},{lng}&travelmode=driving
    Validates lat/lng and falls back to station address/name when coordinates are
    blank or invalid. Appends destination_place_id when present.
    """
    destination: Optional[str] = None
    if has_valid_coordinates(latitude, longitude):
        destination = f"{_format_coord(latitude)},{_format_coord(longitude)}"
    else:
        fallback_parts: List[str] = []
        for raw_part in (name, address):
            cleaned = str(raw_part or "").strip()
            if cleaned and cleaned not in fallback_parts:
                fallback_parts.append(cleaned)
        if fallback_parts:
            destination = quote(", ".join(fallback_parts), safe="")

    if not destination:
        return None

    place_id = str(destination_place_id or "").strip()
    place_suffix = f"&destination_place_id={quote(place_id, safe='')}" if place_id else ""
    return f"https://www.google.com/maps/dir/?api=1&destination={destination}&travelmode=driving{place_suffix}"


def haversine_distance_meters(
    origin: Tuple[float, float],
    target: Tuple[float, float],
) -> int:
    """Compute great-circle Haversine distance in rounded meters."""
    lat1, lon1 = math.radians(origin[0]), math.radians(origin[1])
    lat2, lon2 = math.radians(target[0]), math.radians(target[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = math.sin(dlat / 2.0) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return int(round(EARTH_RADIUS_METERS * c))


def estimate_walk_minutes(
    distance_meters: int,
    walking_speed_m_per_min: float = DEFAULT_WALK_SPEED_M_PER_MIN,
) -> int:
    """Estimate campus walking time in whole minutes (minimum 1 minute)."""
    if walking_speed_m_per_min <= 0:
        raise ValueError("walking_speed_m_per_min must be positive")
    return max(1, int(round(max(0, distance_meters) / walking_speed_m_per_min)))


def compute_bin_availability(
    fill: Optional[float],
    is_online: bool,
    operational_status: Optional[str] = None,
) -> str:
    """Map compartment fill percentage and connectivity to public availability."""
    op = str(operational_status or "").upper()
    if op in ("SENSOR_ERROR", "OFFLINE"):
        return "unknown"
    if not is_online or not _is_finite_number(fill):
        return "unknown"
    val = float(fill)
    if val >= 85.0:
        return "full"
    if val >= 60.0:
        return "nearly-full"
    return "available"


def format_updated_relative(
    iso_string: Optional[str],
    now: Optional[datetime] = None,
) -> str:
    """Format an ISO-8601 timestamp into a concise human-readable relative age."""
    if not iso_string:
        return "No reading"
    cleaned = str(iso_string).strip()
    if not cleaned:
        return "No reading"
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return "No reading"

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    diff_sec = max(0, int((ref - parsed).total_seconds()))
    if diff_sec < 60:
        return f"{diff_sec} sec ago"
    diff_min = diff_sec // 60
    if diff_min < 60:
        return f"{diff_min} min ago"
    diff_hr = diff_min // 60
    if diff_hr < 24:
        return f"{diff_hr} hr ago"
    diff_days = diff_hr // 24
    if diff_days < 7:
        return f"{diff_days} d ago"
    return parsed.strftime("%Y-%m-%d")


def is_test_station(station_id: str, name: str) -> bool:
    """Detect sandbox/test stations so calibrated campus stations rank first."""
    return bool(_TEST_STATION_RE.search(name) or _TEST_STATION_RE.search(station_id))


def normalize_station_for_locator(
    station: Any,
    user_location: Optional[Tuple[float, float]] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Transform a StationLiveStatus record into a locator-friendly dictionary."""
    raw = _as_dict(station)
    sid = str(raw.get("station_id") or "")
    name = str(raw.get("name") or sid)
    is_online = bool(raw.get("is_online"))
    lat = raw.get("latitude")
    lng = raw.get("longitude")
    valid_gps = has_valid_coordinates(lat, lng)
    coords: Optional[List[float]] = [float(lat), float(lng)] if valid_gps else None
    updated_text = format_updated_relative(raw.get("updated_at"), now=now)

    accepts_map = {c["slug"]: list(c["accepts"]) for c in CATEGORY_CATALOG}

    floors_out: List[Dict[str, Any]] = []
    hierarchical_bins: List[Dict[str, Any]] = []

    for fl in raw.get("floors") or []:
        fl_d = _as_dict(fl)
        areas_out: List[Dict[str, Any]] = []
        for ar in fl_d.get("disposal_areas") or []:
            ar_d = _as_dict(ar)
            bins_out: List[Dict[str, Any]] = []
            for b in ar_d.get("bins") or []:
                b_d = _as_dict(b)
                if b_d.get("is_active") is False:
                    continue
                slug = str(b_d.get("category_slug") or "general").lower()
                if slug not in STANDARD_CATEGORY_SLUGS:
                    slug = "general"
                op_status = b_d.get("operational_status")
                has_err = str(op_status or "").upper() in ("SENSOR_ERROR", "OFFLINE")
                raw_fill = b_d.get("fill_percentage")
                fill = float(raw_fill) if (not has_err and _is_finite_number(raw_fill)) else None
                availability = compute_bin_availability(fill, is_online, op_status)
                bin_updated = (
                    format_updated_relative(b_d.get("updated_at"), now=now)
                    if b_d.get("updated_at")
                    else updated_text
                )
                norm_bin = {
                    "id": str(b_d.get("bin_id") or ""),
                    "category": slug,
                    "label": b_d.get("category_name") or CATEGORY_LABELS.get(slug, "Waste bin"),
                    "status": availability,
                    "fill": fill,
                    "updated": bin_updated,
                    "accepts": accepts_map.get(slug, []),
                    "capacity_liters": b_d.get("capacity_liters", 50.0),
                    "area_id": ar_d.get("area_id"),
                    "area_name": ar_d.get("area_name"),
                    "floor_name": fl_d.get("floor_name"),
                    "operational_status": op_status,
                    "reading_source": b_d.get("reading_source"),
                }
                bins_out.append(norm_bin)
                hierarchical_bins.append(norm_bin)
            areas_out.append(
                {
                    "id": ar_d.get("area_id"),
                    "name": ar_d.get("area_name"),
                    "description": ar_d.get("description"),
                    "bins": bins_out,
                }
            )
        floors_out.append(
            {
                "id": fl_d.get("floor_id"),
                "name": fl_d.get("floor_name"),
                "order": fl_d.get("floor_order", 0),
                "areas": areas_out,
            }
        )

    if floors_out:
        bins = hierarchical_bins
    else:
        err_cats = set(raw.get("sensor_error_categories") or [])
        fill_levels = _as_dict(raw.get("fill_levels") or {})
        bins = []
        for slug in STANDARD_CATEGORY_SLUGS:
            has_err = slug in err_cats
            raw_fill = fill_levels.get(slug)
            fill = float(raw_fill) if (not has_err and _is_finite_number(raw_fill)) else None
            op_status = "SENSOR_ERROR" if has_err else None
            bins.append(
                {
                    "id": f"{sid}-{CATEGORY_CODE_PREFIX[slug]}",
                    "category": slug,
                    "label": CATEGORY_LABELS[slug],
                    "status": compute_bin_availability(fill, is_online, op_status),
                    "fill": fill,
                    "updated": updated_text,
                    "accepts": accepts_map.get(slug, []),
                    "capacity_liters": 50.0,
                    "operational_status": op_status,
                    "reading_source": None,
                }
            )

    distance_meters: Optional[int] = None
    walk_minutes: Optional[int] = None
    if user_location is not None and coords is not None:
        distance_meters = haversine_distance_meters(user_location, (coords[0], coords[1]))
        walk_minutes = estimate_walk_minutes(distance_meters)

    available_bins = sum(1 for b in bins if b["status"] == "available")
    raw_place_id = (
        raw.get("destination_place_id")
        or raw.get("google_place_id")
        or raw.get("place_id")
    )
    place_id = str(raw_place_id).strip() if isinstance(raw_place_id, str) and raw_place_id.strip() else None
    directions_url = build_google_maps_directions_url(
        latitude=coords[0] if coords else None,
        longitude=coords[1] if coords else None,
        address=raw.get("location_name"),
        name=name,
        destination_place_id=place_id,
    )

    return {
        "station_id": sid,
        "name": name,
        "landmark": raw.get("location_name"),
        "description": raw.get("description"),
        "image_url": raw.get("image_url"),
        "destination_place_id": place_id,
        "directions_url": directions_url,
        "is_online": is_online,
        "is_stale": bool(raw.get("is_stale")),
        "status_color": raw.get("status_color"),
        "max_fill_pct": raw.get("max_fill_pct"),
        "coordinates": coords,
        "has_valid_coordinates": valid_gps,
        "distance_meters": distance_meters,
        "walk_minutes": walk_minutes,
        "available_bins": available_bins,
        "total_bins": len(bins),
        "updated_relative": updated_text,
        "updated_at": raw.get("updated_at"),
        "is_test_station": is_test_station(sid, name),
        "bins": bins,
        "floors": floors_out,
    }


def _best_category_rank(station: Dict[str, Any], category: Optional[str]) -> int:
    bins = station.get("bins") or []
    if category:
        matching = [b for b in bins if b["category"] == category]
        if not matching:
            return 9
        return min(AVAILABILITY_RANK.get(b["status"], 9) for b in matching)
    if not bins:
        return 9
    return min(AVAILABILITY_RANK.get(b["status"], 9) for b in bins)


def rank_nearby_stations(
    stations: Iterable[Any],
    user_lat: Optional[float] = None,
    user_lng: Optional[float] = None,
    category: Optional[str] = None,
    query: Optional[str] = None,
    only_available: bool = False,
    limit: Optional[int] = None,
    now: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Filter and rank campus stations by availability, distance, and online status."""
    user_loc: Optional[Tuple[float, float]] = None
    if has_valid_coordinates(user_lat, user_lng):
        user_loc = (float(user_lat), float(user_lng))

    cat = (category or "").strip().lower()
    if cat in ("", "all"):
        cat = ""
    elif cat not in STANDARD_CATEGORY_SLUGS:
        raise ValueError(f"Unsupported waste category filter: {category!r}")

    needle = (query or "").strip().lower()

    normalized: List[Dict[str, Any]] = []
    for raw in stations:
        item = normalize_station_for_locator(raw, user_location=user_loc, now=now)

        if cat:
            matching_bins = [b for b in item["bins"] if b["category"] == cat]
            if not matching_bins:
                continue
            if only_available and not any(b["status"] == "available" for b in matching_bins):
                continue
        elif only_available and item["available_bins"] == 0:
            continue

        if needle:
            haystack = " ".join(
                filter(
                    None,
                    [
                        item["station_id"],
                        item["name"],
                        item.get("landmark"),
                        item.get("description"),
                        " ".join(b["label"] for b in item["bins"]),
                    ],
                )
            ).lower()
            if needle not in haystack:
                continue

        item["category_availability_rank"] = _best_category_rank(item, cat or None)
        normalized.append(item)

    def sort_key(s: Dict[str, Any]):
        dist = s["distance_meters"] if s["distance_meters"] is not None else 10**9
        return (
            1 if s["is_test_station"] else 0,
            s["category_availability_rank"],
            0 if s["has_valid_coordinates"] else 1,
            dist,
            0 if s["is_online"] else 1,
            -s["available_bins"],
            s["name"].lower(),
        )

    normalized.sort(key=sort_key)
    if limit is not None and limit > 0:
        return normalized[:limit]
    return normalized


def recommend_best_station(
    ranked_stations: List[Dict[str, Any]],
    category: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Pick the single best recommended station from a ranked list with a reason."""
    if not ranked_stations:
        return None
    top = ranked_stations[0]
    cat_label = CATEGORY_LABELS.get((category or "").lower(), "recycling")

    reasons: List[str] = []
    if top["distance_meters"] is not None:
        reasons.append(f"{top['distance_meters']}m away (~{top['walk_minutes']} min walk)")
    if top["available_bins"] > 0:
        reasons.append(f"{top['available_bins']}/{top['total_bins']} compartments available")
    elif top["is_online"]:
        reasons.append("online with live ToF monitoring")
    else:
        reasons.append("nearest configured campus station")

    return {
        "station_id": top["station_id"],
        "name": top["name"],
        "landmark": top.get("landmark"),
        "distance_meters": top["distance_meters"],
        "walk_minutes": top["walk_minutes"],
        "available_bins": top["available_bins"],
        "total_bins": top["total_bins"],
        "reason": f"Best match for {cat_label}: " + " · ".join(reasons),
    }

