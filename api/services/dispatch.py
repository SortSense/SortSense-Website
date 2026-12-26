"""
SortSense Janitor Priority Pickup Queue and Collection Route Optimizer.

Scores stations by overflow urgency (critical >=85% bins, warning 60-84% bins,
sensor errors, capacity-weighted volume, and staleness) and constructs a
walking collection route across campus stops that require servicing.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

from api.services.categories import STANDARD_CATEGORY_SLUGS
from api.services.locator import (
    estimate_walk_minutes,
    has_valid_coordinates,
    haversine_distance_meters,
    is_test_station,
)
from api.services.sensor_health import get_station_configured_bins

CRITICAL_THRESHOLD_PCT = 85.0
WARNING_THRESHOLD_PCT = 60.0
SERVICE_TIME_PER_BIN_MINUTES = 2.0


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


def _extract_bin_summaries(station: Dict[str, Any]) -> List[Dict[str, Any]]:
    configured = get_station_configured_bins(station)
    if configured:
        summaries: List[Dict[str, Any]] = []
        for b in configured:
            op = str(b.get("operational_status") or "NORMAL").upper()
            raw_fill = b.get("fill_percentage")
            fill = float(raw_fill) if (op != "SENSOR_ERROR" and _is_finite_number(raw_fill)) else None
            summaries.append(
                {
                    "bin_id": b.get("bin_id"),
                    "category": str(b.get("category_slug") or "general").lower(),
                    "category_name": b.get("category_name") or "Waste",
                    "floor_name": b.get("_floor_name"),
                    "area_name": b.get("_area_name"),
                    "capacity_liters": float(b.get("capacity_liters") or 50.0),
                    "fill_percentage": fill,
                    "operational_status": op,
                    "reading_source": b.get("reading_source"),
                }
            )
        return summaries

    fill_levels = _as_dict(station.get("fill_levels") or {})
    err_cats = set(station.get("sensor_error_categories") or [])
    fallback: List[Dict[str, Any]] = []
    for slug in STANDARD_CATEGORY_SLUGS:
        has_err = slug in err_cats
        raw_fill = fill_levels.get(slug)
        fill = float(raw_fill) if (not has_err and _is_finite_number(raw_fill)) else None
        fallback.append(
            {
                "bin_id": f"{station.get('station_id')}-{slug}",
                "category": slug,
                "category_name": slug.capitalize(),
                "floor_name": None,
                "area_name": None,
                "capacity_liters": 50.0,
                "fill_percentage": fill,
                "operational_status": "SENSOR_ERROR" if has_err else "NORMAL",
                "reading_source": None,
            }
        )
    return fallback


def score_station_urgency(
    station: Any,
    origin: Optional[Tuple[float, float]] = None,
) -> Dict[str, Any]:
    """Compute a deterministic urgency score and priority tier for janitor dispatch."""
    raw = _as_dict(station)
    sid = str(raw.get("station_id") or "")
    name = str(raw.get("name") or sid)
    bins = _extract_bin_summaries(raw)

    critical_bins: List[Dict[str, Any]] = []
    warning_bins: List[Dict[str, Any]] = []
    sensor_error_bins: List[Dict[str, Any]] = []
    valid_fills: List[float] = []
    estimated_liters_to_collect = 0.0

    for b in bins:
        if b["operational_status"] == "SENSOR_ERROR":
            sensor_error_bins.append(b)
            continue
        fill = b["fill_percentage"]
        if fill is None:
            continue
        valid_fills.append(fill)
        estimated_liters_to_collect += (fill / 100.0) * b["capacity_liters"]
        if fill >= CRITICAL_THRESHOLD_PCT:
            critical_bins.append(b)
        elif fill >= WARNING_THRESHOLD_PCT:
            warning_bins.append(b)

    max_fill = max(valid_fills) if valid_fills else raw.get("max_fill_pct")
    avg_fill = round(sum(valid_fills) / len(valid_fills), 1) if valid_fills else None

    score = 0.0
    if max_fill is not None and _is_finite_number(max_fill):
        score += float(max_fill) * 0.65
    score += len(critical_bins) * 18.0
    score += len(warning_bins) * 6.5
    score += len(sensor_error_bins) * 10.0
    if raw.get("is_stale") is True:
        score += 5.0
    if is_test_station(sid, name):
        score = max(0.0, score - 25.0)

    if len(critical_bins) > 0:
        priority_tier = "critical"
    elif len(warning_bins) > 0 or len(sensor_error_bins) > 0:
        priority_tier = "warning"
    elif raw.get("is_online") is not True:
        priority_tier = "offline"
    else:
        priority_tier = "normal"

    lat = raw.get("latitude")
    lng = raw.get("longitude")
    valid_gps = has_valid_coordinates(lat, lng)
    distance_meters: Optional[int] = None
    walk_minutes: Optional[int] = None
    if origin is not None and valid_gps:
        distance_meters = haversine_distance_meters(origin, (float(lat), float(lng)))
        walk_minutes = estimate_walk_minutes(distance_meters)

    compartments_needing_service = sorted(
        {b["category"] for b in critical_bins + warning_bins}
    )

    return {
        "station_id": sid,
        "name": name,
        "location_name": raw.get("location_name"),
        "is_online": bool(raw.get("is_online")),
        "is_stale": bool(raw.get("is_stale")),
        "priority_tier": priority_tier,
        "urgency_score": round(score, 2),
        "max_fill_pct": round(float(max_fill), 1) if _is_finite_number(max_fill) else None,
        "avg_fill_pct": avg_fill,
        "critical_bin_count": len(critical_bins),
        "warning_bin_count": len(warning_bins),
        "sensor_error_count": len(sensor_error_bins),
        "total_bins": len(bins),
        "estimated_volume_liters": round(estimated_liters_to_collect, 1),
        "compartments_to_empty": compartments_needing_service,
        "critical_bins": critical_bins,
        "warning_bins": warning_bins,
        "sensor_error_bins": sensor_error_bins,
        "coordinates": [float(lat), float(lng)] if valid_gps else None,
        "distance_meters": distance_meters,
        "walk_minutes": walk_minutes,
        "updated_at": raw.get("updated_at"),
    }


def build_priority_queue(
    stations: Iterable[Any],
    origin: Optional[Tuple[float, float]] = None,
    min_fill_pct: float = 0.0,
    include_offline: bool = True,
) -> List[Dict[str, Any]]:
    """Build an urgency-ordered janitor pickup queue across all stations."""
    tier_order = {"critical": 0, "warning": 1, "offline": 2, "normal": 3}
    items: List[Dict[str, Any]] = []

    for station in stations:
        scored = score_station_urgency(station, origin=origin)
        if not include_offline and not scored["is_online"]:
            continue
        max_fill = scored["max_fill_pct"]
        if min_fill_pct > 0.0:
            meets_fill = max_fill is not None and max_fill >= min_fill_pct
            has_err = scored["sensor_error_count"] > 0
            if not meets_fill and not has_err:
                continue
        items.append(scored)

    items.sort(
        key=lambda x: (
            tier_order.get(x["priority_tier"], 9),
            -x["urgency_score"],
            x["distance_meters"] if x["distance_meters"] is not None else 10**9,
            x["name"].lower(),
        )
    )
    return items


def plan_collection_route(
    stations: Iterable[Any],
    start_lat: Optional[float] = None,
    start_lng: Optional[float] = None,
    min_fill_pct: float = WARNING_THRESHOLD_PCT,
) -> Dict[str, Any]:
    """Construct a practical campus collection route over stations needing service."""
    origin: Optional[Tuple[float, float]] = None
    if has_valid_coordinates(start_lat, start_lng):
        origin = (float(start_lat), float(start_lng))

    candidates = build_priority_queue(
        stations,
        origin=origin,
        min_fill_pct=min_fill_pct,
        include_offline=False,
    )

    if not candidates:
        return {
            "stops": [],
            "stop_count": 0,
            "total_distance_meters": 0,
            "estimated_walk_minutes": 0,
            "estimated_service_minutes": 0,
            "estimated_total_minutes": 0,
            "total_estimated_volume_liters": 0.0,
        }

    remaining = list(candidates)
    ordered: List[Dict[str, Any]] = []
    current_pos = origin
    total_distance = 0
    total_service_min = 0.0
    total_volume = 0.0

    while remaining:
        if current_pos is None:
            next_idx = 0
            leg_distance = 0
        else:
            best_idx = 0
            best_cost = float("inf")
            best_dist = 0
            for idx, item in enumerate(remaining):
                coords = item["coordinates"]
                if coords is not None:
                    d = haversine_distance_meters(current_pos, (coords[0], coords[1]))
                else:
                    d = 500
                urgency_factor = 0.55 if item["priority_tier"] == "critical" else 1.0
                cost = d * urgency_factor
                if cost < best_cost:
                    best_cost = cost
                    best_idx = idx
                    best_dist = d
            next_idx = best_idx
            leg_distance = best_dist

        chosen = remaining.pop(next_idx)
        bins_to_service = max(1, chosen["critical_bin_count"] + chosen["warning_bin_count"])
        stop_service_min = round(bins_to_service * SERVICE_TIME_PER_BIN_MINUTES, 1)

        total_distance += leg_distance
        total_service_min += stop_service_min
        total_volume += chosen["estimated_volume_liters"]

        ordered.append(
            {
                "stop_order": len(ordered) + 1,
                "station_id": chosen["station_id"],
                "name": chosen["name"],
                "location_name": chosen["location_name"],
                "priority_tier": chosen["priority_tier"],
                "urgency_score": chosen["urgency_score"],
                "max_fill_pct": chosen["max_fill_pct"],
                "compartments_to_empty": chosen["compartments_to_empty"],
                "leg_distance_meters": leg_distance,
                "leg_walk_minutes": estimate_walk_minutes(leg_distance) if leg_distance > 0 else 0,
                "estimated_service_minutes": stop_service_min,
                "estimated_volume_liters": chosen["estimated_volume_liters"],
                "coordinates": chosen["coordinates"],
            }
        )
        if chosen["coordinates"] is not None:
            current_pos = (chosen["coordinates"][0], chosen["coordinates"][1])

    walk_min = estimate_walk_minutes(total_distance) if total_distance > 0 else 0
    service_min_int = int(math.ceil(total_service_min))

    return {
        "stops": ordered,
        "stop_count": len(ordered),
        "total_distance_meters": total_distance,
        "estimated_walk_minutes": walk_min,
        "estimated_service_minutes": service_min_int,
        "estimated_total_minutes": walk_min + service_min_int,
        "total_estimated_volume_liters": round(total_volume, 1),
    }

